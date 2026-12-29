from datetime import UTC, datetime, timedelta

import pytest

from app import store
from app.schemas import SampleIn
from tests.helpers import sample

NOW = datetime(2026, 5, 10, 12, 2, tzinfo=UTC)


def save(db, *samples):
    store.save(db, [SampleIn(**s) for s in samples])


def test_history_averages_and_keeps_gaps(db):
    noon = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
    save(
        db,
        sample(noon, cpu_percent=10),
        sample(noon + timedelta(minutes=1), cpu_percent=30),
        sample(noon - timedelta(minutes=10), cpu_percent=80, temp_c=None),
    )

    *_, before, gap, last = store.history(db, store.Range.DAY, NOW)

    assert (last.ts, last.cpu, last.cpu_max) == (noon, 20, 30)
    assert (last.mem, last.disk, last.temp) == (25, 10, 50)
    assert (gap.ts, gap.cpu) == (noon - timedelta(minutes=5), None)
    assert (before.cpu, before.temp) == (80, None)


def test_history_ignores_values_outside_range(db):
    save(db, sample(NOW - timedelta(hours=25)), sample(NOW + timedelta(minutes=1)))
    assert all(p.cpu is None for p in store.history(db, store.Range.DAY, NOW))


def test_prune_deletes_only_old_values(db):
    save(db, sample(NOW - timedelta(days=91)), sample(NOW - timedelta(days=89)))
    assert store.prune(db, 90, NOW) == 1
    assert store.latest(db).ts == NOW - timedelta(days=89)


def test_sample_needs_timezone():
    with pytest.raises(ValueError):
        SampleIn(**sample(datetime(2026, 1, 1)))
