"""Baseline selection and refresh against a fixed clock and in-memory SQLite."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from app.detection import AnalysisService
from app.schemas import Sample
from app.storage import Store, incident_state, metadata, samples


@pytest.fixture
def store() -> Iterator[Store]:
    db = Store("sqlite://")
    try:
        metadata.create_all(db.engine)
        with db.engine.begin() as connection:
            connection.execute(incident_state.insert().values(id=1))
        yield db
    finally:
        db.close()


def readings(count: int) -> list[Sample]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        Sample(time=start + timedelta(seconds=5 * i), cpu=30 + i % 12, memory=52, disk=63)
        for i in range(count)
    ]


def seed(store: Store, rows: list[Sample]) -> AnalysisService:
    with store.engine.begin() as connection:
        connection.execute(samples.insert(), [row.model_dump() for row in rows])
    return AnalysisService(store)


def test_sixty_complete_readings_need_a_later_observation(store: Store):
    rows = readings(63)
    rows[10].memory = None
    rows[62].disk = None
    service = seed(store, rows)
    assert service.report(rows[59].time).training_count == 59
    full = service.report(rows[60].time)
    assert full.training_count == 60 and full.status == "warming"
    assert full.points == [] and full.threshold is None
    ready = service.report(rows[61].time)
    assert ready.training_count == 60 and ready.status == "ready"
    assert ready.train_end == rows[60].time
    (first,) = ready.points
    assert first.time == rows[61].time and first.score is not None
    previous, gap = service.report(rows[62].time).points
    assert previous == first and gap.severity == "unavailable"


def test_flat_baseline_expands_only_after_another_observation(store: Store):
    rows = readings(63)
    for row in rows[:61]:
        row.cpu = 30
    service = seed(store, rows)
    # Even the first varying value cannot be used to train a model to score itself.
    for end in (60, 61):
        report = service.report(rows[end].time)
        assert report.status == "waiting"
        assert not report.points and report.threshold is None
    expanded = service.report(rows[62].time)
    assert expanded.status == "ready" and expanded.training_count == 62
    assert expanded.train_end == rows[61].time
    assert [p.time for p in expanded.points] == [rows[62].time]


def test_refresh_after_240_later_observations_keeps_last_120_for_scoring(store: Store):
    rows = readings(300)
    service = seed(store, rows)
    first = service.report(rows[60].time)
    before = service.report(rows[298].time)
    assert first.train_end == before.train_end == rows[59].time
    assert len(before.points) == 120
    refreshed = service.report(rows[299].time)
    assert refreshed.training_count == 180
    assert refreshed.train_end == rows[179].time
    assert [p.time for p in refreshed.points] == [row.time for row in rows[180:]]


def test_raw_tail_is_limited_before_filtering_and_training_is_capped(store: Store):
    rows = readings(1401)
    for row in rows[841:1400]:
        row.cpu = None
    service = seed(store, rows)
    capped = service.report(rows[840].time)
    assert capped.training_count == 720
    assert capped.train_start == rows[1].time and capped.train_end == rows[720].time

    # The newest 1,000 raw rows start at index 401. Gaps still occupy that window.
    sparse = service.report(rows[-1].time)
    assert sparse.train_start == rows[401].time and sparse.train_end == rows[840].time
    assert sparse.training_count == 440
    assert sparse.points[-1].score is not None
    boundary = rows[-1].time + timedelta(days=1)
    assert service.report(boundary).training_count == 1
    expired = service.report(boundary + timedelta(microseconds=1))
    assert expired.status == "warming" and expired.last_sample is None
