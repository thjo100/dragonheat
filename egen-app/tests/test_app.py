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
    assert httpx.get(app.url).status_code == 200


def test_blown_fuse_on_l2_raises_alert(start):
    app = start(fault="phase")
    s = wait_status(app, lambda s: "phase_loss" in codes(s))
    alert = next(a for a in s["alerts"] if a["code"] == "phase_loss")
    assert alert["level"] == "critical"
    assert "L2" in alert["title"]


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
    url = f"{app.url}/api/registers/40027"
    assert httpx.post(url, json={"value": 8, "password": "fel"}).status_code == 401
    assert httpx.post(url, json={"value": 99, "password": PASSWORD}).status_code == 400
    assert httpx.get(url).json()["value"] == 7
    assert httpx.post(url, json={"value": 8, "password": PASSWORD}).json()["value"] == 8
    assert httpx.get(url).json()["value"] == 8


def test_write_disabled_without_password(start):
    app = start(password="")
    r = httpx.post(f"{app.url}/api/registers/40027", json={"value": 8, "password": ""})
    assert r.status_code == 403
