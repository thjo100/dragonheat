"""Larmregler. Varje regel har ett tillstånd (aktiv/inte aktiv) så att du får
ett meddelande när något händer och ett när det är över, inte ett var 30:e sekund."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import httpx

from .config import Config
from .store import Store

log = logging.getLogger(__name__)


@dataclass
class ActiveAlert:
    code: str
    level: str
    title: str
    message: str
    since: float
    last_sent: float


class Notifier:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.http = httpx.AsyncClient(timeout=10)

    async def push(self, title: str, message: str, priority: str = "default", tags: str = "") -> None:
        if not self.cfg.ntfy_topic:
            return
        # JSON-varianten av ntfy klarar å, ä och ö i rubriken
        body = {"topic": self.cfg.ntfy_topic, "title": title, "message": message,
                "priority": PRIO_NUM.get(priority, 3), "tags": [t for t in tags.split(",") if t]}
        try:
            r = await self.http.post(self.cfg.ntfy_server, json=body)
            r.raise_for_status()
        except Exception as exc:
            log.warning("Kunde inte skicka push: %s", exc)

    async def heartbeat(self, ok: bool) -> None:
        if not self.cfg.heartbeat_url:
            return
        url = self.cfg.heartbeat_url if ok else self.cfg.heartbeat_url.rstrip("/") + "/fail"
        try:
            await self.http.get(url)
        except Exception as exc:
            log.warning("Heartbeat misslyckades: %s", exc)


# S735 visar larmnummer 221 medan den avfrostar, och nollställer det när kompressorn startar igen
# (avläst på en riktig pump 2026-12-22, avfrostning i minst 8 minuter).
DEFROST_ALARM = 221
DEFROST_MAX_MINUTES = 30
DEFROST_GRACE_MINUTES = 2  # nummer och avfrostning kan slå om vid olika avläsningar

PRIO_NUM = {"min": 1, "low": 2, "default": 3, "high": 4, "urgent": 5}
LEVEL_PRIORITY = {"critical": "urgent", "warning": "high", "info": "default"}
LEVEL_TAGS = {"critical": "rotating_light", "warning": "warning", "info": "information_source"}


class AlertEngine:
    def __init__(self, cfg: Config, store: Store, notifier: Notifier):
        self.cfg = cfg
        self.store = store
        self.notifier = notifier
        self.active: dict[str, ActiveAlert] = {}
        self.fail_count = 0
        self.compressor_last_on = time.time()
        self.dm_below_since: float | None = None
        self.start_wanted_since: float | None = None
        self.defrost_alarm_since: float | None = None
        self.defrost_seen = 0.0

    async def set(self, code: str, on: bool, level: str, title: str, message: str = "") -> None:
        now = time.time()
        cur = self.active.get(code)
        if on:
            if cur is None:
                self.active[code] = ActiveAlert(code, level, title, message, now, now)
                self.store.add_event(level, code, f"{title}. {message}")
                await self.notifier.push("Nibe: " + title, message,
                                         LEVEL_PRIORITY[level], LEVEL_TAGS[level])
            else:
                cur.message, cur.title = message, title
                if now - cur.last_sent > self.cfg.repeat_minutes * 60 and level != "info":
                    cur.last_sent = now
                    await self.notifier.push("Nibe (pågår): " + title, message,
                                             LEVEL_PRIORITY[level], LEVEL_TAGS[level])
        elif cur is not None:
            del self.active[code]
            mins = int((now - cur.since) / 60)
            msg = f"Över: {cur.title} (pågick {mins} min)"
            self.store.add_event("ok", code, msg)
            if cur.level != "info":
                await self.notifier.push("Nibe: OK igen", msg, "default", "white_check_mark")

    async def comm_result(self, ok: bool, error: str = "") -> None:
        self.fail_count = 0 if ok else self.fail_count + 1
        if ok:
            await self.notifier.heartbeat(True)
        elif self.fail_count == self.cfg.comm_fail_count:
            await self.notifier.heartbeat(False)
        await self.set(
            "comm_lost",
            self.fail_count >= self.cfg.comm_fail_count,
            "critical", "Värmepumpen svarar inte",
            "Kontrollera säkringarna (alla tre faserna) och att pumpen har ström. "
            f"Senaste fel: {error}",
        )

    async def filter_result(self, drop: int | None) -> None:
        limit = self.cfg.filter_drop_percent
        await self.set("filter", bool(limit) and drop is not None and drop >= limit, "info", "Dags att titta på luftfiltret",
                       f"Luftflödet är {drop} % lägre än som bäst vid samma fläktfart.")

    async def evaluate(self, v: dict[str, dict]) -> None:
        def val(k):
            return (v.get(k) or {}).get("value")

        now = time.time()

        # 1. Larm från pumpen själv
        alarm = val("alarm_number") or 0
        other = val("alarm_number_other") or 0
        inverter = val("inverter_alarm") or 0
        fault = val("inverter_fault") or 0
        class1 = val("class1_alarm") or 0
        if DEFROST_ALARM not in (alarm, other):
            self.defrost_alarm_since = None
        else:
            self.defrost_alarm_since = self.defrost_alarm_since or now
            if val("defrosting"):
                self.defrost_seen = now
            total = (now - self.defrost_alarm_since) / 60
            outside = (now - max(self.defrost_alarm_since, self.defrost_seen)) / 60
            if total < DEFROST_MAX_MINUTES and outside < DEFROST_GRACE_MINUTES:
                alarm = 0 if alarm == DEFROST_ALARM else alarm
                other = 0 if other == DEFROST_ALARM else other
        parts = []
        if alarm:
            parts.append(f"larmnummer {int(alarm)}")
        if other and other != alarm:
            parts.append(f"övrigt larm {int(other)}")
        if inverter:
            parts.append(f"inverterkod {int(inverter)}")
        if fault:
            parts.append(f"inverterfel {int(fault)}")
        if class1:
            parts.append("klass 1-larm")
        await self.set("pump_alarm", bool(parts), "critical", "Pumpen visar larm",
                        ", ".join(parts).capitalize() + ". Se displayen och manualens larmlista.")

        # 2. Kompressorn borde gå men står still
        comp_on = val("compressor_status") == 1 or (val("compressor_freq") or 0) > 0
        if comp_on:
            self.compressor_last_on = now
        dm = val("degree_minutes")
        if dm is not None and dm < self.cfg.dm_should_run:
            self.dm_below_since = self.dm_below_since or now
        else:
            self.dm_below_since = None
        idle_min = (now - self.compressor_last_on) / 60
        should = (
            not comp_on
            and self.dm_below_since is not None
            and (now - self.dm_below_since) / 60 >= self.cfg.compressor_idle_minutes
            and idle_min >= self.cfg.compressor_idle_minutes
        )
        # 32175 (blockerade kompressorer) används inte: den riktiga pumpen visar 2 även när allt går normalt
        blocked = val("blocked")
        extra = " Pumpen rapporterar att kompressorn är blockerad." if blocked else ""
        await self.set(
            "compressor_idle", should, "critical", "Kompressorn står still trots värmebehov",
            f"Gradminuter {dm}. "
            f"Den har inte gått på {int(idle_min)} min. Kan vara en löst säkring eller ett larm.{extra}",
        )

        # 3. Pumpen begär start men kompressorn kommer inte igång. Märks tidigare än gradminuterna.
        # Bara varning: hur S735 använder registret för begärd frekvens är inte kontrollerat mot en riktig pump.
        waiting = (val("time_to_start") or 0) > 0 or val("defrosting") or blocked or val("priority") == 10
        if not comp_on and (val("compressor_requested") or 0) > 0 and not waiting:
            self.start_wanted_since = self.start_wanted_since or now
        else:
            self.start_wanted_since = None
        wanted_min = (now - self.start_wanted_since) / 60 if self.start_wanted_since else 0
        await self.set(
            "start_failed", wanted_min >= self.cfg.start_fail_minutes, "warning", "Kompressorn startar inte",
            f"Pumpen har begärt start i {int(wanted_min)} min men kompressorn står still. "
            "Kontrollera pumpens säkringar, alla tre faserna.",
        )

        # 4. Frysvakt och kalla temperaturer
        supply, ret, hw = val("supply"), val("return"), val("hw_top")
        cold_out = (val("outdoor") if val("outdoor") is not None else -99) < 5  # på sommaren är låg framledning normalt
        await self.set("supply_low", cold_out and supply is not None and supply < self.cfg.supply_min_c, "warning", "Låg framledningstemperatur",
                        f"Framledningen är {supply} °C. Risk att värmen inte räcker, tänk på garaget.")
        await self.set("return_low", cold_out and ret is not None and ret < self.cfg.return_min_c, "warning", "Låg returtemperatur",
                        f"Returen är {ret} °C. Kontrollera att pumpen värmer.")
        await self.set("hw_low", hw is not None and hw < self.cfg.hot_water_min_c, "warning", "Lågt varmvatten",
                        f"Varmvattnet är {hw} °C.")

        # 5. Eltillsats (info)
        if self.cfg.notify_add_heat:
            p = val("add_heat_power") or 0
            await self.set("add_heat", p > 0, "info", "Eltillsatsen går", f"Effekt {p} kW.")
