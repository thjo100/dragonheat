import time

import httpx
from conftest import PASSWORD, stop


def wait_status(app, check, timeout=30):
    """Väntar tills /api/status uppfyller villkoret och returnerar svaret."""
    end = time.time() + timeout
    status = None
    while time.time() < end:
        status = httpx.get(f"{app.url}/api/status").json()
        if check(status):
            return status
        time.sleep(0.3)
    raise AssertionError(f"Villkoret uppfylldes aldrig. Senaste status: {status}")


def codes(status):
    return {a["code"] for a in status["alerts"]}


def test_normal_operation(start):
    app = start()
    s = wait_status(app, lambda s: s["online"])
    assert s["word_order"] == "low_first"
    assert s["reason"] == "Går"
    assert s["values"]["heat_curve"]["value"] == 7
    assert s["values"]["runtime_compressor"]["value"] == 92
    assert -14 < s["values"]["outdoor"]["value"] < -10
    assert codes(s) <= {"add_heat"}
    page = httpx.get(app.url)
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-cache"


def test_energy_is_summed_and_exported(start):
    app = start()
    s = wait_status(app, lambda s: s["online"] and s["live"])
    assert 2 < s["live"]["cop"] < 7
    end = time.time() + 20
    while time.time() < end:
        days = httpx.get(f"{app.url}/api/energy").json()["days"]
        if days and days[-1]["comp_h"] is not None and days[-1]["outdoor"] is not None:
            break
        time.sleep(0.5)
    day = httpx.get(f"{app.url}/api/energy/{days[-1]['date']}").json()
    assert day["hours"]
    csv = httpx.get(f"{app.url}/api/energy.csv").text
    assert csv.lstrip("\ufeff").startswith("date;total;")


def test_read_only_pump_gives_a_helpful_message(start):
    app = start(fault="readonly")
    r = httpx.post(f"{app.url}/api/registers/40027", json={"value": 8, "password": PASSWORD})
    assert r.status_code == 400
    assert "7.5.9" in r.json()["detail"]


def test_pump_alarm_is_reported(start):
    app = start(fault="alarm")
    s = wait_status(app, lambda s: "pump_alarm" in codes(s))
    assert "162" in next(a for a in s["alerts"] if a["code"] == "pump_alarm")["message"]


def test_dead_pump_raises_alert(start):
    app = start()
    wait_status(app, lambda s: s["online"])
    stop(app.pump)
    s = wait_status(app, lambda s: "comm_lost" in codes(s), timeout=60)
    assert s["online"] is False


def test_write_setting(start):
    app = start()
    wait_status(app, lambda s: s["online"])
    url = f"{app.url}/api/registers/40027"
    assert httpx.post(url, json={"value": 8, "password": "fel"}).status_code == 401
    assert httpx.post(url, json={"value": 99, "password": PASSWORD}).status_code == 400
    assert httpx.get(url).json()["value"] == 7
    assert httpx.post(url, json={"value": 8, "password": PASSWORD}).json()["value"] == 8
    assert httpx.get(url).json()["value"] == 8
    assert httpx.get(f"{app.url}/api/status").json()["values"]["heat_curve"]["value"] == 8


def test_electric_heater_cannot_be_raised_above_the_limit(start):
    app = start()
    url = f"{app.url}/api/registers/40103"
    assert httpx.post(url, json={"value": 5.5, "password": PASSWORD}).status_code == 400
    assert httpx.get(url).json()["value"] == 5
    assert httpx.post(url, json={"value": 4.5, "password": PASSWORD}).json()["value"] == 4.5


def test_write_disabled_without_password(start):
    app = start(password="")
    r = httpx.post(f"{app.url}/api/registers/40027", json={"value": 8, "password": ""})
    assert r.status_code == 403


def test_garage_temperatures_are_shown_and_stored(start):
    app = start(garage=16)
    s = wait_status(app, lambda s: s["garage"] and s["garage"]["sensors"]["garage_return"]["value"])
    sensors = {k: v["value"] for k, v in s["garage"]["sensors"].items()}
    assert sensors["garage_supply"] > sensors["garage_return"] > sensors["garage_air"] > 15
    assert s["garage"]["heat_reaches_floor"] is True
    assert httpx.get(f"{app.url}/api/history?keys=garage_air").json()["garage_air"]


def test_frost_alarm_works_when_the_pump_is_dead(start):
    app = start(garage=3, garage_config="delay_minutes = 0.05\nlost_minutes = 0.1\n")
    s = wait_status(app, lambda s: "garage_freeze" in codes(s))
    assert "garage_cold" not in codes(s)  # ett larm räcker
    stop(app.pump)  # stänger både pumpen och modulerna
    s = wait_status(app, lambda s: {"comm_lost", "garage_air_lost", "garage_floor_lost"} <= codes(s), timeout=60)
    assert "garage_freeze" in codes(s)  # larmet släpper inte bara för att givaren tystnar


def test_garage_is_hidden_until_configured(start):
    s = wait_status(start(), lambda s: s["online"])
    assert s["garage"] is None


def test_garage_limits_are_changed_in_the_app(start):
    app = start(garage=9)
    s = wait_status(app, lambda s: s["garage"] and s["garage"]["sensors"]["garage_air"]["value"])
    assert [x["now"] for x in s["garage"]["settings"]] == [10, 5, 30, 120, 15]
    url = f"{app.url}/api/garage/garage_warn_c"
    assert httpx.post(url, json={"value": 8, "password": "fel"}).status_code == 401
    assert "6 till 25" in httpx.post(url, json={"value": 3, "password": PASSWORD}).json()["detail"]
    assert httpx.post(f"{app.url}/api/garage/db_path", json={"value": 3, "password": PASSWORD}).status_code == 404
    assert httpx.post(url, json={"value": 8, "password": PASSWORD}).json()["value"] == 8
    s = httpx.get(f"{app.url}/api/status").json()
    assert s["garage"]["warn_c"] == 8
    assert s["health"]["garage_air"]["state"] == "ok"
    assert "Under 8 °C" in httpx.get(f"{app.url}/api/guide").text
    assert "10 -> 8 °C" in httpx.get(f"{app.url}/api/events").text
