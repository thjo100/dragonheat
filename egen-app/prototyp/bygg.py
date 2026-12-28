"""Bygger den klickbara prototypen: hela appen i en enda HTML-fil, med påhittade mätvärden.

    python prototyp/bygg.py            # skriver prototyp/varmepumpen.html

Sidan är samma index.html som i den riktiga appen. Bara svaren från servern är utbytta (mock.js), så
prototypen kan inte visa något som appen inte har. Värdena är låsta i tid, så samma kod ger samma fil.
"""
from __future__ import annotations

import json
import math
import os
import random
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app import __version__, guide  # noqa: E402
from app.add_rule import STOP_REGISTER, AddRule  # noqa: E402
from app.alerts import AlertEngine  # noqa: E402
from app.config import Config  # noqa: E402
from app.energy import EnergyMeter  # noqa: E402
from app.garage import Garage  # noqa: E402
from app.garage_limits import describe  # noqa: E402
from app.registers import DASHBOARD, PRIORITY_SV, SETTINGS, load_registers  # noqa: E402
from app.store import Store  # noqa: E402
from simulator import BASE  # noqa: E402

PRICE = 1.6
OUT = HERE / "varmepumpen.html"


def outdoor(ts: float) -> float:
    d = ts / 86400
    return -9 + 7 * math.sin(d / 3.1) + 3 * math.sin(d / 1.3) + 2.5 * math.sin(d % 1 * 6.28 - 2)


