"""Fryslarmet, med påhittade svar från modulerna och en klocka som testet styr."""
import asyncio

import httpx
import pytest

from app import alerts, garage
from app.config import Config
from app.garage import Garage, parse_temperatures


class Recorder:
    def __init__(self):
        self.sent = []

    def add_event(self, *args):
        pass

    async def push(self, title, message, priority="default", tags=""):
        self.sent.append((title, priority, message))


class Rig:
    def __init__(self, monkeypatch, **cfg):
        self.now, self.air, self.floor = 1_000_000.0, 16.0, (28.0, 23.0)
        monkeypatch.setattr(alerts, "time", self)
        monkeypatch.setattr(garage, "time", self)
        config = Config(host="x", garage_air_host="port", garage_floor_host="shunt", **cfg)
        self.out = Recorder()
        self.engine = alerts.AlertEngine(config, self.out, self.out)
        self.garage = Garage(config, self.engine, httpx.AsyncClient(transport=httpx.MockTransport(self.reply)))

    def time(self):
        return self.now

    def reply(self, request):
        temps = [self.air] if request.url.host == "port" else self.floor
        if temps[0] is None:
            raise httpx.ConnectError("borta")
        return httpx.Response(200, json={f"temperature:{100 + i}": {"id": 100 + i, "tC": t} for i, t in enumerate(temps)})

    def run(self, minutes, **values):
        self.__dict__.update(values)

        async def go():
            for _ in range(minutes):
                await self.garage.poll()
                self.now += 60
        asyncio.run(go())
        return set(self.engine.active)


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


def test_open_door_does_not_alarm(rig):
    assert rig.run(29, air=-5.0) == set()
    assert rig.run(60, air=14.0) == set()
    assert rig.out.sent == []


def test_warning_then_critical_then_ok(rig):
    assert rig.run(29, air=8.0) == set()
    assert rig.run(5) == {"garage_cold"}
    assert rig.run(35, air=4.0) == {"garage_cold", "garage_freeze"}
    assert rig.run(5, air=15.0) == set()
    assert [p for _, p, _ in rig.out.sent] == ["high", "urgent", "default", "default"]


def test_alarm_does_not_flutter_at_the_limit(rig):
    rig.run(35, air=9.9)
    assert rig.run(5, air=10.2) == {"garage_cold"}
    assert rig.run(5, air=10.6) == set()


def test_message_says_when_no_heat_reaches_the_floor(rig):
    rig.run(35, air=4.0, floor=(5.0, 5.0))
    assert "shunten" in rig.out.sent[0][2]


def test_silent_sensor_alarms_and_recovers(rig):
    rig.run(5)
    assert rig.run(13, air=None) == set()
    assert rig.run(5) == {"garage_air_lost"}
    assert "16,0" in rig.out.sent[0][2]
    assert rig.garage.current("garage_air") is None  # gamla värden visas inte som aktuella
    assert rig.run(1, air=16.0) == set()


def test_sensor_that_never_answers_alarms(rig):
    assert rig.run(20, floor=(None,)) == {"garage_floor_lost"}


def test_sensors_can_be_swapped(monkeypatch):
    rig = Rig(monkeypatch, garage_supply_id=101, garage_return_id=100)
    rig.run(1, floor=(23.0, 28.0))
    assert rig.garage.current("garage_supply") == 28.0


def test_broken_readings_are_ignored():
    status = {
        "sys": {}, "temperature:101": {"tC": 85.0}, "temperature:100": {"tC": None, "errors": ["read"]},
        "temperature:102": {"tC": -3.2},
    }
    assert parse_temperatures(status) == {100: None, 101: None, 102: -3.2}
