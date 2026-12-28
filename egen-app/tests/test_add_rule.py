"""Regeln som stoppar elpatronen, mot en låtsaspump och med en klocka som testet styr."""
import asyncio

import httpx
import pytest
from conftest import PASSWORD, stop
from test_app import wait_status

from app import add_rule, alerts
from app.add_rule import AddRule
from app.config import Config
from app.garage import Garage
from app.modbus_client import PumpError
from app.registers import load_registers
from app.store import Store

REG = load_registers()[add_rule.STOP_REGISTER]
WARM = {"room": 22.2, "outdoor": -8, "outdoor_avg": -7, "oper_mode": 0, "priority": 30, "add_heat_power": 0}


class FakePump:
    def __init__(self):
        self.value, self.broken, self.writes = 10.0, False, []

    async def read(self, reg):
        return {"value": self.value}

    async def write(self, reg, value):
        if self.broken:
            raise PumpError("nej")
        self.value = value
        self.writes.append(value)


class Notes:
    def __init__(self):
        self.sent = []

    async def push(self, title, message, priority="default", tags=""):
        self.sent.append(title)

    async def heartbeat(self, ok):
        pass


class Rig:
    def __init__(self, monkeypatch, path):
        self.now, self.garage_air, self.path = 1_000_000.0, 16.0, path
        for module in (alerts, add_rule):
            monkeypatch.setattr(module, "time", self)
        self.pump = FakePump()
        self.restart()
        self.rule.change("on", 1)

    def restart(self):
        cfg, self.store = Config(host="x", write_password="hemligt"), Store(self.path)
        self.engine = alerts.AlertEngine(cfg, self.store, Notes())
        self.garage = Garage(cfg, self.engine)
        self.rule = AddRule(self.pump, REG, self.store, self.engine, self.garage)

    def time(self):
        return self.now

    def step(self, minutes=1, **change):
        self.now += minutes * 60
        if self.garage_air is not None:
            self.garage.values["garage_air"], self.garage.seen["garage_air"] = self.garage_air, self.now
        asyncio.run(self.rule.step({k: {"value": v} for k, v in {**WARM, **change}.items()}))
        return self.pump.value


@pytest.fixture
def rig(monkeypatch, tmp_path):
    return Rig(monkeypatch, str(tmp_path / "x.db"))


def test_register_is_the_auto_mode_stop():
    assert "Auto mode, additional heat stop" in REG.title and REG.writable
    assert REG.to_dict()["min"] == -25


def test_off_from_the_start_and_never_writes(rig, tmp_path):
    rig.path = str(tmp_path / "ny.db")
    rig.restart()
    assert not rig.rule.on
    rig.step()
    assert rig.pump.writes == []


def test_nothing_is_written_without_a_write_password(rig):
    rig.engine.cfg.write_password = ""
    rig.step()
    assert rig.pump.writes == []


def test_stops_at_20_5_and_allows_below_20(rig):
    assert rig.step(room=20.4) == 10
    assert rig.step(room=20.5) == -15
    assert rig.step(room=20.0) == -15
    assert rig.step(room=19.9) == 10
    assert rig.step(room=20.5) == 10  # inte av och på hela tiden
    assert rig.step(minutes=30, room=20.5) == -15
    assert rig.pump.writes == [-15, 10, -15]


@pytest.mark.parametrize("change", [
    {"room": None}, {"room": 0}, {"room": 85}, {"outdoor": None}, {"outdoor_avg": None}, {"outdoor": -15.1},
    {"outdoor_avg": -16}, {"oper_mode": 1}, {"oper_mode": 2}, {"oper_mode": None},
])
def test_doubt_or_cold_always_allows(rig, change):
    assert rig.step(**change) == 10
    assert rig.step() == -15
    assert rig.step(**change) == 10


def test_cold_or_silent_garage_allows(rig):
    rig.step()
    rig.garage_air = 9.9
    assert rig.step() == 10
    rig.garage_air = 10.2  # måste bli tydligt varmare
    assert rig.step(minutes=60) == 10
    rig.garage_air = 10.6
    assert rig.step() == -15
    rig.garage_air = None
    assert rig.step(minutes=14) == -15
    assert rig.step(minutes=2) == 10


def test_pump_alarm_allows(rig):
    rig.step()
    asyncio.run(rig.engine.set("compressor_idle", True, "critical", "Står still"))
    assert rig.step() == 10


def test_owners_value_is_restored_when_switched_off_or_shut_down(rig):
    rig.pump.value = 3.0
    assert rig.step() == -15
    rig.rule.change("on", 0)
    assert rig.step() == 3
    rig.rule.change("on", 1)
    assert rig.step(minutes=31) == -15
    asyncio.run(rig.rule.shutdown())
    assert rig.pump.value == 3 and rig.rule.held is None


