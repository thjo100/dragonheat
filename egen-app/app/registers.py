"""Registerlistan för Nibe S735.

Listan kommer från Python-paketet `nibe` (används även av Home Assistant).
Adresserna är i Nibes format: 3xxxx = input register (endast läsning),
4xxxx = holding register (läs/skriv). Modbus-adressen = (nummer % 10000) - 1.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import nibe

SIZES = {"u8": 1, "s8": 1, "u16": 1, "s16": 1, "u32": 2, "s32": 2}


@dataclass
class Register:
    number: int
    title: str
    size: str
    factor: int = 1
    unit: str = ""
    writable: bool = False
    min: float | None = None  # rått värde, alltså före division med factor
    max: float | None = None
    mappings: dict[str, str] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return "holding" if self.number // 10000 == 4 else "input"

    @property
    def address(self) -> int:
        return (self.number % 10000) - 1

    @property
    def count(self) -> int:
        return SIZES.get(self.size, 1)

    @property
    def signed(self) -> bool:
        return self.size.startswith("s")

    def to_dict(self) -> dict:
        return {
            "number": self.number,
            "title": self.title,
            "unit": self.unit,
            "size": self.size,
            "factor": self.factor,
            "writable": self.writable,
            "min": None if self.min is None else self.min / self.factor,
            "max": None if self.max is None else self.max / self.factor,
            "mappings": self.mappings,
        }


# Snävare gränser än i registerlistan, som gäller hela S-serien. Råa värden.
LIMITS = {40103: (0, 900)}  # eltillsats: S735-7 har en elpatron på 9 kW (installatörshandboken, meny 7.1.5.1)


def load_registers(model_file: str = "s735.json") -> dict[int, Register]:
    path = os.path.join(os.path.dirname(nibe.__file__), "data", model_file)
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    regs: dict[int, Register] = {}
    for key, v in raw.items():
        try:
            num = int(key)
        except ValueError:
            continue
        if v.get("size") not in SIZES:
            continue
        low, high = LIMITS.get(num, (v.get("min"), v.get("max")))
        regs[num] = Register(
            number=num,
            title=v.get("title", key),
            size=v["size"],
            factor=int(v.get("factor", 1) or 1),
            unit=v.get("unit", "") or "",
            writable=bool(v.get("write", False)),
            min=low,
            max=high,
            mappings={str(k): str(m) for k, m in (v.get("mappings") or {}).items()},
        )
    return regs


# Register som läses vid varje avläsning. Nyckel = kort namn som appen använder.
DASHBOARD: dict[str, int] = {
    # Temperaturer
    "outdoor": 30002,            # BT1 utetemperatur
    "supply": 30006,             # BT2 framledning
    "return": 30008,             # BT3 returledning
    "calc_supply": 31018,        # beräknad framledning klimatsystem 1
    "hw_top": 30009,             # BT7 varmvatten topp
    "hw_charge": 30010,          # BT6 varmvatten laddning
    "exhaust_air": 30020,        # BT20 frånluft (från rummen)
    "extract_air": 30021,        # BT21 avluft (ut ur huset)
    "room": 30027,               # rumsgivare (om installerad)
    "supply_sys2": 30005,        # EP21-BT2 framledning klimatsystem 2 (om tillbehör finns)
    "return_sys2": 30078,        # EP21-BT3
    "discharge": 30014,          # BT14 hetgas
    "suction": 30017,            # BT17 suggas
    "liquid": 30015,             # BT15 vätskeledning
    "condenser": 30013,          # BT12 kondensor fram
    # Drift
    "degree_minutes": 40012,
    "priority": 31029,
    "compressor_status": 31101,
    "compressor_freq": 31047,
    "compressor_requested": 30141,
    "compressor_power": 31049,
    "compressor_accessible": 30594,
    "blocked": 31133,
    "add_heat_power": 31028,
    "add_heat_mode": 31030,
    "gp1_speed": 31103,
    "charge_pump_speed": 31065,
    "exhaust_fan": 32134,        # frånluftsfläkten i procent (31975 är 0 på en riktig S735)
    "compressor_max": 31043,     # högsta frekvens pumpen tillåter just nu
    "frost_protection": 31019,
    "more_hot_water_status": 31079,
    "defrosting": 31820,         # avfrostning (EB100-EP14)
    "time_to_start": 31531,      # minuter kvar till kompressorn får starta igen
    "prot_status": 31819,        # skyddsstatus kompressormodul
    "flow": 30041,               # BF1 flöde i värmesystemet
    "airflow": 30426,            # BP16 luftflöde
    "evaporator": 31973,         # BT16 förångare
    "low_press_dew": 32128,      # BP8 omräknat till temperatur
    "high_press_dew": 32127,     # BP9 omräknat till temperatur
    "inverter_temp": 31048,
    "outdoor_avg": 30038,
    # Larm
    "alarm_number": 31976,
    "alarm_number_other": 31977,
    "class1_alarm": 32196,
    "inverter_alarm": 30143,
    "inverter_fault": 30144,
    # Energi och räknare
    "power_now": 32306,
    "log_heat_out": 32284,       # energiloggen, senaste timmen: avgiven värme
    "log_hw_out": 32286,
    "log_heat_in": 32292,        # förbrukad el
    "log_hw_in": 32294,
    "log_heat_add": 32300,       # el till eltillsatsen
    "log_hw_add": 32302,
    "heat_total_comp": 31586,    # värmemätare sedan start, bara kompressorn
    "hw_total_comp": 31584,
    "heat_total_all": 31578,     # samma, inklusive eltillsats
    "hw_total_all": 31576,
    "produced_total": 33822,     # pumpens egna totaler sedan start, elpatronen inräknad
    "consumed_total": 33824,
    "runtime_compressor": 31088,
    "runtime_compressor_hw": 31092,
    "runtime_add_heat": 31026,
    "compressor_starts": 31535,
    # Inställningar som visas på startsidan
    "heat_curve": 40027,
    "heat_offset": 40031,
    "min_supply": 40035,
    "max_supply": 40039,
    "hw_mode": 40057,
    "ventilation_mode": 40105,
    "fan_normal": 40110,
    "oper_mode": 40238,
    "max_add_heat": 40103,
    "hw_boost": 40698,
    "periodic_hw": 40066,
    "periodic_hw_days": 40067,
    "spa_active": 40844,
    "start_add_dm": 40704,
    "filter_months": 40120,
}

# Inställningar som får ett eget reglage i appen. Allt annat skrivbart finns under "Alla register".
# `warn` visas innan man sparar: `below` och `above` jämförs med det nya värdet, `is` med valt alternativ och
# `jump` med hur stor ändringen är.
ONE_STEP = {"jump": 1, "text": "Ändra helst ett steg i taget och vänta minst ett dygn, så att du ser vad det gjorde."}
SETTINGS: list[dict] = [
    {"key": "heat_curve", "group": "Värme", "label": "Värmekurva", "step": 1, "warn": [ONE_STEP]},
    {"key": "heat_offset", "group": "Värme", "label": "Förskjutning värmekurva", "step": 1, "warn": [ONE_STEP]},
    {"key": "min_supply", "group": "Värme", "label": "Min framledning", "step": 1, "below_key": "max_supply",
     "warn": [{"above": 35, "text": "Vattnet blir minst så här varmt även i milt väder. Det kan bli för varmt inne och sänker COP."}]},
    {"key": "max_supply", "group": "Värme", "label": "Max framledning", "step": 1, "above_key": "min_supply",
     "warn": [{"below": 45, "text": "Det kan bli för kallt inne när det är som kallast ute."},
              {"above": 60, "text": "Högre än vad som är vanligt med element. Kontrollera att garagets shunt klarar det."}]},
    {"key": "hw_mode", "group": "Varmvatten", "label": "Varmvattenbehov",
     "options": {"0": "Litet", "1": "Medel", "2": "Stort", "4": "Smart control"}},
    {"key": "periodic_hw", "group": "Varmvatten", "label": "Periodisk varmvattenhöjning", "options": {"0": "Av", "1": "På"},
     "warn": [{"is": 0, "text": "Höjningen skyddar mot legionella. Låt den helst vara på."}]},
    {"key": "periodic_hw_days", "group": "Varmvatten", "label": "Dagar mellan höjningarna", "step": 1,
     "warn": [{"above": 14, "text": "Längre mellanrum ger sämre skydd mot legionella."}]},
    {"key": "ventilation_mode", "group": "Ventilation", "label": "Ventilation",
     "options": {"0": "Normal", "1": "Hastighet 1", "2": "Hastighet 2", "3": "Hastighet 3", "4": "Hastighet 4"}},
    {"key": "fan_normal", "group": "Ventilation", "label": "Fläkt normal", "step": 1,
     "warn": [{"jump": 5, "text": "Ändra i små steg och se att luftflödet håller sig över 150 m³/h."}]},
    {"key": "oper_mode", "group": "Drift och el", "label": "Driftläge",
     "options": {"0": "Auto", "1": "Manuellt", "2": "Endast tillsats"},
     "warn": [{"is": 2, "text": "Då värmer bara elpatronen. Det blir dyrt."}]},
    {"key": "max_add_heat", "group": "Drift och el", "label": "Max eltillsats", "step": 0.5,
     "warn": [{"below": 0.5, "text": "Utan elpatron kan huset och garaget bli för kalla när det är riktigt kallt ute."},
              {"above": 5, "text": "Kontrollera att husets säkring klarar det."}]},
    {"key": "spa_active", "group": "Drift och el", "label": "Smart prisanpassning", "options": {"0": "Av", "1": "På"}},
]

PRIORITY_SV = {"10": "Av", "20": "Varmvatten", "30": "Värme", "40": "Pool", "60": "Kyla"}
