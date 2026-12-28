from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass


@dataclass
class Config:
    host: str
    port: int = 502
    unit_id: int = 1
    word_order: str = "auto"
    poll_seconds: int = 30
    web_port: int = 8080
    write_password: str = ""
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str = ""
    heartbeat_url: str = ""
    comm_fail_count: int = 3
    dm_should_run: float = -400
    compressor_idle_minutes: int = 30
    start_fail_minutes: int = 20
    supply_min_c: float = 18.0
    return_min_c: float = 15.0
    hot_water_min_c: float = 35.0
    notify_add_heat: bool = False
    dm_deep: float = -1000
    dm_deep_hours: float = 3
    airflow_min: float = 90
    exhaust_min_c: float = 15.0
    add_mild_kwh: float = 5
    starts_per_day: int = 30
    defrosts_per_day: int = 30
    repeat_minutes: int = 120
    filter_drop_percent: float = 15
    price_per_kwh: float = 0.0
    garage_air_host: str = ""
    garage_floor_host: str = ""
    garage_air_id: int = 0
    garage_supply_id: int = 0
    garage_return_id: int = 0
    garage_password: str = ""
    garage_warn_c: float = 10.0
    garage_critical_c: float = 5.0
    garage_delay_minutes: float = 30
    garage_lost_minutes: float = 15
    garage_repeat_minutes: float = 120
    db_path: str = "data/nibe.db"


def load_config(path: str | None = None) -> Config:
    path = path or os.environ.get("NIBE_CONFIG", "config.toml")
    with open(path, "rb") as fh:
        c = tomllib.load(fh)
    p, w, n, a = c.get("pump", {}), c.get("web", {}), c.get("notify", {}), c.get("alerts", {})
    # Garaget påminner lika ofta som övriga larm om inget annat är valt
    g = {"repeat_minutes": a.get("repeat_minutes", 120), **c.get("garage", {})}
    return Config(
        host=p["host"],
        port=int(p.get("port", 502)),
        unit_id=int(p.get("unit_id", 1)),
        word_order=p.get("word_order", "auto"),
        poll_seconds=int(p.get("poll_seconds", 30)),
        web_port=int(w.get("port", 8080)),
        write_password=w.get("write_password", ""),
        ntfy_server=n.get("ntfy_server", "https://ntfy.sh").rstrip("/"),
        ntfy_topic=n.get("ntfy_topic", ""),
        heartbeat_url=n.get("heartbeat_url", ""),
        price_per_kwh=float(c.get("energy", {}).get("price_per_kwh", 0)),
        db_path=os.environ.get("NIBE_DB", c.get("db_path", "data/nibe.db")),
        **{f"garage_{k}": v for k, v in g.items() if f"garage_{k}" in Config.__dataclass_fields__},
        **{k: a[k] for k in a if k in Config.__dataclass_fields__},
    )
