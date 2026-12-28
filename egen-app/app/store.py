"""Historik i SQLite."""
from __future__ import annotations

import os
import sqlite3
import time


class Store:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS samples (ts INTEGER, key TEXT, value REAL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS idx_samples ON samples(key, ts)")
        self.db.execute("CREATE TABLE IF NOT EXISTS events (ts INTEGER, level TEXT, code TEXT, message TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        self.db.commit()

    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
        self.db.commit()

    def note_version(self, version: str) -> None:
        """Skriver i händelseloggen när appen har bytt version."""
        row = self.db.execute("SELECT value FROM meta WHERE key='version'").fetchone()
        if row and row[0] == version:
            return
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('version', ?)", (version,))
        self.add_event("info", "version", f"Appen bytte version från {row[0]} till {version}" if row
                       else f"Appen startade för första gången med version {version}")

    def add_samples(self, values: dict[str, float | None], ts: int | None = None) -> None:
        ts = ts or int(time.time())
        rows = [(ts, k, float(v)) for k, v in values.items() if isinstance(v, (int, float))]
        self.db.executemany("INSERT INTO samples VALUES (?,?,?)", rows)
        self.db.commit()

    def history(self, key: str, hours: float = 24, points: int = 400) -> list[list[float]]:
        since = int(time.time() - hours * 3600)
        bucket = max(1, int(hours * 3600 / points))
        cur = self.db.execute(
            "SELECT (ts / ?) * ? AS b, AVG(value) FROM samples WHERE key=? AND ts>=? GROUP BY b ORDER BY b",
            (bucket, bucket, key, since),
        )
        return [[r[0], round(r[1], 2)] for r in cur.fetchall()]

    def history_raw(self, key: str, since: float) -> list[tuple[int, float]]:
        cur = self.db.execute("SELECT ts, value FROM samples WHERE key=? AND ts>=? ORDER BY ts", (key, int(since)))
        return cur.fetchall()

    def lowest(self, key: str, hours: float = 24) -> float | None:
        cur = self.db.execute("SELECT MIN(value) FROM samples WHERE key=? AND ts>=?", (key, int(time.time() - hours * 3600)))
        return cur.fetchone()[0]

    def add_event(self, level: str, code: str, message: str) -> None:
        self.db.execute("INSERT INTO events VALUES (?,?,?,?)", (int(time.time()), level, code, message))
        self.db.commit()

    def events(self, limit: int = 50) -> list[dict]:
        cur = self.db.execute("SELECT ts, level, code, message FROM events ORDER BY ts DESC LIMIT ?", (limit,))
        return [{"ts": r[0], "level": r[1], "code": r[2], "message": r[3]} for r in cur.fetchall()]

    def prune(self, days: int = 400) -> None:
        self.db.execute("DELETE FROM samples WHERE ts < ?", (int(time.time() - days * 86400),))
        self.db.commit()
