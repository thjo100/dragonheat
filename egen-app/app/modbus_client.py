"""Läser och skriver S735-register över Modbus TCP."""
from __future__ import annotations

import asyncio
import logging

from pymodbus.client import AsyncModbusTcpClient

from .registers import Register

log = logging.getLogger(__name__)

INVALID = {"s16": -32768, "s32": -2147483648, "s8": -128}


class PumpError(Exception):
    pass


class NibeModbus:
    def __init__(self, host: str, port: int = 502, unit_id: int = 1, word_order: str = "auto"):
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self.word_order = word_order  # "low_first", "high_first" eller "auto"
        self._client: AsyncModbusTcpClient | None = None
        self._lock = asyncio.Lock()  # pumpen gillar en fråga i taget

    async def connect(self) -> bool:
        if self._client is None:
            self._client = AsyncModbusTcpClient(self.host, port=self.port, timeout=3, retries=1)
        if not self._client.connected:
            await self._client.connect()
        return self._client.connected

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    async def _read_raw(self, reg: Register) -> list[int]:
        if not await self.connect():
            raise PumpError(f"Kan inte ansluta till {self.host}:{self.port}")
        fn = self._client.read_holding_registers if reg.kind == "holding" else self._client.read_input_registers
        async with self._lock:
            try:
                rr = await fn(reg.address, count=reg.count, device_id=self.unit_id)
            except Exception as exc:  # timeout, nedkopplad osv.
                raise PumpError(str(exc)) from exc
        if rr.isError():
            raise PumpError(f"Register {reg.number}: {rr}")
        return list(rr.registers)

    def _combine(self, words: list[int], reg: Register, order: str) -> int:
        if reg.count == 1:
            raw = words[0] & 0xFFFF
            if reg.size == "s16" and raw >= 0x8000:
                raw -= 0x10000
            elif reg.size == "s8":
                raw &= 0xFF
                if raw >= 0x80:
                    raw -= 0x100
            elif reg.size == "u8":
                raw &= 0xFF
            return raw
        lo, hi = (words[0], words[1]) if order == "low_first" else (words[1], words[0])
        raw = (hi << 16) | lo
        if reg.signed and raw >= 0x80000000:
            raw -= 0x100000000
        return raw

    async def detect_word_order(self, probe: Register) -> str:
        """Pumpen är ny, så kompressorns drifttid är ett litet tal. Rätt ordning ger det mindre värdet."""
        words = await self._read_raw(probe)
        a = abs(self._combine(words, probe, "low_first"))
        b = abs(self._combine(words, probe, "high_first"))
        self.word_order = "low_first" if a <= b else "high_first"
        log.info("32-bitars ordning: %s (rådata %s)", self.word_order, words)
        return self.word_order

    async def read(self, reg: Register) -> dict:
        words = await self._read_raw(reg)
        order = self.word_order if self.word_order != "auto" else "low_first"
        raw = self._combine(words, reg, order)
        if INVALID.get(reg.size) == raw:
            return {"raw": raw, "value": None, "text": None}
        value = raw / reg.factor if reg.factor != 1 else raw
        text = reg.mappings.get(str(raw)) if reg.mappings else None
        return {"raw": raw, "value": value, "text": text}

    async def write(self, reg: Register, value: float) -> int:
        if not reg.writable:
            raise PumpError(f"Register {reg.number} går inte att skriva")
        raw = int(round(value * reg.factor))
        if reg.min is not None and raw < reg.min or reg.max is not None and raw > reg.max:
            raise PumpError(
                f"Värdet {value} är utanför tillåtet intervall "
                f"{reg.min / reg.factor if reg.min is not None else '-'}–{reg.max / reg.factor if reg.max is not None else '-'}"
            )
        if not await self.connect():
            raise PumpError("Ingen anslutning till pumpen")
        if reg.count == 1:
            words = [raw & 0xFFFF]
        else:
            u = raw & 0xFFFFFFFF
            # S-serien över TCP vill ha höga ordet först vid skrivning (enligt nibe-biblioteket)
            words = [(u >> 16) & 0xFFFF, u & 0xFFFF]
        async with self._lock:
            rr = await self._client.write_registers(reg.address, words, device_id=self.unit_id)
        if rr.isError():
            raise PumpError("Pumpen sa nej till ändringen. Stäng av \"Endast läsning av Modbus\" i pumpens "
                            f"meny 7.5.9 om den är på. (Svar: {rr})")
        return raw
