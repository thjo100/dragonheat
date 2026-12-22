"""Larmregler som bygger på tid testas direkt, med en klocka som testet styr."""
import asyncio

import pytest

from app import alerts
from app.config import Config, load_config


class FakeStore:
    def add_event(self, *args):
        pass


class FakeNotifier:
    def __init__(self):
        self.sent = []
        self.beats = []

    async def push(self, title, message, priority="default", tags=""):
        self.sent.append((title, priority))

    async def heartbeat(self, ok):
        self.beats.append(ok)


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 1_000_000.0

        def time(self):
            return self.now

    c = Clock()
    monkeypatch.setattr(alerts, "time", c)
    return c


@pytest.fixture
def engine(clock):
    return alerts.AlertEngine(Config(host="x"), FakeStore(), FakeNotifier())


def evaluate(engine, **values):
    asyncio.run(engine.evaluate({k: {"value": v} for k, v in values.items()}))


def test_compressor_idle_needs_30_minutes_of_heat_demand(engine, clock):
    idle = {"compressor_status": 0, "compressor_freq": 0, "degree_minutes": -900}
    evaluate(engine, **idle)
    clock.now += 29 * 60
    evaluate(engine, **idle)
    assert "compressor_idle" not in engine.active
    clock.now += 60
    evaluate(engine, **idle)
    assert "compressor_idle" in engine.active
    evaluate(engine, compressor_status=1, degree_minutes=-900)
    assert "compressor_idle" not in engine.active
    assert [p for _, p in engine.notifier.sent] == ["urgent", "default"]


def test_idle_compressor_without_demand_is_normal(engine, clock):
    for _ in range(5):
        evaluate(engine, compressor_status=0, compressor_freq=0, degree_minutes=-50)
        clock.now += 3600
    assert engine.active == {}


def test_compressor_that_never_starts(engine, clock):
    wants = {"compressor_status": 0, "compressor_freq": 0, "compressor_requested": 60, "priority": 30}
    evaluate(engine, **wants)
    clock.now += 20 * 60
    evaluate(engine, **wants, time_to_start=5)  # pumpens egen väntetid är inget fel
    assert "start_failed" not in engine.active
    evaluate(engine, **wants)
    clock.now += 20 * 60
    evaluate(engine, **wants)
    assert "start_failed" in engine.active
    evaluate(engine, compressor_status=1, compressor_requested=60)
    assert "start_failed" not in engine.active


def test_low_supply_only_alerts_when_cold_outside(engine):
    evaluate(engine, supply=16.0, outdoor=15.0)
    assert "supply_low" not in engine.active
    evaluate(engine, supply=16.0, outdoor=-20.0)
    assert "supply_low" in engine.active


def test_comm_lost_after_three_failures_and_heartbeat_stops(engine):
    async def run():
        for ok in (True, False, False):
            await engine.comm_result(ok)
        assert "comm_lost" not in engine.active
        await engine.comm_result(False)
    asyncio.run(run())
    assert "comm_lost" in engine.active
    assert engine.notifier.beats == [True, False]


def test_example_config_loads(monkeypatch):
    from conftest import ROOT
    monkeypatch.delenv("NIBE_DB", raising=False)
    cfg = load_config(str(ROOT / "config.example.toml"))
    assert cfg.write_password == "" and cfg.ntfy_topic == "" and cfg.heartbeat_url == ""


def test_alarm_221_is_silent_during_a_normal_defrost(engine, clock):
    defrost = {"compressor_status": 0, "alarm_number": 221, "defrosting": 1, "degree_minutes": -780}
    evaluate(engine, **defrost)
    clock.now += 10 * 60
    evaluate(engine, **defrost)
    clock.now += 30
    evaluate(engine, **(defrost | {"defrosting": 0}))  # numret ligger kvar en avläsning till
    clock.now += 30
    evaluate(engine, compressor_status=1, alarm_number=0, defrosting=0, degree_minutes=-789)
    assert engine.notifier.sent == []


def test_second_alarm_register_is_also_silent_during_defrost(engine, clock):
    evaluate(engine, compressor_status=0, alarm_number=0, alarm_number_other=221, defrosting=1)
    assert engine.notifier.sent == []


def test_alarm_221_that_stays_is_reported(engine, clock):
    evaluate(engine, compressor_status=1, alarm_number=221, defrosting=0)
    clock.now += 3 * 60
    evaluate(engine, compressor_status=1, alarm_number=221, defrosting=0)
    assert "pump_alarm" in engine.active


def test_defrost_that_never_ends_is_reported(engine, clock):
    for _ in range(4):
        evaluate(engine, compressor_status=0, alarm_number=221, defrosting=1)
        clock.now += 10 * 60
    assert "pump_alarm" in engine.active


def test_other_alarms_during_defrost_are_reported_at_once(engine, clock):
    evaluate(engine, compressor_status=0, alarm_number=163, defrosting=1)
    assert "pump_alarm" in engine.active
