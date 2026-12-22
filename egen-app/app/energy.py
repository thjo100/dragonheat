"""El per dygn och COP.

Två källor, som kompletterar varandra:

1. Pumpens egen energilogg (register 32284-32302): producerad och förbrukad energi
   "senaste timmen", uppdelat på värme och varmvatten. Värdet läses EN gång i timmen, från
   LOG_MINUTE minuter över, och bokförs på timmen före. Med ett fast avläsningstillfälle räknas
   ingen energi dubbelt, oavsett om pumpen räknar per klocktimme eller med rullande fönster.
2. Pumpens uppgift om aktuell effekt (32306 och 31028), som summeras vid varje avläsning.
   Den används för den pågående timmen och för timmar där loggen saknas.

COP räknas bara på timmar där loggen finns.

Pumpens uppgift om producerad värme innehåller även elpatronens värme, medan förbrukad el inte gör det.
Elpatronens värme dras därför av innan COP räknas, annars ser värmepumpen bättre ut än den är.
Databasen har pumpens siffror orörda. Allt som summarize() lämnar ut gäller kompressorn, utom "add".
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

LOG_MINUTE = 10  # loggen uppdateras några minuter efter hel timme
MAX_GAP = 300    # längre uppehåll än så (sekunder) räknas inte in i summeringen

LOG_KEYS = {
    "log_heat_out": "heat_out", "log_hw_out": "hw_out",
    "log_heat_in": "heat_in", "log_hw_in": "hw_in",
    "log_heat_add": "heat_add", "log_hw_add": "hw_add",
}
LOG_COLS = list(LOG_KEYS.values())
SUM_COLS = ["power_kwh", "add_kwh", "covered_s", "comp_s", "starts", "defrost_s", "defrosts"]
COLS = LOG_COLS + SUM_COLS + ["outdoor_sum", "outdoor_n"]


def hour_of(ts: float) -> int:
    return int(ts // 3600) * 3600


def ratio(out: float, used: float) -> float | None:
    """COP. Under 0,05 kWh el blir kvoten mest avrundningsfel."""
    return round(out / used, 2) if used >= 0.05 else None


class EnergyMeter:
    def __init__(self, db, price_per_kwh: float = 0.0):
        self.db = db
        self.price = price_per_kwh
        cols = ", ".join(f"{c} REAL" for c in COLS)
        db.execute(f"CREATE TABLE IF NOT EXISTS energy_hours (hour INTEGER PRIMARY KEY, {cols})")
        db.commit()
        self.last: tuple[float, bool, bool] | None = None  # tid, kompressor på, avfrostar

    def _add(self, hour: int, **deltas: float) -> None:
        self.db.execute("INSERT OR IGNORE INTO energy_hours (hour) VALUES (?)", (hour,))
        sets = ", ".join(f"{k} = COALESCE({k}, 0) + ?" for k in deltas)
        self.db.execute(f"UPDATE energy_hours SET {sets} WHERE hour = ?", (*deltas.values(), hour))

    def update(self, values: dict[str, dict], comp_on: bool, now: float | None = None) -> None:
        now = time.time() if now is None else now

        def val(k):
            return (values.get(k) or {}).get("value")

        hour, defrosting = hour_of(now), bool(val("defrosting"))
        d: dict[str, float] = {}
        if self.last is not None and 0 < now - self.last[0] <= MAX_GAP:
            dt = now - self.last[0]
            d["covered_s"] = dt
            if val("power_now") is not None:
                d["power_kwh"] = val("power_now") * dt / 3600
            if val("add_heat_power") is not None:
                d["add_kwh"] = val("add_heat_power") * dt / 3600
            d["comp_s"] = dt if self.last[1] else 0
            d["defrost_s"] = dt if self.last[2] else 0
            d["starts"] = 1 if comp_on and not self.last[1] else 0
            d["defrosts"] = 1 if defrosting and not self.last[2] else 0
        if val("outdoor") is not None:
            d["outdoor_sum"], d["outdoor_n"] = val("outdoor"), 1
        if d:
            self._add(hour, **d)
        self.last = (now, comp_on, defrosting)

        if now - hour >= LOG_MINUTE * 60 and all(val(k) is not None for k in LOG_KEYS):
            prev = hour - 3600
            row = self.db.execute("SELECT heat_in FROM energy_hours WHERE hour = ?", (prev,)).fetchone()
            if row is None or row[0] is None:
                self._add(prev, **{col: val(k) for k, col in LOG_KEYS.items()})
        self.db.commit()

    def _rows(self, start: float, end: float) -> list[dict]:
        cur = self.db.execute(
            f"SELECT hour, {', '.join(COLS)} FROM energy_hours WHERE hour >= ? AND hour < ? ORDER BY hour",
            (int(start), int(end)))
        return [dict(zip(["hour", *COLS], r, strict=True)) for r in cur.fetchall()]

    def summarize(self, rows: list[dict]) -> dict:
        t = dict.fromkeys(COLS, 0.0)
        logged, unsplit, check_log, check_power = 0, 0.0, 0.0, 0.0
        for r in rows:
            has_log = r["heat_in"] is not None
            # Elpatronen ger en kWh värme per kWh el
            r = r | {o: max(0.0, (r[o] or 0) - (r[a] or 0)) for o, a in (("heat_out", "heat_add"), ("hw_out", "hw_add"))}
            for c in COLS:
                t[c] += r[c] or 0
            if has_log:
                logged += 1
                # Jämför bara timmar där båda källorna är kompletta
                if (r["covered_s"] or 0) >= 3400:
                    check_log += sum(r[c] for c in ("heat_in", "hw_in", "heat_add", "hw_add"))
                    check_power += r["power_kwh"] or 0
            else:
                unsplit += r["power_kwh"] or 0
        add = t["heat_add"] + t["hw_add"]
        out, used = t["heat_out"] + t["hw_out"], t["heat_in"] + t["hw_in"]
        total = used + add + unsplit
        return {
            "heat_in": round(t["heat_in"], 2), "hw_in": round(t["hw_in"], 2), "add": round(add, 2),
            "unsplit": round(unsplit, 2), "total": round(total, 2),
            "heat_out": round(t["heat_out"], 2), "hw_out": round(t["hw_out"], 2),
            "cop": ratio(out, used), "cop_heat": ratio(t["heat_out"], t["heat_in"]),
            "cop_hw": ratio(t["hw_out"], t["hw_in"]),
            "cop_system": ratio(out + add, used + add),
            "cost": round(total * self.price, 2) if self.price else None,
            "add_power_kwh": round(t["add_kwh"], 2),
            "check": round(check_log / check_power, 2) if check_power >= 1 else None,
            "logged_hours": logged, "covered_h": round(t["covered_s"] / 3600, 1),
            "comp_h": round(t["comp_s"] / 3600, 1), "starts": int(t["starts"]),
            "defrost_min": round(t["defrost_s"] / 60), "defrosts": int(t["defrosts"]),
            "outdoor": round(t["outdoor_sum"] / t["outdoor_n"], 1) if t["outdoor_n"] else None,
        }

    @staticmethod
    def _midnight(day: date) -> float:
        return datetime(day.year, day.month, day.day).timestamp()  # lokal tid, klarar sommartid

    def day(self, day: date) -> dict:
        rows = self._rows(self._midnight(day), self._midnight(day + timedelta(days=1)))
        return {"date": day.isoformat(), **self.summarize(rows),
                "hours": [{"hour": r["hour"], **self.summarize([r])} for r in rows]}

    def days(self, count: int, today: date | None = None) -> dict:
        today = today or date.today()
        first = today - timedelta(days=count - 1)
        out = []
        for i in range(count):
            d = first + timedelta(days=i)
            rows = self._rows(self._midnight(d), self._midnight(d + timedelta(days=1)))
            if rows or out:
                out.append({"date": d.isoformat(), **self.summarize(rows)})
        everything = self._rows(self._midnight(first), self._midnight(today + timedelta(days=1)))
        return {"days": out, "period": self.summarize(everything), "price": self.price or None}
