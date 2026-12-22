"""El per dygn och COP, räknat på en påhittad pump med känd förbrukning."""
import sqlite3
from datetime import date, datetime

import pytest

from app.energy import LOG_KEYS, EnergyMeter

DAY = date(2026, 1, 15)
START = datetime(2026, 1, 15).timestamp()
LOG = {"log_heat_out": 3.0, "log_hw_out": 0.6, "log_heat_in": 1.0, "log_hw_in": 0.2, "log_heat_add": 0.5, "log_hw_add": 0.1}


@pytest.fixture
def meter():
    return EnergyMeter(sqlite3.connect(":memory:"), price_per_kwh=2.0)


def run(meter, start_h, end_h, log=LOG, power=1.8, add=0.6, step=30):
    ts = START + start_h * 3600
    while ts < START + end_h * 3600:
        values = {**(log or dict.fromkeys(LOG_KEYS)), "power_now": power, "add_heat_power": add, "outdoor": -10.0}
        meter.update({k: {"value": v} for k, v in values.items()}, True, now=ts)
        ts += step


def test_full_day_with_log(meter):
    run(meter, 0, 24.5)
    d = meter.day(DAY)
    assert d["logged_hours"] == 24
    assert d["total"] == pytest.approx(24 * 1.8, abs=0.05)
    assert d["add"] == pytest.approx(24 * 0.6, abs=0.05)
    # Elpatronens 0,5 och 0,1 kWh ingår i pumpens producerade värme och ska inte ge kompressorn beröm
    assert d["cop"] == 2.5 and d["cop_heat"] == 2.5 and d["cop_hw"] == 2.5
    assert d["cop_system"] == 2.0  # 3,6 / (1,2 + 0,6)
    assert d["cost"] == pytest.approx(86.4, abs=0.1)
    assert d["check"] == pytest.approx(1.0, abs=0.02)
    assert d["outdoor"] == -10.0


def test_log_is_booked_once_per_hour_on_the_hour_before(meter):
    run(meter, 5, 6.99)
    hours = {round((h["hour"] - START) / 3600): h for h in meter.day(DAY)["hours"]}
    assert hours[4]["heat_in"] == 1.0
    assert hours[5]["heat_in"] == 1.0
    assert hours[6]["logged_hours"] == 0
    assert hours[6]["unsplit"] == pytest.approx(1.8, abs=0.05)  # pågående timme räknas ur effekten


def test_without_log_only_power_is_known(meter):
    run(meter, 0, 2, log=None)
    d = meter.day(DAY)
    assert d["cop"] is None and d["logged_hours"] == 0
    assert d["total"] == pytest.approx(3.6, abs=0.05)


def test_downtime_is_not_guessed(meter):
    run(meter, 0, 1, log=None)
    run(meter, 5, 6, log=None)
    assert meter.day(DAY)["total"] == pytest.approx(3.6, abs=0.05)


def test_starts_and_defrosts_are_counted(meter):
    for i, (on, defrost) in enumerate([(True, 0), (False, 1), (False, 1), (True, 0), (False, 0), (True, 0)]):
        meter.update({"defrosting": {"value": defrost}}, on, now=START + i * 60)
    d = meter.day(DAY)
    assert (d["starts"], d["defrosts"], d["defrost_min"]) == (2, 1, 2)


def test_days_list_has_no_leading_empty_days(meter):
    run(meter, 1, 2.5)
    result = meter.days(30, today=DAY)
    assert [d["date"] for d in result["days"]] == ["2026-01-15"]
    assert result["period"]["cop"] == 2.5


def test_real_hour_with_immersion_heater(meter):
    """Riktig S735-7, 2026-12-22 kl. 21-22, med elpatron och avfrostning."""
    log = {"log_heat_out": 5.59, "log_hw_out": 0, "log_heat_in": 1.76, "log_hw_in": 0, "log_heat_add": 1.46, "log_hw_add": 0}
    run(meter, 0, 0.5, log=log)
    d = meter.summarize(meter._rows(START - 3600, START))
    assert (d["cop"], d["cop_system"], d["heat_out"]) == (2.35, 1.74, 4.13)
