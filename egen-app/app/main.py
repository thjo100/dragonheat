"""Webbserver + bakgrundsavläsning för Nibe S735."""
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, guide
from .add_rule import DEFAULTS as RULE_KEYS
from .add_rule import STOP_REGISTER, AddRule
from .airflow import daily_ratio, drop_percent
from .alerts import DEFROST_ALARM, AlertEngine, Notifier
from .config import load_config
from .energy import EnergyMeter
from .garage import Garage
from .garage_limits import KEYS as LIMIT_KEYS
from .garage_limits import GarageLimits
from .modbus_client import NibeModbus, PumpError
from .registers import DASHBOARD, PRIORITY_SV, SETTINGS, load_registers
from .store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nibe")

COMMIT = os.environ.get("NIBE_COMMIT", "")[:7]
cfg = load_config()
REGS = load_registers()
store = Store(cfg.db_path)
limits = GarageLimits(cfg, store)
energy = EnergyMeter(store.db, cfg.price_per_kwh)
pump = NibeModbus(cfg.host, cfg.port, cfg.unit_id, cfg.word_order)
notifier = Notifier(cfg)
engine = AlertEngine(cfg, store, notifier)
garage = Garage(cfg, engine)
GARAGE_KEYS = [s[0] for s in garage.sensors]
add_rule = AddRule(pump, REGS[STOP_REGISTER], store, engine, garage)

class CompressorTracker:
    """Håller koll på när kompressorn startar och stannar."""

    def __init__(self):
        self.on: bool | None = None
        self.since: float = time.time()
        self.last_off_minutes: float | None = None
        self.last_on_minutes: float | None = None
        self.last_stop_reason: str | None = None

    def update(self, on: bool, reason: str) -> None:
        now = time.time()
        if self.on is None:
            self.on, self.since = on, now
            return
        if on != self.on:
            mins = (now - self.since) / 60
            if on:
                self.last_off_minutes = mins
                store.add_event("info", "comp_start", f"Kompressorn startade efter {mins:.0f} min stopp")
            else:
                self.last_on_minutes = mins
                self.last_stop_reason = reason
                store.add_event("info", "comp_stop", f"Kompressorn stannade efter {mins:.0f} min drift ({reason})")
            self.on, self.since = on, now

    def summary(self) -> dict:
        now = time.time()
        midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
        rows = store.history_raw("compressor_on", midnight)
        run_s, starts, prev = 0.0, 0, None
        for ts, v in rows:
            if prev is not None and prev[1] >= 1:
                run_s += ts - prev[0]
            if v >= 1 and (prev is None or prev[1] < 1):
                starts += 1 if prev is not None else 0
            prev = (ts, v)
        return {
            "on": self.on,
            "state_minutes": round((now - self.since) / 60),
            "last_off_minutes": None if self.last_off_minutes is None else round(self.last_off_minutes),
            "last_on_minutes": None if self.last_on_minutes is None else round(self.last_on_minutes),
            "last_stop_reason": self.last_stop_reason,
            "runtime_today_h": round(run_s / 3600, 1),
            "starts_today": starts,
        }


def stop_reason(v: dict) -> str:
    def g(k):
        return (v.get(k) or {}).get("value")
    if g("compressor_status") == 1 or (g("compressor_freq") or 0) > 0:
        return "Går"
    if g("defrosting") and g("alarm_number") == DEFROST_ALARM:
        return "Avfrostning"
    if g("alarm_number"):
        return f"Larm {int(g('alarm_number'))}"
    if g("defrosting"):
        return "Avfrostning"
    if g("blocked"):
        return "Blockerad"
    if (g("time_to_start") or 0) > 0:
        return f"Väntar på omstart ({int(g('time_to_start'))} min)"
    if (v.get("priority") or {}).get("raw") == 10:
        return "Inget behov just nu"
    if g("degree_minutes") is not None and g("degree_minutes") > -60:
        return "Inget behov (gradminuter nära noll)"
    return "Okänd, kontrollera pumpen"


def at_full_speed(v: dict) -> bool:
    """Kompressorn går på den högsta frekvens som pumpen tillåter, så mer värme måste komma från elpatronen."""
    freq, top = ((v.get(k) or {}).get("value") for k in ("compressor_freq", "compressor_max"))
    return bool(freq and top and freq >= top - 1)


def lifetime_cop(v: dict) -> float | None:
    made, used = ((v.get(k) or {}).get("value") for k in ("produced_total", "consumed_total"))
    return round(made / used, 2) if made and used and used >= 10 else None


def live_heat(v: dict, comp_on: bool) -> dict | None:
    """Uppskattad värmeeffekt och COP just nu: flöde x temperaturlyft över kondensorn.

    Kräver att pumpen redovisar flödet (BF1). Elpatronen antas sitta efter BT12 och räknas då inte med.
    """
    def g(k):
        return (v.get(k) or {}).get("value")
    flow, out, back, power = g("flow"), g("condenser"), g("return"), g("compressor_power")
    if not comp_on or not flow or flow <= 0 or None in (out, back, power) or power < 100 or out <= back:
        return None
    heat_kw = flow / 60 * 4.19 * (out - back)
    cop = heat_kw * 1000 / power
    return {"heat_kw": round(heat_kw, 2), "cop": round(cop, 1)} if cop < 10 else None


