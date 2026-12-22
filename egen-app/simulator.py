"""En låtsas-S735 för att prova appen utan riktig pump.

    python simulator.py            # startar på port 5020
    python simulator.py --fault phase   # simulerar löst säkring på L2
"""
from __future__ import annotations

import argparse
import asyncio
import math
import random
import struct
import time

from app.registers import load_registers

REGS = load_registers()

BASE = {
    30002: -12.0, 30006: 38.0, 30008: 32.0, 31018: 39.0, 30009: 51.0, 30010: 48.0,
    30020: 21.5, 30021: 4.0, 30014: 78.0, 30017: 3.0, 30015: 30.0, 30013: 40.0,
    40012: -120.0, 31029: 30, 31101: 1, 31047: 62.0, 31049: 1350, 30594: 1, 31133: 0,
    32175: 0, 31028: 0.0, 31030: 0, 31103: 45, 31065: 40, 31975: 65, 31019: 0, 31079: 0,
    30051: 9.5, 30049: 7.2, 30047: 8.1, 31976: 0, 31977: 0, 32196: 0, 30143: 0,
    31531: 0, 31820: 0, 31819: 0,
    32306: 1.6, 32181: 112.0, 31088: 92, 31092: 14, 31026: 3.0, 31535: 41,
    40027: 7, 40031: 0, 40035: 20.0, 40039: 60.0, 40057: 0, 40105: 0, 40110: 65,
    40238: 0, 40103: 6.5, 40104: 20,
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
        for num in [40027, 40031, 40035, 40039, 40057, 40105, 40110, 40238, 40103, 40104]:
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
        if self.fault == "phase":
            self.put(30049, 0.0)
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
    ap.add_argument("--fault", choices=["none", "phase", "compressor", "alarm", "cycle"], default="none")
    a = ap.parse_args()
    sim = Sim(a.fault)

    async def ticker():
        while True:
            sim.tick()
            await asyncio.sleep(5)

    asyncio.create_task(ticker())
    server = await asyncio.start_server(lambda r, w: handle(sim, r, w), "0.0.0.0", a.port)
    print(f"Simulerad S735 på port {a.port} (fel: {a.fault})")
    async with server:
        await server.serve_forever()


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
