"""Garagets larmgränser, som går att ändra i appen utan omstart.

config.toml ger startvärdena. Det som ändras i appen sparas i databasen och gäller tills raden i config.toml
ändras, så den senaste ändringen vinner oavsett var den gjordes.
"""
from __future__ import annotations

import json
import logging

from .config import Config
from .store import Store

log = logging.getLogger(__name__)

GROUP = "Garagets larm"
GAP = 1  # så många grader måste varningen ligga över frysrisken


def describe(cfg: Config) -> list[dict]:
    """Gränserna i samma form som pumpens inställningar, med dagens värde i `now`."""
    warn, critical = cfg.garage_warn_c, cfg.garage_critical_c
    return [
        {"key": "garage_warn_c", "group": GROUP, "label": "Varning under", "unit": "°C", "step": 1, "now": warn,
         "min": critical + GAP, "max": 25,
         "what": "Du får en notis när luften vid porten har varit kallare än så här en stund. 10 °C från början."},
        {"key": "garage_critical_c", "group": GROUP, "label": "Frysrisk under", "unit": "°C", "step": 1, "now": critical,
         "min": 1, "max": min(15, warn - GAP),
         "what": "Det kritiska larmet, som hörs även på natten. 5 °C från början.",
         "warn": [{"below": 3, "text": "Det kan vara kallare vid golvet och i rören än vid givaren. "
                                       "Med så låg gräns hinner du kanske inte göra något innan det fryser."}]},
        {"key": "garage_delay_minutes", "group": GROUP, "label": "Larma efter", "unit": "minuter", "step": 5,
         "now": cfg.garage_delay_minutes, "min": 1, "max": 240,
         "what": "Så länge ska det ha varit för kallt innan du får en notis. Gäller både varningen och frysrisken. "
                 "30 minuter från början.",
         "warn": [{"above": 60, "text": "Även larmet om frysrisk kommer så här sent."},
                  {"below": 15, "text": "En öppen port kan räcka för att det ska larma."}]},
        {"key": "garage_repeat_minutes", "group": GROUP, "label": "Påminn igen efter", "unit": "minuter", "step": 15,
         "now": cfg.garage_repeat_minutes, "min": 5, "max": 720,
         "what": "Så ofta kommer en ny notis medan ett larm om garaget pågår. Pumpens larm påverkas inte. "
                 "120 minuter från början.",
         "warn": [{"above": 240, "text": "Missar du den första notisen om frysrisk dröjer det så här länge till nästa."}]},
        {"key": "garage_lost_minutes", "group": GROUP, "label": "Tyst givare larmar efter", "unit": "minuter", "step": 5,
         "now": cfg.garage_lost_minutes, "min": 5, "max": 240,
         "what": "Så länge får en givare vara tyst innan du får en notis, till exempel vid strömavbrott i garaget. "
                 "15 minuter från början.",
         "warn": [{"above": 60, "text": "Fryslarmet kan vara ur funktion så här länge utan att du vet om det."}]},
    ]


KEYS = [s["key"] for s in describe(Config(host=""))]


class GarageLimits:
    def __init__(self, cfg: Config, store: Store):
        self.cfg, self.store = cfg, store
        self.from_config = {k: getattr(cfg, k) for k in KEYS}
        for key in KEYS:
            saved = json.loads(store.get_meta(key) or "null")
            if saved and saved["config"] == self.from_config[key]:
                setattr(cfg, key, saved["value"])
            elif saved:
                log.info("%s är ändrad i config.toml och gäller före värdet från appen", key)
        if cfg.garage_warn_c <= cfg.garage_critical_c:  # en ändrad och en sparad gräns som inte går ihop
            for key in KEYS:
                setattr(cfg, key, self.from_config[key])

    def set(self, key: str, value: float) -> tuple[dict, float]:
        """Sparar en gräns och returnerar inställningen som den såg ut innan, och det nya värdet."""
        setting = next(s for s in describe(self.cfg) if s["key"] == key)
        if not setting["min"] <= value <= setting["max"]:
            low, high = (f"{setting[k]:g}".replace(".", ",") for k in ("min", "max"))
            raise ValueError(f"Välj ett värde från {low} till {high}.")
        value = round(value, 1)
        self.store.set_meta(key, json.dumps({"value": value, "config": self.from_config[key]}))
        setattr(self.cfg, key, value)
        return setting, value
