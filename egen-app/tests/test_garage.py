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


# Från två riktiga Shelly Pill med givarna inkopplade, 2026-12-28 (förkortat). GetStatus saknar givarna,
# GetComponents har dem bland de andra delarna.
PILL_STATUS = {"ble": {}, "bthome": {}, "cloud": {"connected": True}, "pill": {}, "sys": {"uptime": 1851},
               "wifi": {"status": "got ip"}, "ws": {"connected": False}}


class Rig:
    old_module = False
    page_size = 100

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
        if temps and temps[0] is None:
            raise httpx.ConnectError("borta")
        status = {f"temperature:{200 + i}": {"id": 200 + i, "tC": t} for i, t in enumerate(temps)}
        if self.old_module:
            return httpx.Response(200, json=status) if request.url.path.endswith("GetStatus") else httpx.Response(404)
        if request.url.path.endswith("GetStatus"):
            return httpx.Response(200, json=PILL_STATUS)
        assert request.url.params["include"] == '["status"]'
        offset = int(request.url.params["offset"])
        parts = [{"key": k, "status": v} for k, v in sorted((PILL_STATUS | status).items())]
        page = parts[offset:offset + self.page_size]
        return httpx.Response(200, json={"components": page, "cfg_rev": 17, "offset": offset, "total": len(parts)})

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
    rig = Rig(monkeypatch, garage_supply_id=201, garage_return_id=200)
    rig.run(1, floor=(23.0, 28.0))
    assert rig.garage.current("garage_supply") == 28.0


@pytest.mark.parametrize("page_size", [100, 4, 1])
def test_sensors_are_found_on_a_real_pill(rig, page_size):
    rig.run(1, page_size=page_size)
    assert rig.garage.found == {"port": {200: 16.0}, "shunt": {200: 28.0, 201: 23.0}}


def test_sensors_in_get_status_still_work(rig):
    rig.run(1, old_module=True)
    assert rig.garage.found == {"port": {200: 16.0}, "shunt": {200: 28.0, 201: 23.0}}


def test_module_without_sensors_alarms(rig):
    assert rig.run(20, floor=()) == {"garage_floor_lost"}


def test_broken_readings_are_ignored():
    status = {
        "sys": {}, "temperature:101": {"tC": 85.0}, "temperature:100": {"tC": None, "errors": ["read"]},
        "temperature:102": {"tC": -3.2},
    }
    assert parse_temperatures(status) == {100: None, 101: None, 102: -3.2}