def test_original_survives_a_crash(rig):
    rig.step()
    rig.restart()
    assert rig.rule.held["original"] == 10
    assert rig.step(room=19) == 10


def test_change_by_hand_wins(rig):
    rig.step()
    rig.pump.value = 5.0
    assert rig.step() == 5
    assert not rig.rule.on and rig.rule.held is None and rig.engine.notifier.sent
    assert rig.step(minutes=60) == 5


def test_stricter_own_value_is_left_alone(rig):
    rig.pump.value = -20.0
    assert rig.step() == -20
    assert rig.pump.writes == [] and "redan" in rig.rule.reason


def test_own_lower_value_is_restored_and_the_text_says_that_the_pump_still_stops(rig):
    rig.pump.value = -5.0
    assert rig.step(outdoor_avg=-2) == -15
    assert rig.step(outdoor_avg=-2, room=19) == -5
    assert "−5,0 °C" in rig.rule.reason and "håller den ändå stoppad" in rig.rule.reason
    rig.step(outdoor_avg=-7, room=19)
    assert "ändå" not in rig.rule.reason


def test_new_cold_limit_applies_at_once_and_keeps_the_original(rig):
    rig.step()
    rig.rule.change("cold_c", -10)
    assert rig.step() == -10
    assert rig.rule.held["original"] == 10


def test_failed_write_is_retried_and_failed_release_alarms(rig):
    rig.pump.broken = True
    assert rig.step() == 10
    assert rig.rule.error == "nej" and rig.rule.on
    rig.pump.broken = False
    assert rig.step() == -15
    rig.pump.broken = True
    for _ in range(3):
        rig.step(room=19)
    assert rig.engine.active["add_rule_stuck"].level == "critical"
    rig.pump.broken = False
    assert rig.step(room=19) == 10
    assert "add_rule_stuck" not in rig.engine.active and rig.rule.on


def test_tells_when_the_pump_ignores_the_rule(rig):
    rig.step(add_heat_power=2)
    rig.step(minutes=30, add_heat_power=2, priority=20)  # varmvatten räknas inte
    assert "add_rule_no_effect" not in rig.engine.active
    rig.step(add_heat_power=2)
    rig.step(minutes=30, add_heat_power=2)
    assert "add_rule_no_effect" in rig.engine.active


def test_expected_deficit_gives_no_warning_but_lost_contact_tells_what_to_do(rig):
    rig.step()
    for _ in range(2):
        rig.now += 4 * 3600
        asyncio.run(rig.engine.evaluate({"degree_minutes": {"value": -1500}, "compressor_status": {"value": 1}}))
    assert "heat_deficit" not in rig.engine.active
    for _ in range(3):
        asyncio.run(rig.engine.comm_result(False, "borta"))
    assert "7.1.10.2" in rig.engine.active["comm_lost"].message


def test_limits_cannot_cross(rig):
    for key, value in (("stop_c", 20), ("start_c", 20.5), ("cold_c", -21), ("garage_c", 5), ("on", 2)):
        with pytest.raises(ValueError):
            rig.rule.change(key, value)


def test_the_whole_way_over_modbus(start):
    app = start(garage=16)
    pump = f"{app.url}/api/registers/40186"
    s = wait_status(app, lambda s: s["garage"] and s["garage"]["sensors"]["garage_air"]["value"] and s["online"])
    assert s["add_rule"]["on"] is False and httpx.get(pump).json()["value"] == 10
    url = f"{app.url}/api/add-rule/on"
    assert httpx.post(url, json={"value": 1, "password": "fel"}).status_code == 401
    assert httpx.post(f"{app.url}/api/add-rule/x", json={"value": 1, "password": PASSWORD}).status_code == 404
    assert httpx.post(url, json={"value": 1, "password": PASSWORD}).status_code == 200
    s = wait_status(app, lambda s: s["add_rule"]["stopped"])
    assert httpx.get(pump).json()["value"] == -15
    assert "22," in s["add_rule"]["reason"] or "21," in s["add_rule"]["reason"]
    assert "Av -> På" in httpx.get(f"{app.url}/api/events").text
    assert httpx.post(url, json={"value": 0, "password": PASSWORD}).status_code == 200
    assert httpx.get(pump).json()["value"] == 10


def test_stopping_the_app_releases_the_heater(start):
    from pymodbus.client import ModbusTcpClient
    app = start(garage=16)
    wait_status(app, lambda s: s["online"] and s["garage"]["sensors"]["garage_air"]["value"])
    httpx.post(f"{app.url}/api/add-rule/on", json={"value": 1, "password": PASSWORD})
    wait_status(app, lambda s: s["add_rule"]["stopped"])
    stop(app.web)
    with ModbusTcpClient("127.0.0.1", port=app.pump_port) as pump:
        assert pump.read_holding_registers(REG.address, count=1, device_id=1).registers == [100]