comp = CompressorTracker()
state: dict = {"values": {}, "updated": None, "online": False, "error": None, "missing": [],
               "live": None, "reason": None, "full_speed": False, "cop_total": None, "filter_drop": None}
# Register som pumpen svarat fel på (t.ex. tillbehör som inte finns) hoppas över en stund
skip_until: dict[int, float] = {}


async def poll_once() -> None:
    if pump.word_order == "auto":
        await pump.detect_word_order(REGS[31088])
    values: dict[str, dict] = {}
    missing = []
    ok_count = 0
    last_err = ""
    for key, num in DASHBOARD.items():
        reg = REGS.get(num)
        if reg is None or skip_until.get(num, 0) > time.time():
            continue
        try:
            r = await pump.read(reg)
            ok_count += 1
            values[key] = {**r, "unit": reg.unit, "title": reg.title, "number": num}
        except PumpError as exc:
            last_err = str(exc)
            if "Kan inte ansluta" in last_err or "timeout" in last_err.lower() or "No response" in last_err:
                break
            missing.append(num)
            skip_until[num] = time.time() + 3600
    if ok_count == 0:
        raise PumpError(last_err or "Inga svar från pumpen")
    p = values.get("priority")
    if p and p["raw"] is not None:
        p["text"] = PRIORITY_SV.get(str(p["raw"]), p["text"])
    state.update(values=values, updated=time.time(), online=True, error=None, missing=missing)
    on = values.get("compressor_status", {}).get("value") == 1 or (values.get("compressor_freq", {}).get("value") or 0) > 0
    reason = stop_reason(values)
    comp.update(on, reason)
    energy.update(values, on)
    state["live"] = live_heat(values, on)
    state["reason"] = reason
    state["full_speed"] = at_full_speed(values)
    state["cop_total"] = lifetime_cop(values)
    samples = {k: v["value"] for k, v in values.items()}
    samples["compressor_on"] = 1 if on else 0
    store.add_samples(samples)
    await engine.evaluate(values)
    await add_rule.step(values)


async def poller() -> None:
    n = 0
    while True:
        try:
            await poll_once()
            await engine.comm_result(True)
        except Exception as exc:
            log.warning("Avläsning misslyckades: %s", exc)
            state.update(online=False, error=str(exc))
            pump.close()
            await engine.comm_result(False, str(exc))
        n += 1
        if n % 2880 == 0:
            store.prune()
        await asyncio.sleep(cfg.poll_seconds)


async def filter_checker() -> None:
    while cfg.filter_drop_percent:
        try:
            state["filter_drop"] = drop_percent(daily_ratio(store.db, time.time()))
            await engine.filter_result(state["filter_drop"])
        except Exception:
            log.exception("Filterkontrollen misslyckades")
        await asyncio.sleep(6 * 3600)


async def day_checker() -> None:
    """Bedömer gårdagen. Körs ofta, men samma dygn ger bara en notis."""
    judged = None
    while True:
        yesterday = date.today() - timedelta(days=1)
        try:
            if yesterday != judged and time.localtime().tm_hour >= 7:  # inga sammanfattningar mitt i natten
                await engine.day_result(energy.day(yesterday))
                judged = yesterday
        except Exception:
            log.exception("Dygnskontrollen misslyckades")
        await asyncio.sleep(600)


async def garage_poller() -> None:
    """Egen slinga, så att fryslarmet fungerar även när pumpen inte svarar."""
    while garage.enabled:
        try:
            store.add_samples(await garage.poll())
        except Exception:
            log.exception("Garagets avläsning misslyckades")
        await asyncio.sleep(max(cfg.poll_seconds, 1))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log.info("Version %s %s", __version__, COMMIT)
    store.note_version(__version__)
    tasks = [asyncio.create_task(poller()), asyncio.create_task(garage_poller()), asyncio.create_task(filter_checker()),
             asyncio.create_task(day_checker())]
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    pump.close()  # en avbruten fråga kan ha lämnat ett halvt svar på linjen
    try:
        await asyncio.wait_for(add_rule.shutdown(), 6)  # Docker väntar tio sekunder
    except TimeoutError:
        log.warning("Hann inte släppa på elpatronen innan appen stängdes")
    pump.close()


app = FastAPI(title="Nibe S735", version=__version__, lifespan=lifespan)
STATIC = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def index():
    # Webbläsaren får spara sidan, men ska alltid fråga om det finns en nyare. Annars kan den gamla ligga kvar efter en uppgradering.
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(os.path.join(STATIC, "manifest.webmanifest"), media_type="application/manifest+json")


@app.get("/api/version")
async def version():
    return {"version": __version__, "commit": COMMIT}


