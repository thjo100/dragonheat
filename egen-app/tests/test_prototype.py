"""Prototypen ska visa samma sak som appen, så dess påhittade svar måste ha samma form som de riktiga."""
import importlib.util
import json
import re

import httpx
from conftest import ROOT
from test_app import wait_status

from app import __version__

spec = importlib.util.spec_from_file_location("bygg", ROOT / "prototyp/bygg.py")
bygg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bygg)


def test_prototype_answers_like_the_real_app(start):
    app = start(garage=16)
    real = wait_status(app, lambda s: s["garage"] and s["garage"]["lowest_24h"] and s.get("live") and s["version"])
    fake = bygg.data()
    assert real["version"] == fake["status"]["version"] == __version__
    assert set(fake["status"]) == set(real)
    for part in ("compressor", "garage", "live"):
        assert set(fake["status"][part]) == set(real[part]), part
    assert set(fake["status"]["values"]) <= set(real["values"])
    energy = httpx.get(f"{app.url}/api/energy").json()
    assert set(fake["energy"]) == set(energy)
    assert set(fake["energy"]["period"]) == set(energy["period"])


def test_page_is_one_file_without_secrets():
    page = bygg.build()
    assert "__DATA__" not in page
    assert not re.search(r'(?:src|href)="/', page)
    assert json.dumps(__version__) in page
