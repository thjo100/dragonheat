"""En låtsas-S735 för att prova appen utan riktig pump.

    python simulator.py            # startar på port 5020
    python simulator.py --shelly-port 5080   # även garagets två Shelly Pill, på port 5080 och 5081
    python simulator.py --fault start   # kompressorn får inte ström, till exempel löst säkring
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import struct
import time
from urllib.parse import parse_qs, urlsplit

from app.registers import load_registers

REGS = load_registers()

BASE = {
    30002: -12.0, 30006: 38.0, 30008: 32.0, 31018: 39.0, 30009: 51.0, 30010: 48.0,
    30020: 21.5, 30021: 4.0, 30014: 78.0, 30017: 3.0, 30015: 30.0, 30013: 40.0,
    40012: -120.0, 31029: 30, 31101: 1, 31047: 62.0, 31049: 1350, 30594: 1, 31133: 0,
    32175: 2, 31028: 0.0, 31030: 0, 31103: 45, 31065: 40, 31019: 0, 31079: 0,
    31976: 0, 31977: 0, 32196: 0, 30143: 0, 30144: 0, 30141: 62,
    30041: 11.5, 30426: 170.0, 31973: -6.0, 32128: -9.0, 32127: 42.0, 31048: 38.0, 30038: -11.0,
    32284: 3.6, 32286: 0.8, 32292: 1.0, 32294: 0.32, 32300: 0.2, 32302: 0.0,
    31586: 412.0, 31584: 96.0, 31578: 431.0, 31576: 98.0,
    31531: 0, 31820: 0, 31819: 0,
    32306: 1.6, 33822: 516.6, 33824: 248.1, 32134: 65, 31043: 95, 31088: 92, 31092: 14, 31026: 3.0, 31535: 41,
    40027: 7, 40031: 0, 40035: 20.0, 40039: 60.0, 40057: 0, 40105: 0, 40110: 65,
    40238: 0, 40103: 5.0, 40698: 0, 40066: 1, 40067: 14, 40844: 0, 40704: 400, 40120: 3,
    30027: 22.2, 40185: 17.0, 40186: 10.0,
}


def encode(reg, value):
    raw = int(round(value * reg.factor))
    if reg.count == 1:
        return [raw & 0xFFFF]
    u = raw & 0xFFFFFFFF
    return [u & 0xFFFF, (u >> 16) & 0xFFFF]  # lågt ord först vid läsning


class Sim:
    def __init__(self, fault: str):
        self.fault = fault
        self.inp = [0] * 10000
        self.hold = [0] * 10000
        for num, reg in REGS.items():  # saknade givare = 0x8000
            if num not in BASE and reg.size.startswith("s"):
                self.put(num, None)
        for num in BASE:
            if num // 10000 == 4 and num != 40012:
                self.put(num, BASE[num])

    def put(self, num, value):
        reg = REGS[num]
        block = self.hold if reg.kind == "holding" else self.inp
        if value is None:
            words = [0x8000] if reg.count == 1 else [0, 0x8000]
        else:
            words = encode(reg, value)
        block[reg.address:reg.address + len(words)] = words

    def tick(self):
        t = time.time()
        for num, v in BASE.items():
            if num // 10000 == 4 and num != 40012:
                continue
            if isinstance(v, float) and v != 0 and num < 31000:
                v = v + math.sin(t / 300 + num) * 0.5 + random.uniform(-0.1, 0.1)
            self.put(num, v)
        if self.fault == "start":
            for n, v in [(31101, 0), (31047, 0.0), (31049, 0), (32306, 0.1)]:
                self.put(n, v)
        if self.fault == "compressor":
            for n, v in [(31101, 0), (31047, 0.0), (31049, 0), (40012, -900.0), (31028, 6.5)]:
                self.put(n, v)
        if self.fault == "cycle" and int(t / 20) % 2:  # kompressorn växlar av/på var 20:e sekund
            for n, v in [(31101, 0), (31047, 0.0), (31049, 0), (31531, 4)]:
                self.put(n, v)
        if self.fault == "alarm":
            self.put(31976, 162)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--fault", choices=["none", "start", "compressor", "alarm", "cycle", "readonly"], default="none")
    ap.add_argument("--shelly-port", type=int, default=0)
    ap.add_argument("--garage", type=float, default=16.0, help="lufttemperatur vid porten")
    a = ap.parse_args()
    sim = Sim(a.fault)

    async def ticker():
        while True:
            sim.tick()
            await asyncio.sleep(5)

    asyncio.create_task(ticker())
    server = await asyncio.start_server(lambda r, w: handle(sim, r, w), "0.0.0.0", a.port)
    print(f"Simulerad S735 på port {a.port} (fel: {a.fault})")
    if a.shelly_port:
        air, floor = {200: a.garage}, {200: 27.5, 201: 23.0}
        for port, temps in ((a.shelly_port, air), (a.shelly_port + 1, floor)):
            await asyncio.start_server(lambda r, w, t=temps: shelly(t, r, w), "0.0.0.0", port)
    async with server:
        await server.serve_forever()


async def shelly(temps: dict[int, float], reader, writer):
    """En Shelly Pill med DS18B20-givare. Som på en riktig modul saknas givarna i GetStatus, och
    GetComponents delar upp dem på sidor (här tre delar per sida)."""
    try:
        request = urlsplit((await reader.readuntil(b"\r\n\r\n")).split()[1].decode())
        if request.path == "/rpc/Shelly.GetComponents":
            offset = int(parse_qs(request.query).get("offset", ["0"])[0])
            components = [{"key": "pill", "status": {}}, {"key": "sys", "status": {"uptime": 1000}}]
            for i, t in temps.items():
                t = round(t + random.uniform(-0.1, 0.1), 1)
                components.append({"key": f"temperature:{i}", "status": {"id": i, "tC": t, "tF": round(t * 1.8 + 32, 1)}})
            answer = {"components": components, "cfg_rev": 17, "offset": offset, "total": len(components)}
            answer["components"] = components[offset:offset + 3]
        else:
            answer = {"pill": {}, "sys": {"uptime": 1000}}
        body = json.dumps(answer).encode()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
                     + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


async def handle(sim: Sim, reader, writer):
    """Minimal Modbus TCP-server: funktion 3, 4, 6 och 16."""
    try:
        while True:
            head = await reader.readexactly(7)
            tid, _pid, length, unit = struct.unpack(">HHHB", head)
            pdu = await reader.readexactly(length - 1)
            fc = pdu[0]
            if fc in (3, 4):
                addr, cnt = struct.unpack(">HH", pdu[1:5])
                block = sim.hold if fc == 3 else sim.inp
                data = block[addr:addr + cnt]
                resp = struct.pack(">BB", fc, cnt * 2) + struct.pack(f">{cnt}H", *data)
            elif fc in (6, 16) and sim.fault == "readonly":
                resp = struct.pack(">BB", fc | 0x80, 1)
            elif fc == 6:
                addr, v = struct.unpack(">HH", pdu[1:5])
                sim.hold[addr] = v
                resp = pdu[:5]
            elif fc == 16:
                addr, cnt, _n = struct.unpack(">HHB", pdu[1:6])
                vals = struct.unpack(f">{cnt}H", pdu[6:6 + cnt * 2])
                sim.hold[addr:addr + cnt] = vals
                print(f"Skrivning: register {40001 + addr} = {list(vals)}")
                resp = struct.pack(">BHH", fc, addr, cnt)
            else:
                resp = struct.pack(">BB", fc | 0x80, 1)
            writer.write(struct.pack(">HHHB", tid, 0, len(resp) + 1, unit) + resp)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        writer.close()


if __name__ == "__main__":
    asyncio.run(main())
