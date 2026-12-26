"""Exercise the anomaly reports through the local API and its migrated SQLite store."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import incident_service, monitor
from app.benchmark import TEST_SIZE, TRAIN_SIZE, Benchmark
from app.collector import Collector
from app.detection import DISPLAY_LIMIT
from app.detector import MIN_TRAIN, Point
from app.forecast import MAX_AGE
from app.main import create_app
from app.schemas import Sample
from app.storage import Store, incident_state, migrate, samples

LOCAL = "/api/v1/anomalies/local"
EVALUATION = "/api/v1/anomalies/evaluation"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    url = f"sqlite:///{tmp_path / 'analysis.sqlite3'}"
    migrate(url)
    # Keep the monitor's startup sample. No further ticks or sandbox clock advances
    # should change the snapshots while the test exercises the two read-only routes.
    now = datetime.now(UTC)
    sample = Sample(time=now, cpu=35, memory=59, disk=65)
    monkeypatch.setattr(Collector, "collect", lambda *_: (sample, []))
    monkeypatch.setattr(monitor, "INTERVAL", 600)
    monkeypatch.setattr(incident_service, "utc_now", lambda: now)
    with TestClient(
        create_app(url), base_url="http://127.0.0.1:3000", client=("127.0.0.1", 51000)
    ) as api:
        yield api


@pytest.mark.parametrize("path", [LOCAL, EVALUATION])
def test_reports_require_same_origin_get_without_inputs(client: TestClient, path: str):
    assert client.get(path, headers={"origin": "http://localhost:3000"}).status_code == 403
    assert client.get(path, params={"host": "other"}).status_code == 422
    assert client.request("GET", path, json={"cpu": 99}).status_code == 422
    assert client.post(path).status_code == 405


def test_warmup_and_current_disk_rule_even_without_another_sample(client: TestClient):
    response = client.get(LOCAL)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    report = response.json()
    assert report["status"] == "warming"
    assert report["reason"] and report["minimum"] == MIN_TRAIN
    assert report["training_count"] < MIN_TRAIN
    assert report["threshold"] is None and report["points"] == []
    assert report["forecast"]["status"] == "insufficient"
    assert report["disk_rule_enabled"]

    for threshold, enabled in [(62, True), (73, False)]:
        rule = {
            "metric": "disk",
            "threshold": threshold,
            "enabled": enabled,
            "consecutive": 1,
            "severity": "warning",
        }
        assert client.put("/api/v1/incidents/local/rules", json=rule).status_code == 200
        updated = client.get(LOCAL).json()
        assert updated["last_sample"] == report["last_sample"]
        assert updated["disk_rule_enabled"] is enabled
        assert updated["forecast"]["threshold"] == threshold
        if enabled:
            assert updated["forecast"]["status"] == "reached"


def test_ready_scores_use_older_local_history_and_are_stable_on_repoll(client: TestClient):
    sampler = client.app.state.monitor
    latest = sampler.latest
    earlier = [
        Sample(
            time=latest.time - timedelta(seconds=5 * i),
            cpu=30 + i % 12,
            memory=51 + i % 11,
            disk=65,
        )
        for i in range(240, 0, -1)
    ]
    with sampler.store.engine.begin() as connection:
        connection.execute(samples.insert(), [row.model_dump() for row in earlier])
        connection.execute(
            samples.insert(),
            [{**row.model_dump(), "host": "other", "cpu": 100} for row in earlier],
        )

    response = client.get(LOCAL)
    assert response.status_code == 200
    report = response.json()
    assert report["status"] == "ready"
    assert report["training_count"] >= MIN_TRAIN
    assert report["features"] == ["cpu", "memory"]
    assert report["threshold"] > 0
    points = [Point.model_validate(row) for row in report["points"]]
    assert len(points) == DISPLAY_LIMIT
    train_start = datetime.fromisoformat(report["train_start"])
    train_end = datetime.fromisoformat(report["train_end"])
    assert earlier[0].time <= train_start < train_end < points[0].time
    assert [point.time for point in points] == sorted({point.time for point in points})
    assert points[-1].time == datetime.fromisoformat(report["last_sample"]) == latest.time
    local = {row.time: row for row in [*earlier, latest]}
    assert all(p.score is not None and p.readings["cpu"] == local[p.time].cpu for p in points)
    assert client.get(LOCAL).json()["points"] == report["points"]

    # One new observation should advance the displayed window without changing earlier scores.
    new = Sample(time=latest.time + timedelta(seconds=5), cpu=95, memory=88, disk=65)
    sampler.store.save(new)
    advanced = client.app.state.analysis.report(now=new.time)
    assert advanced.train_end == train_end
    assert advanced.points[:-1] == points[1:]
    assert advanced.points[-1].time == new.time


def test_stale_sample_cannot_supply_a_current_disk_forecast(client: TestClient):
    sample = client.app.state.monitor.latest
    analysis = client.app.state.analysis
    assert analysis.report(now=sample.time).forecast.current == sample.disk
    stale = analysis.report(now=sample.time + MAX_AGE)
    assert stale.last_sample == sample.time
    assert stale.forecast.status == "insufficient"
    assert stale.forecast.current is None
    assert stale.forecast.estimated_at is None


def test_outage_is_redacted_recoverable_and_does_not_block_synthetic_evaluation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    def unavailable(*args):
        raise sa.exc.SQLAlchemyError("private database value")

    assert client.get(LOCAL).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(Store, "recent", unavailable)
        response = client.get(LOCAL)
        assert response.status_code == 503
        assert "private database value" not in response.text + caplog.text
        assert client.get(EVALUATION).status_code == 200
    assert client.get(LOCAL).status_code == 200


def snapshot(store: Store):
    with store.engine.connect() as connection:
        return (
            connection.execute(sa.select(incident_state.c.snapshot)).scalar_one(),
            connection.execute(sa.select(samples).order_by(samples.c.time)).all(),
        )


def test_evaluation_is_synthetic_and_neither_report_changes_live_or_sandbox_state(
    client: TestClient,
):
    baseline = client.get(LOCAL).json()
    scenario = {"service": "worker-sandbox", "metric": "cpu", "duration_seconds": 60}
    assert client.post("/api/v1/sandbox/start", json=scenario).status_code == 200
    sampler = client.app.state.monitor
    before = snapshot(sampler.store)
    assert sampler.traffic.requests == 0
    evaluation = client.get(EVALUATION)
    assert evaluation.status_code == 200
    assert evaluation.headers["cache-control"] == "no-store"
    benchmark = Benchmark.model_validate(evaluation.json())
    assert benchmark.training_count == TRAIN_SIZE
    assert benchmark.train_end < benchmark.test_start
    assert len(benchmark.points) == TEST_SIZE
    assert client.get(LOCAL).json() == baseline
    assert sampler.traffic.requests == 0
    assert snapshot(sampler.store) == before
    for source in ("local", "sandbox"):
        assert client.get(f"/api/v1/notifications/{source}").json() == []
