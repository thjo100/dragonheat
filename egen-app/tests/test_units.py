"""Enhetstester för delarna, utan nätverk och utan pump."""
import asyncio
import re
import sqlite3
import time

import httpx
import pytest
from conftest import ROOT

from app import __version__, alerts
from app.backup import backup
from app.config import Config, load_config
from app.modbus_client import NibeModbus, PumpError
from app.registers import load_registers
from app.store import Store

REGS = load_registers()


@pytest.fixture(scope="module")
def main(tmp_path_factory):
    """app.main läser config när den importeras, därför behövs en riktig fil."""
    folder = tmp_path_factory.mktemp("main")
    (folder / "config.toml").write_text('[pump]\nhost = "127.0.0.1"\n', encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("NIBE_CONFIG", str(folder / "config.toml"))
        mp.setenv("NIBE_DB", str(folder / "nibe.db"))
        from app import main
        yield main


def values(**kw):
    return {k: {"value": v, "raw": v} for k, v in kw.items()}


# ---------- version ----------
def test_version_has_a_changelog_entry():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    newest = re.search(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).group(1)
    assert newest == __version__


def test_version_change_is_logged_once(tmp_path):
    store = Store(str(tmp_path / "x.db"))
    for v in ("1.0.0", "1.0.0", "1.1.0", "1.1.0"):
        store.note_version(v)
    assert sorted(e["message"] for e in store.events()) == [
        "Appen bytte version från 1.0.0 till 1.1.0", "Appen startade för första gången med version 1.0.0"]


# ---------- säkerhetskopia ----------
def test_backup_is_complete_and_old_ones_are_removed(tmp_path, monkeypatch):
    db = tmp_path / "nibe.db"
    store = Store(str(db))
    store.add_samples({"supply": 35.0})
    for i in range(7):
        monkeypatch.setattr(time, "strftime", lambda _f, i=i: f"2026122{i}-120000")
        last = backup(str(db))
    copies = sorted(p.name for p in last.parent.iterdir())
    assert len(copies) == 5 and copies[0].startswith("nibe-20261222")
    assert sqlite3.connect(last).execute("SELECT value FROM samples").fetchall() == [(35.0,)]


def test_backup_without_history(tmp_path):
    assert backup(str(tmp_path / "saknas.db")) is None


# ---------- historik ----------
def test_store_history_lowest_and_prune(tmp_path):
    store, now = Store(str(tmp_path / "x.db")), int(time.time())
    for age_h, v in ((500 * 24, 1.0), (30, 5.0), (2, 12.0), (1, 14.0)):
        store.add_samples({"garage_air": v, "text": "nej", "none": None}, ts=now - age_h * 3600)
    assert [v for _, v in store.history("garage_air", hours=24)] == [12.0, 14.0]
    assert store.lowest("garage_air") == 12.0
    assert store.lowest("finns_inte") is None
    assert store.history("text") == []
    store.prune(days=400)
    assert store.lowest("garage_air", hours=1e5) == 5.0


# ---------- inställningsfilen ----------
def test_config_sections(tmp_path, monkeypatch):
    monkeypatch.delenv("NIBE_DB", raising=False)
    f = tmp_path / "c.toml"
    f.write_text('[pump]\nhost = "p"\n[garage]\nair_host = "a"\nwarn_c = 8\nunknown = 1\n[energy]\nprice_per_kwh = 1.5\n'
                 '[alerts]\nstart_fail_minutes = 9\nphase_min_amp = 0.2\n', encoding="utf-8")
    c = load_config(str(f))
    assert (c.host, c.port, c.garage_air_host, c.garage_warn_c, c.garage_critical_c) == ("p", 502, "a", 8, 5)
    assert (c.price_per_kwh, c.start_fail_minutes, c.write_password) == (1.5, 9, "")


# ---------- modbus ----------
def test_register_addresses():
    assert (REGS[30002].kind, REGS[30002].address) == ("input", 1)
    assert (REGS[40027].kind, REGS[40027].address) == ("holding", 26)


@pytest.mark.parametrize("number, words, order, expected", [
    (30002, [0xFF85], "low_first", -123), (30002, [215], "low_first", 215),
    (31088, [92, 0], "low_first", 92), (31088, [0, 92], "high_first", 92), (31088, [0xFFFF, 0xFFFF], "low_first", -1),
    (40031, [0x00FE], "low_first", -2),
])
def test_raw_words_become_numbers(number, words, order, expected):
    assert NibeModbus("x")._combine(words, REGS[number], order) == expected


def read_with(words, reg, **kw):
    client = NibeModbus("x", **kw)

    async def fake(_reg):
        return words
    client._read_raw = fake
    return client, asyncio.run(client.read(reg))


def test_read_scales_and_recognises_missing_sensor():
    assert read_with([0xFF85], REGS[30002])[1]["value"] == -12.3
    assert read_with([0x8000], REGS[30002])[1]["value"] is None
    assert read_with([30], REGS[31029])[1]["text"] == "Heat"


@pytest.mark.parametrize("words, order", [([92, 0], "low_first"), ([0, 92], "high_first")])
def test_word_order_is_detected(words, order):
    client, _ = read_with(words, REGS[31088])
    assert asyncio.run(client.detect_word_order(REGS[31088])) == order


@pytest.mark.parametrize("number, value, text", [(30002, 5, "inte att skriva"), (40027, 16, "utanför"), (40027, -1, "utanför")])
def test_unsafe_writes_are_stopped_before_the_pump(number, value, text):
    with pytest.raises(PumpError, match=text):
        asyncio.run(NibeModbus("192.0.2.1").write(REGS[number], value))


# ---------- kompressorn ----------
@pytest.mark.parametrize("v, reason", [
    ({"compressor_status": 1}, "Går"), ({"alarm_number": 162}, "Larm 162"), ({"defrosting": 1}, "Avfrostning"),
    ({"blocked": 1}, "Blockerad"), ({"time_to_start": 4}, "Väntar på omstart (4 min)"), ({"priority": 10}, "Inget behov just nu"),
    ({"degree_minutes": -20}, "Inget behov (gradminuter nära noll)"), ({"degree_minutes": -500}, "Okänd, kontrollera pumpen"),
])
def test_stop_reason(main, v, reason):
    assert main.stop_reason(values(**v)) == reason


def test_compressor_tracker(main, monkeypatch):
    class Clock:
        now = time.time()
        localtime, mktime = staticmethod(time.localtime), staticmethod(time.mktime)

        def time(self):
            return self.now
    clock = Clock()
    monkeypatch.setattr(main, "time", clock)
    t = main.CompressorTracker()
    for minutes, on in ((0, True), (50, False), (12, True), (5, True)):
        clock.now += minutes * 60
        t.update(on, "Inget behov just nu")
    s = t.summary()
    assert (s["on"], s["state_minutes"], s["last_on_minutes"], s["last_off_minutes"]) == (True, 5, 50, 12)
    assert s["last_stop_reason"] == "Inget behov just nu"


def test_live_cop(main):
    v = values(flow=12.0, condenser=35.0, compressor_power=1200, **{"return": 30.0})
    assert main.live_heat(v, True) == {"heat_kw": 4.19, "cop": 3.5}
    assert main.live_heat(v, False) is None
    assert main.live_heat(values(condenser=35.0, compressor_power=1200, **{"return": 30.0}), True) is None  # inget flöde
    assert main.live_heat({**v, "compressor_power": {"value": 120}}, True) is None  # orimligt


# ---------- notiser ----------
def notifier(handler, **cfg):
    n = alerts.Notifier(Config(host="x", **cfg))
    n.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return n


def test_push_and_heartbeat():
    seen = []

    def handler(request):
        seen.append((str(request.url), request.content.decode()))
        return httpx.Response(200)

    async def run():
        n = notifier(handler, ntfy_topic="hemligt", heartbeat_url="https://hc.example/abc")
        await n.push("Frysrisk", "Kallt", "urgent", "warning")
        await n.heartbeat(True)
        await n.heartbeat(False)
        await notifier(handler).push("Ingen mottagare", "")
    asyncio.run(run())
    assert [u for u, _ in seen] == ["https://ntfy.sh", "https://hc.example/abc", "https://hc.example/abc/fail"]
    assert '"priority":5' in seen[0][1].replace(" ", "")


def test_push_failure_does_not_stop_the_app():
    def handler(_request):
        raise httpx.ConnectError("inget internet")
    asyncio.run(notifier(handler, ntfy_topic="x").push("a", "b"))


def test_alert_is_repeated_but_not_spammed(monkeypatch):
    class Log:
        sent, now = [], 1e6

        def add_event(self, *a):
            pass

        async def push(self, title, *a):
            self.sent.append(title)

        def time(self):
            return self.now
    log = Log()
    monkeypatch.setattr(alerts, "time", log)
    engine = alerts.AlertEngine(Config(host="x", repeat_minutes=120), log, log)
    for _ in range(5 * 60):
        asyncio.run(engine.set("x", True, "critical", "Fel"))
        log.now += 60
    assert log.sent == ["Nibe: Fel", "Nibe (pågår): Fel", "Nibe (pågår): Fel"]


def test_full_speed_and_lifetime_cop(main):
    def v(**kw):
        return {k: {"value": x} for k, x in kw.items()}
    assert main.at_full_speed(v(compressor_freq=95.0, compressor_max=95))
    assert not main.at_full_speed(v(compressor_freq=60.0, compressor_max=95))
    assert not main.at_full_speed(v(compressor_freq=0, compressor_max=0)) and not main.at_full_speed({})
    assert main.lifetime_cop(v(produced_total=516.6, consumed_total=248.1)) == 2.08  # riktiga värden 2026-12-22
    assert main.lifetime_cop({}) is None
