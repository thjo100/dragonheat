"""Fångar om en ny version av nibe-biblioteket byter namn på eller tar bort register som används."""
import asyncio
import re

from conftest import ROOT
from nibe.heatpump import HeatPump, Model

from app.registers import DASHBOARD, SETTINGS, load_registers

REGS = load_registers()
HA = ROOT.parent / "homeassistant"


def test_dashboard_registers_exist():
    assert {k: n for k, n in DASHBOARD.items() if n not in REGS} == {}


def test_settings_are_writable():
    assert [s["key"] for s in SETTINGS if not REGS[DASHBOARD[s["key"]]].writable] == []


def entity_ids(coil) -> set[str]:
    """De entiteter som Home Assistants integration nibe_heatpump skapar för ett register."""
    if coil.is_boolean:
        domains = ["switch" if coil.is_writable else "binary_sensor"]
    elif coil.is_writable:
        domains = ["select" if coil.mappings else "number"]
    else:
        domains = ["sensor"]
    return {f"{d}.{coil.name.replace('-', '_')}" for d in domains}


def test_home_assistant_entities_exist():
    async def coils():
        pump = HeatPump(Model.S735)
        await pump.initialize()
        return pump.get_coils()

    known = set().union(*(entity_ids(c) for c in asyncio.run(coils())))
    text = "".join(p.read_text(encoding="utf-8") for p in HA.rglob("*.yaml"))
    # Mallarna skriver ibland states.binary_sensor.x, därför räcker det att domänen står direkt före
    used = set(re.findall(r"\b(?:sensor|binary_sensor|number|select|switch)\.\w+_\d{5}\b", text))
    assert len(used) > 20
    assert used - known == set()


def test_electric_heater_is_limited_to_what_the_owner_chose():
    assert REGS[DASHBOARD["max_add_heat"]].to_dict()["max"] == 5


def test_settings_have_a_group_and_possible_warnings():
    for s in SETTINGS:
        assert s["group"]
        for w in s.get("warn", []):
            assert w["text"] and set(w) & {"is", "above", "below", "jump"}, s["key"]