def energy(now: float) -> tuple[dict, dict]:
    """30 dygn: elpatronen hjälper till när det är kallt, och på kvällar med eld i kaminen behövs mindre."""
    meter, rnd = EnergyMeter(sqlite3.connect(":memory:"), PRICE), random.Random(4)
    current = int(now // 3600) * 3600
    for hour in range(current - 29 * 86400, current, 3600):
        t, out = time.localtime(hour), outdoor(hour)
        fire = 0.55 if 17 <= t.tm_hour <= 22 and t.tm_yday % 3 else 1
        need = max(0.4, (17 - out) * 0.135) * fire
        hw = {7: 0.95, 21: 0.95, 3: 0.35, 12: 0.35, 18: 0.35}.get(t.tm_hour, 0)
        heat = min(need, 4.3 - hw)
        add = (need - heat) * 0.95
        heat_in, hw_in = heat / (3.55 + out * 0.035 + rnd.uniform(-0.12, 0.12)), hw / (2.65 + rnd.uniform(-0.1, 0.1))
        run, defrost = min(3600, 1500 * (heat + hw)), rnd.random() < 0.12
        meter._add(hour, heat_out=heat + add, hw_out=hw, heat_in=heat_in, hw_in=hw_in, heat_add=add, hw_add=0,
                   power_kwh=(heat_in + hw_in + add) * 1.02, add_kwh=add, covered_s=3600, comp_s=run,
                   starts=int(run < 3500 and rnd.random() < 0.6), defrost_s=360 * defrost, defrosts=int(defrost),
                   outdoor_sum=out, outdoor_n=1)
    days = meter.days(30, today=datetime.fromtimestamp(now).date())
    return days, {d["date"]: meter.day(datetime.fromisoformat(d["date"]).date())["hours"] for d in days["days"]}


def history(now: float) -> dict[str, list]:
    """Ett dygn, ett värde var fjärde minut."""
    rnd, out = random.Random(5), {}
    for ts in range(int(now) - 86400, int(now) + 1, 240):
        o, minute = outdoor(ts), ts // 60
        on, hw = minute % 95 > 13, minute % 480
        freq = 48 + 6 * math.sin(ts / 2000) if on else 0
        supply = 29 - o * 0.35 - (0 if on else 2.5) + rnd.uniform(-0.15, 0.15)
        door = 7 * math.exp(-(((ts - now + 50400) / 1500) ** 2))  # porten står öppen en stund
        for key, value in {
            "outdoor": o, "supply": supply, "return": supply - (5.1 if on else 1.5), "calc_supply": 29.5 - o * 0.35,
            "room": 21.3 + 0.5 * math.sin(ts / 9000), "exhaust_air": 21.6 + 0.4 * math.sin(ts / 9000),
            "hw_top": 44 + hw / 5.5 if hw < 35 else 50.4 - hw / 75, "hw_charge": 38 + hw / 4.5 if hw < 35 else 46 - hw / 60,
            "compressor_freq": freq, "power_now": 1.35 + freq / 300 if on else 0.11, "add_heat_power": 0,
            "degree_minutes": -140 - 120 * math.sin(ts / 7000), "airflow": 168 + rnd.uniform(-3, 3),
            "garage_air": 16 + 0.5 * math.sin(ts / 8000) - door, "garage_supply": 27.5 + 1.5 * math.sin(ts / 2600),
            "garage_return": 23 + 0.8 * math.sin(ts / 2600 - 0.6),
        }.items():
            out.setdefault(key, []).append([ts, round(value, 2)])
    return out


def status(now: float, hist: dict, regs: dict, today: dict) -> dict:
    values = {}
    latest = {k: round(v[-1][1], 1) for k, v in hist.items()}
    heat = {"compressor_freq": 52, "compressor_power": 1390, "power_now": 1.52, "flow": 13.1,
            "return": round(latest["supply"] - 5.1, 1), "condenser": latest["supply"]}
    for key, number in DASHBOARD.items():
        value = heat.get(key, latest.get(key, BASE.get(number)))
        if value is not None:
            values[key] = {"raw": value, "value": value, "text": None, "unit": regs[number].unit,
                           "title": regs[number].title, "number": number}
    values["outdoor_avg"]["value"] = round(latest["outdoor"] - 0.8, 1)
    values["priority"]["text"] = PRIORITY_SV["30"]
    kw = 13.1 / 60 * 4.19 * 5.1
    air = hist["garage_air"]
    config, store = Config(host=""), Store(":memory:")
    engine = AlertEngine(config, store, None)
    rule = AddRule(None, regs[STOP_REGISTER], store, engine, Garage(config, engine))
    rule.reason = "Regeln är av."
    return {
        "values": values, "updated": now, "online": True, "error": None, "missing": [], "reason": "Går",
        "full_speed": False, "cop_total": 2.91, "filter_drop": 3,
        "live": {"heat_kw": round(kw, 2), "cop": round(kw / 1.39, 1)}, "version": __version__, "commit": "",
        "alerts": [], "health": guide.health(Config(host=""), values, today, latest["garage_air"]),
        "compressor": {"on": True, "state_minutes": 64, "last_off_minutes": 6, "last_on_minutes": 82,
                       "last_stop_reason": "Avfrostning", "runtime_today_h": 9.4, "starts_today": 2},
        "garage": {
            "sensors": {k: {"value": latest[k], "last": latest[k], "seen": now}
                        for k in ("garage_air", "garage_supply", "garage_return")},
            "heat_reaches_floor": True, "found": {}, "lowest_24h": round(min(v for _, v in air), 1),
            "warn_c": 10, "critical_c": 5, "delay_minutes": 30, "settings": describe(Config(host=""))},
        "add_rule": rule.summary(),
        "word_order": "low_first", "write_enabled": True, "poll_seconds": 30,
        "settings": [{**s, **regs[DASHBOARD[s["key"]]].to_dict()} for s in SETTINGS],
    }


def events(now: float) -> list[dict]:
    rows = [(204, "info", "Kompressorn startade efter 6 min stopp"),
            (210, "info", "Kompressorn stannade efter 82 min drift (Avfrostning)"),
            (365, "ok", "Över: Eltillsatsen går (pågick 55 min)"), (420, "info", "Eltillsatsen går. Effekt 0,5 kW."),
            (687, "info", "Kompressorn startade efter 13 min stopp"),
            (700, "info", "Kompressorn stannade efter 88 min drift (Inget behov just nu)"),
            (1500, "info", f"Appen bytte version från 0.2.0 till {__version__}")]
    return [{"ts": now - m * 60, "level": level, "code": "", "message": text} for m, level, text in rows]


def data() -> dict:
    os.environ["TZ"] = "Europe/Stockholm"
    time.tzset()
    now = datetime(2026, 12, 22, 20, 0).timestamp()
    regs, hist = load_registers(), history(now)
    days, hours = energy(now)
    return {
        "snap": now, "status": status(now, hist, regs, days["days"][-1]), "guide": guide.build(Config(host=""), {}), "energy": days, "hours": hours, "history": hist,
        "events": events(now),
        "registers": [[r.number, r.title, r.unit, r.writable, r.to_dict()["min"], r.to_dict()["max"]]
                      for r in sorted(regs.values(), key=lambda r: r.number)],
    }


def replace(page: str, old: str, new: str) -> str:
    if page.count(old) != 1:
        raise SystemExit(f"Hittar inte exakt ett ställe i index.html för: {old[:60]}")
    return page.replace(old, new)


def build() -> str:
    page = (HERE.parent / "app/static/index.html").read_text(encoding="utf-8")
    for line in ('<link rel="manifest" href="/manifest.webmanifest">\n',
                 '<link rel="icon" href="/static/icon.svg" type="image/svg+xml">\n',
                 '<link rel="apple-touch-icon" href="/static/icon.svg">\n'):
        page = replace(page, line, "")
    page = replace(page, "<title>Värmepumpen</title>", '''<title>Värmepumpen, el och COP</title>
<meta name="claude:search" content="Klickbar prototyp av en app för en frånluftsvärmepump som läses över Modbus TCP. Visar COP, el per dygn och timme, kostnad, kompressorns drift, garagets temperaturer, grafer, inställningar och versionsnummer, plus en omvärldskoll med källor. Man kan välja läge för att se hur larmen ser ut. Alla mätvärden är påhittade.">''')
    page = replace(page, "</style>", '''  .demo { background: var(--ink); color: var(--bg); font-size: 14px; padding: 8px 16px; }
  .demo .row { justify-content: center; } .demo select { min-height: 36px; padding: 4px 8px; }
  .scan td:first-child { width: 38%; } #scan a { color: var(--accent); }
</style>''')
    page = replace(page, "<body>\n", '''<body>
<div class="demo"><div class="row"><span>Prototyp med påhittade mätvärden.</span><label for="scene">Visa</label>
  <select id="scene"><option value="normal">Allt är bra</option><option value="filter">Smutsigt filter</option><option value="cold">Frysrisk i garaget</option><option value="start">Kompressorn står still</option><option value="dead">Pumpen svarar inte</option></select></div></div>
''')
    page = replace(page, '    <button role="tab" data-tab="all"', '    <button role="tab" data-tab="scan" aria-selected="false">Omvärldskoll</button>\n    <button role="tab" data-tab="all"')
    page = replace(page, '  <section id="all"', (HERE / "omvarld.html").read_text(encoding="utf-8") + '\n  <section id="all"')
    page = replace(page, '<a class="act" href="/api/energy.csv" download>Ladda ner som CSV</a>', '<span class="sub">I den riktiga appen går tabellen att ladda ner som CSV.</span>')
    blob = json.dumps(data(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    mock = (HERE / "mock.js").read_text(encoding="utf-8").replace("__DATA__", blob)
    return replace(page, "<script>\n{\nconst $", f"<script>\n{mock}</script>\n<script>\n{{\nconst $")


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"Skrev {OUT} ({OUT.stat().st_size // 1024} kB), version {__version__}")
