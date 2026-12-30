"""Validate the matching dashboard, download and forecast across both SQL engines."""

import csv
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from statistics import fmean

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import incident_engine as engine
from app import monitor
from app.analytics import Stats, report
from app.analytics_forecast import project
from app.collector import Collector
from app.main import create_app
from app.schemas import Sample
from app.storage import Store, migrate, samples

BASE = "/api/v1/analytics"
DAY = timedelta(days=1)
NOW = datetime(2026, 6, 11, 12, tzinfo=UTC)


@pytest.fixture
def store(url: sa.URL) -> Iterator[Store]:
    migrate(url)
    db = Store(url)
    try:
        yield db
    finally:
        db.close()


def seed(store: Store, rows: list[Sample]) -> None:
    with store.engine.begin() as connection:
        connection.execute(samples.insert(), [reading.model_dump() for reading in rows])


@pytest.mark.parametrize("metric", ["cpu", "memory", "disk"])
def test_example_uses_only_requested_dates_and_services(metric):
    # No tables exist. An example must not read or write the local database.
    db = Store("sqlite://")
    default = report(db, metric=metric)
    assert default.summary.samples == 3 * 24 * 30
    assert default.summary.requests == sum(row.requests for row in default.daily)
    assert default.summary.incidents == sum(row.incidents for row in default.by_service)
    assert len(default.forecast.backtest) == len(default.forecast.predictions) == 7
    assert default.forecast.status == "ready"
    assert default.forecast.predictions[0].date == default.end + DAY
    for comparison in default.forecast.backtest:
        row = next(item for item in default.daily if item.date == comparison.date)
        assert comparison.actual == getattr(row, metric)
    assert default.forecast.mae == round(
        fmean(abs(p.actual - p.predicted) for p in default.forecast.backtest), 2
    )

    focused = report(db, metric=metric, service="worker")
    assert focused.by_service == [r for r in default.by_service if r.service == "worker"]
    narrowed = report(db, start=focused.start + DAY, end=focused.start + 4 * DAY, service="worker")
    assert narrowed.daily == focused.daily[1:5]
    assert narrowed.summary.samples == 4 * 24
    assert narrowed.forecast.status == "insufficient"
    assert not narrowed.forecast.predictions
    db.close()


def test_raw_readings_weight_requests_and_preserve_missing_measurements(store: Store):
    rows = [Sample(time=NOW - timedelta(seconds=i), cpu=20) for i in range(1, 501)]
    rows += [
        Sample(time=NOW, requests=1, error_rate=100, latency=200, cpu=80),
        Sample(time=NOW - DAY, requests=9, error_rate=0, latency=20, disk=15),
        Sample(time=NOW - DAY * 3, requests=20, error_rate=None, latency=None),
        Sample(time=NOW - DAY * 7, requests=200, disk=90),  # prior to date range
        Sample(time=NOW + timedelta(seconds=1), requests=400, disk=60),  # future
        Sample(time=NOW, host="another", requests=500, disk=80),
    ]
    seed(store, rows)
    result = report(store, source="local", now=NOW)
    assert len(result.daily) == 7 and all(item.partial for item in result.daily)
    assert result.summary.samples == 503  # no 360-point chart cap
    assert result.summary.requests == 30 and result.summary.rated_requests == 10
    assert result.summary.success_rate == 90 and result.summary.error_rate == 10
    assert result.summary.latency == 38 and result.summary.disk == 15
    assert result.summary.cpu == round((20 * 500 + 80) / 501, 4)
    assert result.summary.memory is None
    assert result.daily[-3].samples == 0 and result.daily[-3].success_rate is None
    assert result.daily[-4].latency is None and result.daily[-4].error_rate is None
    assert result.forecast.status == "insufficient"


def test_incidents_are_selected_by_detection_and_censored_at_report_end(store: Store):
    midnight = NOW.replace(hour=0)
    state = engine.new_state()
    for delta, cpu in [(-9, 91), (-4, 92), (3, 30), (8, 98), (13, 94)]:
        engine.observe(state, Sample(time=midnight + timedelta(seconds=delta), cpu=cpu))
    scenario = engine.RunRequest(metric="memory", service="db-sandbox", duration_seconds=15)
    engine.start(state, scenario, midnight)
    engine.tick(state, NOW)
    state.local.next_id = 150
    store.update_incidents(lambda _: (state.model_dump_json(), None))
    snapshot = store.incident_snapshot()

    yesterday = NOW.date() - DAY
    earlier = report(store, source="local", start=yesterday, end=yesterday, now=NOW)
    assert earlier.summary.incidents == 1 and earlier.summary.resolved == 0
    assert earlier.summary.mttd_seconds == 5 and earlier.summary.mttr_seconds is None
    complete = report(store, source="local", now=NOW)
    assert complete.summary.incidents == 2 and complete.summary.resolved == 1
    assert complete.daily[-2].resolved == 1 and complete.daily[-1].resolved == 0
    assert complete.summary.mttr_seconds == 7 and complete.incidents_limited
    assert store.incident_snapshot() == snapshot