@app.get("/api/status")
async def status():
    return {
        **state,
        "version": __version__,
        "commit": COMMIT,
        "health": guide.health(cfg, state["values"], energy.day(date.today()), garage.current("garage_air"), engine.add_stopped) if state["online"] else {},
        "alerts": [a.__dict__ for a in engine.active.values()],
        "compressor": comp.summary(),
        "garage": {**garage.summary(), "lowest_24h": store.lowest("garage_air")} if garage.enabled else None,
        "add_rule": add_rule.summary(),
        "word_order": pump.word_order,
        "write_enabled": bool(cfg.write_password),
        "settings": [
            {**s, **(REGS[DASHBOARD[s["key"]]].to_dict())} for s in SETTINGS
        ],
        "poll_seconds": cfg.poll_seconds,
    }


@app.get("/api/guide")
async def guide_texts():
    return guide.build(cfg, state["values"])


@app.get("/api/history")
async def history(keys: str, hours: float = 24):
    return {k: store.history(k, hours) for k in keys.split(",") if k in DASHBOARD or k in GARAGE_KEYS or k == "compressor_on"}


@app.get("/api/energy")
async def energy_days(days: int = 30):
    return energy.days(max(1, min(days, 400)))


@app.get("/api/energy/{day}")
async def energy_day(day: date):
    return energy.day(day)


@app.get("/api/energy.csv")
async def energy_csv(days: int = 400):
    cols = ["date", "total", "heat_in", "hw_in", "add", "unsplit", "heat_out", "hw_out", "cop", "cop_heat",
            "cop_hw", "cop_system", "outdoor", "comp_h", "starts", "defrosts", "logged_hours"]
    rows = energy.days(max(1, min(days, 3660)))["days"]
    # Semikolon och decimalkomma, så att filen öppnas rätt i svensk Excel
    lines = [";".join(cols)] + [
        ";".join("" if r[c] is None else str(r[c]).replace(".", ",") for c in cols) for r in rows]
    return PlainTextResponse("\ufeff" + "\n".join(lines) + "\n", media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=varmepumpen-energi.csv"})


@app.get("/api/events")
async def events(limit: int = 50):
    return store.events(limit)


@app.get("/api/registers")
async def registers(q: str = "", writable: bool = False):
    q = q.lower()
    out = [
        r.to_dict() for r in REGS.values()
        if (not q or q in r.title.lower() or q == str(r.number)) and (r.writable or not writable)
    ]
    return sorted(out, key=lambda r: r["number"])


@app.get("/api/registers/{number}")
async def read_register(number: int):
    reg = REGS.get(number)
    if not reg:
        raise HTTPException(404, "Okänt register")
    try:
        return {**reg.to_dict(), **(await pump.read(reg))}
    except PumpError as exc:
        raise HTTPException(502, str(exc)) from exc


class WriteBody(BaseModel):
    value: float
    password: str


def check_password(body: WriteBody) -> None:
    if not cfg.write_password:
        raise HTTPException(403, "Skrivning är avstängd (write_password saknas i config.toml)")
    if not hmac.compare_digest(body.password, cfg.write_password):
        raise HTTPException(401, "Fel lösenord")


def note_change(text: str, request: Request) -> None:
    msg = f"{text} (från {request.client.host if request.client else '?'})"
    store.add_event("change", "write", msg)
    log.info("Skrev %s", msg)


@app.post("/api/garage/{key}")
async def write_garage_limit(key: str, body: WriteBody, request: Request):
    """Garagets larmgränser. De gäller direkt och skickas aldrig till pumpen."""
    check_password(body)
    if key not in LIMIT_KEYS or not cfg.garage_air_host:
        raise HTTPException(404, "Okänd inställning")
    try:
        setting, value = limits.set(key, body.value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    garage.limits_changed()
    note_change(f"{setting['group']}, {setting['label'].lower()}: {setting['now']:g} -> {value:g} {setting['unit']}", request)
    return {"ok": True, "value": value}


@app.post("/api/add-rule/{key}")
async def write_add_rule(key: str, body: WriteBody, request: Request):
    """Regeln för elpatronen. Den ändrar pumpen direkt om det behövs, annars vid nästa avläsning."""
    check_password(body)
    if key not in RULE_KEYS:
        raise HTTPException(404, "Okänd inställning")
    try:
        setting, value = add_rule.change(key, body.value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    def text(v):
        return setting["options"][str(v)] if "options" in setting else f"{v:g} {setting['unit']}"
    note_change(f"{setting['group']}, {setting['label'].lower()}: {text(setting['now'])} -> {text(value)}", request)
    if state["online"]:
        await add_rule.step(state["values"])
    return {"ok": True, "value": value}


@app.post("/api/registers/{number}")
async def write_register(number: int, body: WriteBody, request: Request):
    check_password(body)
    reg = REGS.get(number)
    if not reg:
        raise HTTPException(404, "Okänt register")
    try:
        old = await pump.read(reg)
        raw = await pump.write(reg, body.value)
        new = await pump.read(reg)
    except PumpError as exc:
        raise HTTPException(400, str(exc)) from exc
    for key, num in DASHBOARD.items():  # visa det nya värdet direkt, utan att vänta på nästa avläsning
        if num == number and key in state["values"]:
            state["values"][key].update(new)
    note_change(f"{reg.title} ({number}): {old['value']} -> {new['value']}", request)
    return {"ok": True, "raw": raw, "value": new["value"]}
