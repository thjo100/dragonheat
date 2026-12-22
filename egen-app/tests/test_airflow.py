"""Filterpåminnelsen: luftflöde per procent fläktfart, dygn för dygn."""
import asyncio

import pytest

from app import airflow
from app.alerts import AlertEngine
from app.config import Config
from app.store import Store
from tests.test_alerts import FakeNotifier, FakeStore

NOW = 20_000 * airflow.DAY + 3600


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / "x.db"))


def fill(store, days_ago, flow, fan=65, defrost=0, n=120):
    start = (20_000 - days_ago) * airflow.DAY
    for i in range(n):
        store.add_samples({"airflow": flow, "exhaust_fan": fan, "defrosting": defrost}, ts=start + i * 60)


def test_clogged_filter_shows_as_drop(store):
    for d in range(10, 3, -1):
        fill(store, d, 178)
    for d in (3, 2, 1):
        fill(store, d, 142)
    assert airflow.drop_percent(airflow.daily_ratio(store.db, NOW)) == 20


def test_slower_fan_is_not_a_clogged_filter(store):
    for d in range(6, 3, -1):
        fill(store, d, 178, fan=65)
    for d in (3, 2, 1):
        fill(store, d, 82, fan=30)
    assert airflow.drop_percent(airflow.daily_ratio(store.db, NOW)) < 5


def test_defrost_short_days_and_today_are_left_out(store):
    fill(store, 3, 178)
    fill(store, 2, 178, defrost=1)
    fill(store, 1, 178, n=10)
    fill(store, 0, 178)
    assert len(airflow.daily_ratio(store.db, NOW)) == 1


def test_too_little_history_says_nothing():
    assert airflow.drop_percent([2.7, 2.0, 2.0]) is None


def test_reminder_comes_once_and_can_be_turned_off():
    engine = AlertEngine(Config(host="x"), FakeStore(), FakeNotifier())
    for drop in (None, 14, 15, 20):
        asyncio.run(engine.filter_result(drop))
    assert [t for t, _ in engine.notifier.sent] == ["Nibe: Dags att titta på luftfiltret"]
    off = AlertEngine(Config(host="x", filter_drop_percent=0), FakeStore(), FakeNotifier())
    asyncio.run(off.filter_result(50))
    assert off.active == {}
