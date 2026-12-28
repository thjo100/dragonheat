"""Garagets temperaturer från två Shelly Pill på hemmets wifi, och fryslarmet.

Modulerna läses direkt över det lokala nätet (HTTP), utan Shellys moln, och helt skilt från pumpen:
fryslarmet ska fungera även när pumpen är död. Inget skickas till pumpen.
"""
from __future__ import annotations

import logging
import time

import httpx

from .alerts import AlertEngine
from .config import Config
from .garage_limits import describe

log = logging.getLogger(__name__)

HYSTERESIS = 0.5  # grader över gränsen innan ett larm släpper, så att det inte fladdrar


def parse_temperatures(status: dict) -> dict[int, float | None]:
    """Alla temperaturgivare, med komponentens namn som nyckel. None = givaren går inte att lita på."""
    out: dict[int, float | None] = {}
    for key, comp in status.items():
        kind, _, number = key.partition(":")
        if kind != "temperature" or not number.isdigit() or not isinstance(comp, dict):
            continue
        t = comp.get("tC")
        # DS18B20 visar exakt 85 grader när den precis startat eller tappat strömmen
        ok = isinstance(t, (int, float)) and not comp.get("errors") and -50 <= t < 85
        out[int(number)] = float(t) if ok else None
    return dict(sorted(out.items()))


