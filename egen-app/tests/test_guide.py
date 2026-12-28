"""Förklaringarna ska täcka allt som appen visar och larmar om, och bedömningen ska stämma med gränserna."""
import asyncio
import re

import httpx
import pytest
from conftest import ROOT
from test_alerts import clock, engine, evaluate  # noqa: F401
from test_app import wait_status

from app import guide
from app.config import Config
from app.registers import SETTINGS

CFG = Config(host="x")
KEYS = {e["key"] for e in guide.ENTRIES}
NORMAL = {"outdoor": -8, "compressor_status": 1, "priority": 30, "degree_minutes": -200, "supply": 38, "calc_supply": 39,
          "return": 32, "flow": 14, "hw_top": 48, "add_heat_power": 0, "airflow": 180, "exhaust_air": 21, "start_add_dm": 400}


def judge(day=None, garage=None, **change):
    return guide.health(CFG, {k: {"value": v} for k, v in {**NORMAL, **change}.items()}, day, garage)


def test_every_notice_the_app_can_send_is_explained():
    code = "".join((ROOT / f"app/{f}.py").read_text() for f in ("alerts", "garage", "add_rule"))
    sent = set(re.findall(r'\.set\(\s*"(\w+)"', code))
    assert len(sent) > 15
    assert sent == {n["code"] for n in guide.notices(CFG)}
    assert all(n["do"] for n in guide.notices(CFG))


def test_every_setting_and_clickable_value_has_a_text():
    page = (ROOT / "app/static/index.html").read_text()
    used = set(re.findall(r", '(\w+)'\]", page)) & KEYS
    assert {"degree_minutes", "airflow", "hw_top", "add_heat_power", "starts"} <= used
    assert {s["key"] for s in SETTINGS} <= KEYS
    assert {e["setting"] for e in guide.ENTRIES if e["setting"]} <= {s["key"] for s in SETTINGS}


def test_normal_winter_day_is_all_ok():
    day = {"cop": 3.0, "starts": 8, "defrosts": 10}
    assert {h["state"] for h in judge(day, 16).values()} == {"ok"}


@pytest.mark.parametrize("change, key, state", [
    ({"degree_minutes": -500}, "degree_minutes", "watch"), ({"degree_minutes": -1200}, "degree_minutes", "bad"),
    ({"degree_minutes": -500, "start_add_dm": 700}, "degree_minutes", "ok"),
    ({"airflow": 120}, "airflow", "watch"), ({"airflow": 80}, "airflow", "bad"),
    ({"exhaust_air": 12}, "exhaust_air", "bad"), ({"hw_top": 37}, "hw_top", "watch"), ({"hw_top": 30}, "hw_top", "bad"),
    ({"add_heat_power": 2}, "add_heat_power", "ok"), ({"add_heat_power": 2, "outdoor": 3}, "add_heat_power", "watch"),
    ({"add_heat_power": 2, "outdoor": 3, "priority": 20}, "add_heat_power", "ok"),
    ({"return": 37}, "return", "watch"), ({"supply": 30}, "supply", "watch"),
    ({"supply": 62, "priority": 20}, "supply", "ok"),
])
def test_judgement(change, key, state):
    assert judge(**change)[key]["state"] == state


def test_missing_values_are_not_judged():
    assert guide.health(CFG, {}) == {}


def test_low_airflow_must_last(engine, clock):  # noqa: F811
    evaluate(engine, airflow=80)
    clock.now += 29 * 60
    evaluate(engine, airflow=80)
    assert "airflow_low" not in engine.active
    evaluate(engine, airflow=170)
    clock.now += 60
    evaluate(engine, airflow=80)
    clock.now += 30 * 60
    evaluate(engine, airflow=80)
    assert "airflow_low" in engine.active


def test_deep_deficit_with_running_compressor(engine, clock):  # noqa: F811
    evaluate(engine, compressor_status=1, degree_minutes=-1100)
    clock.now += 3 * 3600
    evaluate(engine, compressor_status=1, degree_minutes=-1100)
    assert set(engine.active) == {"heat_deficit"}


def test_electric_heater_is_logged_but_not_pushed(engine):  # noqa: F811
    evaluate(engine, add_heat_power=2)
    assert "add_heat" in engine.active and engine.notifier.sent == []


def test_yesterday_gives_one_notice(engine):  # noqa: F811
    day = {"logged_hours": 24, "outdoor": 2.0, "add": 9.0, "cop": 1.8, "starts": 40, "defrosts": 3}
    for _ in range(2):
        asyncio.run(engine.day_result(day))
    assert set(engine.active) == {"add_mild", "cop_low", "many_starts"}
    assert [p for _, p in engine.notifier.sent] == ["default"] * 3
    asyncio.run(engine.day_result({**day, "outdoor": -18.0, "starts": 5}))  # allt väntat vid kyla
    assert engine.active == {}


def test_half_a_day_is_not_judged(engine):  # noqa: F811
    asyncio.run(engine.day_result({"logged_hours": 9, "outdoor": 2.0, "add": 9.0, "cop": 1.0, "starts": 90, "defrosts": 90}))
    assert engine.active == {}


def test_known_alarm_number_is_explained():
    assert guide.alarm_text(163) == "larmnummer 163 (på äldre Nibe: för varmt vatten in till kondensorn)"
    assert guide.alarm_text(999) == "larmnummer 999"


def test_app_serves_guide_and_health(start):
    app = start()
    s = wait_status(app, lambda s: s["health"])
    assert s["health"]["airflow"]["state"] == "ok"
    g = httpx.get(f"{app.url}/api/guide").json()
    assert "{" not in str([e["normal"] for e in g["entries"]])
