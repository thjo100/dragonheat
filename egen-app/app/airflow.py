"""Påminnelse om filterbyte.

Pumpen har ingen egen signal för ett smutsigt filter, bara en kalender. Appen jämför i stället hur mycket
luft fläkten får fram per procent fart, dygn för dygn. Blir det klart mindre än det bästa dygnet är
något i vägen, oftast filtret.
"""
from __future__ import annotations

import sqlite3

DAY = 86400
RECENT_DAYS = 3     # snittet av de här dygnen jämförs, så att enstaka dygn inte larmar
MIN_SAMPLES = 100   # färre avläsningar än så räknas inte som ett dygn
BASE_DAYS = 200


def daily_ratio(db: sqlite3.Connection, now: float) -> list[float]:
    """Luftflöde per procent fläktfart för varje helt dygn, äldst först. Avfrostning räknas inte."""
    end = int(now // DAY) * DAY
    cur = db.execute(
        """SELECT AVG(a.value / f.value) FROM samples a
           JOIN samples f ON f.key = 'exhaust_fan' AND f.ts = a.ts AND f.value > 0
           LEFT JOIN samples d ON d.key = 'defrosting' AND d.ts = a.ts
           WHERE a.key = 'airflow' AND a.value > 0 AND a.ts >= ? AND a.ts < ? AND COALESCE(d.value, 0) = 0
           GROUP BY a.ts / ? HAVING COUNT(*) >= ? ORDER BY a.ts / ?""",
        (end - BASE_DAYS * DAY, end, DAY, MIN_SAMPLES, DAY))
    return [r[0] for r in cur.fetchall()]


def drop_percent(ratios: list[float]) -> int | None:
    """Hur mycket sämre luften går nu än det bästa dygnet. None = för lite historik."""
    if len(ratios) <= RECENT_DAYS:
        return None
    recent = sum(ratios[-RECENT_DAYS:]) / RECENT_DAYS
    return max(0, round((1 - recent / max(ratios)) * 100))
