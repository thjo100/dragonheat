"""Regeln som stoppar elpatronen när det redan är varmt i huset.

I driftläget Auto bestämmer pumpen själv vad som är tillåtet, och "Tillåt tillsats" (40181) hör till läget
Manuellt. Regeln ändrar därför "Stopp av tillsats" (40186, meny 7.1.10.2): är det i medeltal varmare ute än så
får elpatronen inte gå. När huset är varmt sätts värdet till regelns köldgräns, annars står ägarens eget värde där.

Det ger också ett skydd i pumpen: stannar Raspberry Pi:n medan elpatronen är stoppad släpper pumpen ändå på
den när medeltemperaturen ute går under köldgränsen. Saknas ett värde får elpatronen alltid gå.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from .alerts import AlertEngine
from .garage import Garage
from .modbus_client import NibeModbus, PumpError
from .registers import Register
from .store import Store

log = logging.getLogger(__name__)

STOP_REGISTER = 40186
AUTO = 0
HEATING = 30              # pumpens prioritet när den värmer huset
HOLD_MINUTES = 30         # så länge får elpatronen vara tillåten innan den kan stoppas igen
GARAGE_FRESH_MINUTES = 15  # eget mått, så att en lång larmtid för tysta givare inte försvagar skyddet
GARAGE_MARGIN, COLD_MARGIN = 0.5, 1.0  # så mycket varmare ska det bli innan elpatronen stoppas igen
MAX_FAILS = 3
# Larm som betyder att kompressorn eller värmen inte fungerar som den ska
TROUBLE = {"pump_alarm", "compressor_idle", "start_failed", "supply_low", "garage_cold", "garage_freeze"}

GROUP = "Stoppa elpatronen när det är varmt inne"
DEFAULTS = {"on": 0, "stop_c": 20.5, "start_c": 20.0, "cold_c": -15.0, "garage_c": 10.0}


def deg(v: float) -> str:
    return f"{v:.1f} °C".replace(".", ",").replace("-", "−")


class AddRule:
    def __init__(self, pump: NibeModbus, reg: Register, store: Store, engine: AlertEngine, garage: Garage):
        self.pump, self.reg, self.store, self.engine, self.garage = pump, reg, store, engine, garage
        self.set_to = {**DEFAULTS, **json.loads(store.get_meta("add_rule") or "{}")}
        # Finns bara medan elpatronen är stoppad: ägarens värde, vårt värde och om pumpen har bekräftat det.
        # Sparas före skrivningen, så att det går att återställa även om appen dör mitt i.
        self.held: dict | None = json.loads(store.get_meta("add_rule_held") or "null")
        self.own: float | None = None  # ägarens eget Stopp av tillsats, läst ur pumpen
        self.released = 0.0
        self.fails = 0
        self.error: str | None = None
        self.reason = "Väntar på pumpen."
        self.lock = asyncio.Lock()

    @property
    def on(self) -> bool:
        return bool(self.set_to["on"] and self.engine.cfg.write_password)  # utan lösenord ändrar appen ingenting

    # ---------- inställningar ----------
    def settings(self) -> list[dict]:
        s = self.set_to
        rows = [
            {"key": "on", "label": "Regeln", "options": {"0": "Av", "1": "På"}, "min": 0, "max": 1, "unit": "",
             "what": "Stoppar elpatronen när rumsgivaren visar att huset är varmt nog. Kompressorn går som vanligt. "
                     "Pumpen måste stå i driftläge Auto. När regeln stängs av får pumpen tillbaka sin egen inställning.",
             "warn": [{"is": 1, "text": "Huset får bli svalare, ner till gränsen där elpatronen tillåts igen. Pumpens gradminuter kan "
                                        "sjunka under tiden, och då kan elpatronen gå hårt en stund när den väl får gå."}]},
            {"key": "stop_c", "label": "Stoppa när det är minst", "unit": "°C", "step": 0.5, "min": max(16, s["start_c"] + 0.5), "max": 25,
             "what": "Så varmt ska det vara vid rumsgivaren för att elpatronen ska stoppas. 20,5 °C från början."},
            {"key": "start_c", "label": "Tillåt igen under", "unit": "°C", "step": 0.5, "min": 15, "max": min(24, s["stop_c"] - 0.5),
             "what": "När det är svalare än så här vid rumsgivaren får elpatronen gå igen. 20 °C från början."},
            {"key": "cold_c", "label": "Tillåt alltid när det är kallare ute än", "unit": "°C", "step": 1, "min": -20, "max": 0,
             "what": "Vid stark kyla får elpatronen alltid gå. Pumpen använder samma gräns själv om appen skulle stanna, "
                     "men räknar då på medeltemperaturen ute. −15 °C från början.",
             "warn": [{"below": -15, "text": "Stannar appen är det först vid den här kylan som pumpen själv släpper på elpatronen. Tänk på garaget."}]},
            {"key": "garage_c", "label": "Tillåt alltid när garaget är under", "unit": "°C", "step": 1, "min": 7, "max": 20,
             "what": "Skyddar garaget från att bli kallt när bara huset är varmt. Svarar inte givaren vid porten får elpatronen gå. "
                     "10 °C från början."},
        ]
        return [{**r, "group": GROUP, "now": s[r["key"]]} for r in rows]

    def change(self, key: str, value: float) -> tuple[dict, float]:
        """Sparar en gräns och returnerar inställningen som den såg ut innan, och det nya värdet."""
        setting = next(s for s in self.settings() if s["key"] == key)
        if not setting["min"] <= value <= setting["max"]:
            low, high = (f"{setting[k]:g}".replace(".", ",") for k in ("min", "max"))
            raise ValueError(f"Välj ett värde från {low} till {high}.")
        value = int(value) if key == "on" else round(value, 1)
        self.set_to[key] = value
        self.store.set_meta("add_rule", json.dumps(self.set_to))
        return setting, value

    def summary(self) -> dict:
        return {"on": self.on, "stopped": self.held is not None, "reason": self.reason, "error": self.error,
                "heartbeat": bool(self.engine.cfg.heartbeat_url), "settings": self.settings()}

    # ---------- beslutet ----------
    def decide(self, v: dict[str, dict]) -> tuple[bool, str]:
        """Ska elpatronen vara stoppad, och varför. All tvekan betyder att den får gå."""
        def g(k):
            return (v.get(k) or {}).get("value")

        s, stopped = self.set_to, self.held is not None
        if not self.on:
            return False, "Regeln är av."
        if g("oper_mode") != AUTO:
            return False, "Elpatronen får gå. Regeln fungerar bara i driftläge Auto."
        room, outdoor, average = g("room"), g("outdoor"), g("outdoor_avg")
        if room is None or not 5 <= room <= 40:
            return False, "Elpatronen får gå. Rumsgivaren ger inget rimligt värde."
        if outdoor is None or average is None:
            return False, "Elpatronen får gå. Utetemperaturen saknas."
        fresh = time.time() - self.garage.seen.get("garage_air", 0) < GARAGE_FRESH_MINUTES * 60
        garage = self.garage.values.get("garage_air") if fresh else None
        if garage is None:
            return False, "Elpatronen får gå. Garagets givare vid porten svarar inte."
        if TROUBLE & self.engine.active.keys():
            return False, "Elpatronen får gå. Det finns ett larm om pumpen eller garaget."
        if garage < s["garage_c"] + (0 if stopped else GARAGE_MARGIN):
            return False, f"Elpatronen får gå. Garaget är {deg(garage)}."
        if min(outdoor, average) < s["cold_c"] + (0 if stopped else COLD_MARGIN):
            return False, f"Elpatronen får gå. Det är {deg(min(outdoor, average))} ute."
        if room < (s["start_c"] if stopped else s["stop_c"]):
            return False, f"Elpatronen får gå. Det är {deg(room)} inne."
        return True, f"Elpatronen är stoppad för värme. Det är {deg(room)} inne."

    # ---------- mot pumpen ----------
    async def step(self, v: dict[str, dict]) -> None:
        """Körs efter varje avläsning och direkt när något ändras i appen."""
        async with self.lock:
            block, self.reason = self.decide(v)
            if self.on or self.held:
                await self._try(block)
            average = (v.get("outdoor_avg") or {}).get("value")
            if self.on and not self.held and not block and None not in (average, self.own) and average > self.own:
                self.reason += f" Men pumpens eget Stopp av tillsats är {deg(self.own)}, och medeltemperaturen ute är {deg(average)}, så pumpen håller den ändå stoppad."
            await self._alerts(block, v)

    async def shutdown(self) -> None:
        """Appen stängs av med flit, till exempel vid uppgradering. Pumpen ska då klara sig själv."""
        async with self.lock:
            if self.held:
                await self._try(False)

    async def _try(self, block: bool) -> None:
        try:
            await self._apply(block)
            self.error, self.fails = None, 0
        except Exception as exc:  # pymodbus har egna fel utöver PumpError
            self.error, self.fails = str(exc) or type(exc).__name__, self.fails + 1
            log.warning("Regeln för elpatronen nådde inte fram: %s", self.error)

    async def _apply(self, block: bool) -> None:
        now, held = await self._read(), self.held
        if held and now == held["written"]:
            if not held["confirmed"]:
                self._remember({**held, "confirmed": True})
        elif held and not held["confirmed"] and now == held["original"]:
            self._remember(None)  # skrivningen kom aldrig fram, eller så är värdet redan återställt
        elif held:
            await self._changed_by_hand(now)
            return
        self.own = self.held["original"] if self.held else now
        target = self.set_to["cold_c"]
        if self.held and block and self.held["written"] != target:  # köldgränsen har ändrats
            now = await self._release("Köldgränsen ändrades")
            self.released = 0
        if self.held:
            if not block:
                await self._release(self.reason)
            return
        if not block:
            return
        if now <= target:
            self.reason = f"Pumpen stoppar redan elpatronen över {deg(now)} ute. Regeln behöver inte göra något."
        elif time.time() - self.released < HOLD_MINUTES * 60:
            self.reason = f"Elpatronen får gå. Den stoppas tidigast {HOLD_MINUTES} minuter efter att den släpptes på."
        else:
            self._remember({"original": now, "written": target, "confirmed": False})
            await self._write(target)
            self._remember({**self.held, "confirmed": True})
            self.store.add_event("info", "add_rule", f"{self.reason} Stopp av tillsats: {deg(now)} -> {deg(target)}")

    async def _release(self, why: str) -> float:
        original = self.held["original"]
        self._remember({**self.held, "confirmed": False})
        await self._write(original)
        self._remember(None)
        self.released = time.time()
        self.store.add_event("info", "add_rule", f"{why} Stopp av tillsats är åter {deg(original)}")
        return original

    async def _changed_by_hand(self, now: float) -> None:
        """Den som står vid pumpen bestämmer. Annars skulle appen ta tillbaka elpatronen efter en halv minut."""
        self._remember(None)
        self.change("on", 0)
        self.reason = "Regeln stängdes av, eftersom Stopp av tillsats ändrades för hand."
        self.store.add_event("info", "add_rule", f"{self.reason} Värdet är nu {deg(now)}")
        await self.engine.notifier.push("Nibe: Regeln för elpatronen är av", f"{self.reason} Slå på den igen under Styrning om du vill.")

    def _remember(self, held: dict | None) -> None:
        self.held = held
        self.store.set_meta("add_rule_held", json.dumps(held))

    async def _read(self) -> float:
        value = (await self.pump.read(self.reg))["value"]
        if value is None:
            raise PumpError("Pumpen har inget värde för Stopp av tillsats")
        return float(value)

    async def _write(self, value: float) -> None:
        await self.pump.write(self.reg, value)
        if await self._read() != value:
            raise PumpError("Pumpen tog inte emot det nya värdet för Stopp av tillsats")

    async def _alerts(self, block: bool, v: dict[str, dict]) -> None:
        engine, held = self.engine, self.held
        engine.add_stopped = held is not None
        await engine.set(
            "add_rule_stuck", held is not None and not block and self.fails >= MAX_FAILS, "critical", "Elpatronen går inte att släppa på",
            f"Regeln vill tillåta elpatronen men pumpen tar inte emot ändringen. {self.reason} Senaste fel: {self.error}")
        power, priority = ((v.get(k) or {}).get("value") for k in ("add_heat_power", "priority"))
        runs = held is not None and block and priority == HEATING and (power or 0) > 0
        await engine.set(
            "add_rule_no_effect", engine._held("add_rule_no_effect", runs, 30), "info", "Elpatronen går trots regeln",
            "Elpatronen har värmt huset i minst 30 minuter fast regeln har stoppat den.")
