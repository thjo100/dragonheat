"""Säkerhetskopia av historiken: python -m app.backup

Kopian blir hel även medan appen skriver till databasen. De fem senaste sparas.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from . import __version__

KEEP = 5


def backup(db_path: str, keep: int = KEEP) -> Path | None:
    source = Path(db_path)
    if not source.exists():
        return None
    folder = source.parent / "backup"
    folder.mkdir(exist_ok=True)
    target = folder / f"nibe-{time.strftime('%Y%m%d-%H%M%S')}-v{__version__}.db"
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    for old in sorted(folder.glob("nibe-*.db"))[:-keep]:
        old.unlink()
    return target


if __name__ == "__main__":
    print(backup(os.environ.get("NIBE_DB", "data/nibe.db")) or "Ingen historik att kopiera än")