def test_local_forecast_uses_observed_hours_and_excludes_current_partial_day(store: Store):
    first = NOW.replace(hour=0) - 6 * DAY
    seed(
        store,
        [
            Sample(
                time=first + d * DAY + timedelta(hours=h), cpu=25 + d, disk=40 if h < 17 else None
            )
            for d in range(6)
            for h in range(18)
        ]
        + [Sample(time=NOW, cpu=100)],
    )
    result = report(store, source="local", now=NOW)
    assert result.daily[-1].partial and not result.daily[-2].partial
    assert result.forecast.mae == 0 and result.forecast.predictions[0].predicted == 32
    assert result.forecast.predictions[0].date == NOW.date() + DAY
    # Disk lacks 18 hourly observations despite the other resource's coverage.
    disk = report(store, source="local", metric="disk", now=NOW)
    assert disk.forecast.status == "insufficient"


def test_forecast_holdout_excludes_future_values_and_rejects_gaps_or_bad_fits():
    first = date(2026, 1, 1)
    values = [(first + i * DAY, i + 30) for i in range(12)]
    end = values[-1][0]
    expected = project("cpu", values, end, skip_today=False)
    changed = project("cpu", [*values[:-1], (end, 86)], end, skip_today=False)
    assert [r.predicted for r in expected.backtest] == [r.predicted for r in changed.backtest]
    assert changed.mae == 15 and changed.status == "unstable"
    assert not changed.predictions
    gap = project("cpu", values[:8] + values[9:], end, skip_today=False)
    assert gap.status == "insufficient" and not gap.backtest
    impossible = project("disk", [(day, y + 58) for day, y in values], end, skip_today=False)
    assert impossible.status == "unstable" and not impossible.predictions


def test_csv_matches_snapshot_and_endpoint_is_read_only(url, monkeypatch):
    migrate(url)
    sample = Sample(time=datetime.now(UTC), cpu=42)
    monkeypatch.setattr(monitor, "INTERVAL", 600)
    monkeypatch.setattr(Collector, "collect", lambda *_: (sample, []))
    with TestClient(
        create_app(url), base_url="http://127.0.0.1:3005", client=("127.0.0.1", 55100)
    ) as client:
        assert client.get(BASE, headers={"Origin": "http://localhost:3005"}).status_code == 403
        for query in (
            "source=local&service=worker",
            "service=local",
            "source=unknown",
            "metric=latency",
            "extra=true",
            "end=2026-02-30",
            "end=0001-01-01",
            "start=1767225600",
            "start=2026-02-02&end=2026-02-01",
            "service=worker&service=storefront",
            "service=%3Dformula",
            "end=2026-01-30T00:00:00",
        ):
            assert client.get(f"{BASE}?{query}").status_code == 422, query
        assert client.request("GET", BASE, json={"source": "local"}).status_code == 422
        assert client.post(BASE).status_code == 405
        for query in ("source=local", "service=worker&start=2026-02-26&end=2026-03-03"):
            response = client.get(f"{BASE}?{query}")
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            data = response.json()
            rows = list(csv.DictReader(StringIO(data["csv"])))
            assert rows[0]["date"] == data["start"] and rows[-1]["date"] == data["end"]
            for row, day in zip(rows, data["daily"], strict=True):
                assert row["date"] == day["date"] and row["partial"] == str(day["partial"])
                assert row["source"] == data["source"] and row["service"] == data["service"]
                for key in Stats.model_fields:
                    assert row[key] == ("" if day[key] is None else str(day[key]))
        sampler = client.app.state.monitor
        assert sampler.traffic.summarize() == (None, None, 0)

        def unavailable():
            raise OSError("private-marker")

        monkeypatch.setattr(sampler.store, "incident_snapshot", unavailable)
        error = client.get(BASE + "?source=local")
        assert error.status_code == 503 and "private-marker" not in error.text
        assert client.get(BASE).status_code == 200