class Garage:
    def __init__(self, cfg: Config, engine: AlertEngine, http: httpx.AsyncClient | None = None):
        self.cfg, self.engine = cfg, engine
        auth = httpx.DigestAuth("admin", cfg.garage_password) if cfg.garage_password else None
        self.http = http or httpx.AsyncClient(timeout=5, auth=auth)
        self.started = time.time()
        self.values: dict[str, float] = {}
        self.seen: dict[str, float] = {}
        self.found: dict[str, dict[int, float | None]] = {}
        self.low_since: dict[str, float | None] = {}
        # (namn, modul, givarens id eller 0, plats i ordningen när id är 0)
        self.sensors = []
        if cfg.garage_air_host:
            self.sensors.append(("garage_air", cfg.garage_air_host, cfg.garage_air_id, 0))
        if cfg.garage_floor_host:
            self.sensors.append(("garage_supply", cfg.garage_floor_host, cfg.garage_supply_id, 0))
            self.sensors.append(("garage_return", cfg.garage_floor_host, cfg.garage_return_id, 1))

    @property
    def enabled(self) -> bool:
        return bool(self.sensors)

    async def _call(self, host: str, method: str, **params) -> dict:
        r = await self.http.get(f"http://{host}/rpc/{method}", params=params)
        r.raise_for_status()
        return r.json()

    async def _read(self, host: str) -> dict[int, float | None]:
        """Givarna på en modul. Pill visar dem i GetComponents men inte i GetStatus. Svaret kan vara
        uppdelat på sidor. Saknas de där provas GetStatus, som andra Shelly-moduler använder."""
        status: dict = {}
        seen = 0
        try:
            while True:
                page = await self._call(host, "Shelly.GetComponents", include='["status"]', offset=seen)
                components = page.get("components") or []
                status.update({c["key"]: c.get("status") or {} for c in components})
                seen += len(components)
                if not components or seen >= page.get("total", 0):
                    break
        except httpx.HTTPStatusError as exc:
            log.debug("Shelly %s har inte GetComponents: %s", host, exc)
        temps = parse_temperatures(status) or parse_temperatures(await self._call(host, "Shelly.GetStatus"))
        if not temps:
            log.warning("Shelly %s svarar men har inga temperaturgivare", host)
        return temps

    async def poll(self) -> dict[str, float]:
        """Läser modulerna och returnerar de givare som svarade med ett giltigt värde."""
        self.found = {}
        for host in dict.fromkeys(s[1] for s in self.sensors):
            try:
                self.found[host] = await self._read(host)
            except (httpx.HTTPError, ValueError, AttributeError, KeyError, TypeError) as exc:
                log.warning("Shelly %s svarar inte: %s", host, exc)
        fresh = {}
        for name, host, sensor_id, order in self.sensors:
            temps = self.found.get(host, {})
            ids = list(temps)
            number = sensor_id or (ids[order] if order < len(ids) else None)
            value = temps.get(number)
            if value is not None:
                fresh[name] = self.values[name] = value
                self.seen[name] = time.time()
        await self.check(fresh)
        return fresh

    def _low_for(self, code: str, air: float, limit: float) -> float:
        """Hur många minuter luften har legat under gränsen."""
        now = time.time()
        if air < limit:
            self.low_since[code] = self.low_since.get(code) or now
        elif air >= limit + HYSTERESIS:
            self.low_since[code] = None
        since = self.low_since.get(code)
        return (now - since) / 60 if since else -1

    def limits_changed(self) -> None:
        """En sänkt gräns ska släppa larmet direkt, utan marginalen som annars hindrar fladder."""
        air = self.current("garage_air")
        for code, limit in (("garage_freeze", self.cfg.garage_critical_c), ("garage_cold", self.cfg.garage_warn_c)):
            if air is not None and air >= limit:
                self.low_since[code] = None

    def _should_alarm(self, code: str, air: float, limit: float) -> bool:
        """Ett larm som redan pågår ska inte släppa för att väntetiden förlängs, bara när det blir varmare."""
        low = self._low_for(code, air, limit)
        return low >= (0 if code in self.engine.active else self.cfg.garage_delay_minutes)

    def heat_reaches_floor(self) -> bool | None:
        air, supply = self.current("garage_air"), self.current("garage_supply")
        return None if air is None or supply is None else supply >= air + 3

    def current(self, name: str) -> float | None:
        fresh = time.time() - self.seen.get(name, 0) < self.cfg.garage_lost_minutes * 60
        return self.values.get(name) if fresh else None

    async def check(self, fresh: dict[str, float]) -> None:
        air = fresh.get("garage_air")
        if air is not None:
            cfg, delay = self.cfg, self.cfg.garage_delay_minutes
            critical = self._should_alarm("garage_freeze", air, cfg.garage_critical_c)
            warn = self._should_alarm("garage_cold", air, cfg.garage_warn_c)
            text = f"Luften vid porten är {air:.1f} °C och har varit för kall i minst {delay:g} minuter. ".replace(".", ",", 1)
            if self.heat_reaches_floor() is False:
                text += "Framledningen till golvet är inte heller varm. Kontrollera shunten, cirkulationspumpen och värmepumpen."
            else:
                text += "Kontrollera att porten är stängd och att golvvärmen går."
            await self.engine.set("garage_freeze", critical, "critical", "Frysrisk i garaget", text)
            # Inget dubbelt larm om det kritiska redan har gått
            await self.engine.set("garage_cold", warn and (not critical or "garage_cold" in self.engine.active),
                                  "warning", "Kallt i garaget", text)

        now, lost = time.time(), []
        for name, *_ in self.sensors:
            code = "garage_air_lost" if name == "garage_air" else "garage_floor_lost"
            minutes = (now - self.seen.get(name, self.started)) / 60
            if name not in fresh and (minutes >= self.cfg.garage_lost_minutes or code in self.engine.active):
                lost.append(name)
        await self.engine.set(
            "garage_air_lost", "garage_air" in lost, "warning", "Garagets givare vid porten svarar inte",
            "Fryslarmet fungerar inte förrän den är tillbaka. Kontrollera strömmen i garaget, wifi och modulen."
            + (f" Senast {self.values['garage_air']:.1f} °C.".replace(".", ",", 1) if "garage_air" in self.values else ""))
        await self.engine.set(
            "garage_floor_lost", bool({"garage_supply", "garage_return"} & set(lost)), "warning",
            "Garagets givare vid shunten svarar inte",
            "Fryslarmet påverkas inte. Kontrollera strömmen, wifi och att givarna sitter i.")

    def summary(self) -> dict | None:
        if not self.enabled:
            return None
        return {
            "sensors": {name: {"value": self.current(name), "last": self.values.get(name), "seen": self.seen.get(name)}
                        for name, *_ in self.sensors},
            "heat_reaches_floor": self.heat_reaches_floor(),
            "found": self.found,
            "warn_c": self.cfg.garage_warn_c, "critical_c": self.cfg.garage_critical_c,
            "delay_minutes": self.cfg.garage_delay_minutes,
            "settings": describe(self.cfg) if self.cfg.garage_air_host else [],
        }
