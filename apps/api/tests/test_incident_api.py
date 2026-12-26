"""Exercise real ASGI routes, transactional snapshots and simulated deadlines."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app import incident_service, monitor
from app.collector import Collector
from app.main import create_app
from app.schemas import Sample
from app.storage import Store, migrate

NOW = datetime(2026, 1, 2, 12, tzinfo=UTC)
LOCAL = "/api/v1/incidents/local"
SANDBOX = "/api/v1/incidents/sandbox"
PREVIEWS = "/api/v1/notifications/sandbox"
START = "/api/v1/sandbox/start"
STOP = "/api/v1/sandbox/stop"
METRICS = "/api/v1/metrics"
RUN = {"service": "worker-sandbox", "metric": "cpu", "duration_seconds": 15}
RULE = {"metric": "cpu", "threshold": 93, "consecutive": 2, "severity": "critical", "enabled": True}


def connect(url: str) -> TestClient:
    return TestClient(create_app(url), base_url="http://127.0.0.1:3000", client=("127.0.0.1", 4000))


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Mock:
    clock = Mock(return_value=NOW)
    monkeypatch.setattr(incident_service, "utc_now", clock)
    # Tests control the local collector separately from the incident clock.
    monkeypatch.setattr(monitor, "INTERVAL", 600)
    return clock


@pytest.fixture
def database(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'db.sqlite3'}"
    migrate(url)
    return url


@pytest.fixture
def client(database: str, clock: Mock) -> Iterator[TestClient]:
    with connect(database) as api:
        yield api


def test_lifecycle_acknowledgement_and_timing(client: TestClient, clock: Mock):
    updated = client.put(f"{SANDBOX}/rules", json=RULE)
    assert RULE in updated.json()["rules"]
    assert RULE not in client.get(LOCAL).json()["rules"]
    started = client.post(START, json=RUN)
    assert started.status_code == 200
    assert started.json()["run"]["service"] == "worker-sandbox"
    assert not started.json()["incidents"]
    assert client.get(PREVIEWS).json() == []
    assert client.post(START, json=RUN).status_code == 409

    clock.return_value = NOW + timedelta(seconds=2)
    result = client.get(SANDBOX).json()
    (incident,) = result["incidents"]
    assert incident["severity"] == "critical"
    assert incident["status"] == "open"
    assert result["mttd_seconds"] == 2
    assert result["mttr_seconds"] is None
    assert any(event["incident_id"] == incident["id"] for event in result["logs"])
    ack = f"/{incident['id']}/acknowledge"
    assert client.post(LOCAL + ack).status_code == 409
    acknowledged = client.post(SANDBOX + ack)
    assert acknowledged.json()["incidents"][0]["status"] == "acknowledged"
    assert client.post(SANDBOX + ack).status_code == 409
    assert len(client.get(PREVIEWS).json()) == 1

    clock.return_value = NOW + timedelta(seconds=9)
    resolved = client.post(STOP).json()
    assert resolved["mttr_seconds"] == 7
    assert resolved["run"] is None
    assert len(resolved["incidents"]) == 1
    assert resolved["incidents"][0]["status"] == "resolved"
    assert client.post(STOP).status_code == 409
    messages = client.get(PREVIEWS).json()
    assert [m["incident_id"] for m in messages] == [incident["id"]] * 2
    assert "Resolved" in messages[0]["subject"] and "Opened" in messages[1]["subject"]
    assert client.get("/api/v1/notifications/local").json() == []
    assert client.get(LOCAL).json()["incidents"] == []


def test_restart_reconciles_expired_run_exactly_once(database: str, clock: Mock):
    with connect(database) as api:
        assert api.put(f"{SANDBOX}/rules", json=RULE).status_code == 200
        assert api.post(START, json=RUN).status_code == 200
    clock.return_value = NOW + timedelta(hours=2)
    with connect(database) as api:
        report = api.get(SANDBOX).json()
        assert RULE in report["rules"]
        assert report["run"] is None
        assert report["mttr_seconds"] == 13
        assert report["incidents"][0]["resolved_at"] == "2026-01-02T12:00:15Z"
        assert len(api.get(PREVIEWS).json()) == 2
    with connect(database) as api:
        assert api.get(SANDBOX).json() == report
        assert len(api.get(PREVIEWS).json()) == 2


def test_sandbox_requests_never_enter_host_counters_or_measurements(client: TestClient):
    assert client.post(START, json=RUN).status_code == 200
    assert client.post(START, json=RUN).status_code == 409
    assert client.get(SANDBOX).headers["cache-control"] == "no-store"
    assert client.get(PREVIEWS).status_code == 200
    assert client.post(STOP).status_code == 200
    assert client.post(METRICS).json()["requests"] == 0
    rows = client.get(METRICS).json()["samples"]
    assert len(rows) == 2
    assert all(row["host"] == row["source"] == "local" for row in rows)


def test_real_observer_only_sees_committed_data(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    rule = {**RULE, "consecutive": 1}
    assert client.put(f"{LOCAL}/rules", json=rule).status_code == 200
    monitor_instance = client.app.state.monitor
    first = monitor_instance.latest.time + timedelta(seconds=1)
    collector = Mock(
        side_effect=[
            (Sample(time=first, cpu=99), []),
            (Sample(time=first + timedelta(seconds=1), cpu=99), []),
            (Sample(time=first + timedelta(seconds=2), cpu=12), []),
        ]
    )
    monkeypatch.setattr(Collector, "collect", collector)
    with monkeypatch.context() as patch:
        patch.setattr(Store, "save", Mock(side_effect=SQLAlchemyError("not committed")))
        assert client.post(METRICS).status_code == 503
    assert not client.get(LOCAL).json()["incidents"]
    # Bypass the manual HTTP cooldown by invoking the automatic sampling path.
    client.portal.call(monitor_instance.sample)
    assert client.get(LOCAL).json()["incidents"][0]["status"] == "open"
    client.portal.call(monitor_instance.sample)
    assert client.get(LOCAL).json()["incidents"][0]["status"] == "resolved"
    assert not client.get(SANDBOX).json()["incidents"]


def test_overlapping_start_requests_are_serialized(client: TestClient):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: client.post(START, json=RUN).status_code, range(4)))
    assert sorted(results) == [200, 409, 409, 409]
    assert len(client.get(SANDBOX).json()["readings"]) == 1


def test_invalid_inputs_and_cross_origin_actions_are_rejected(client: TestClient):
    for bad in (
        {"service": "api-prod-01"},
        {"service": "127.0.0.1"},
        {"service": "local"},
        {"service": "https://example.invalid"},
        {"target": "worker-sandbox"},
        {"metric": "disk"},
        {"duration_seconds": 121},
    ):
        assert client.post(START, json={**RUN, **bad}).status_code == 422
    assert client.post(START, params={"target": "production"}, json=RUN).status_code == 422
    assert (
        client.post(START, headers={"origin": "http://localhost:3000"}, json=RUN).status_code == 403
    )
    assert client.post(STOP, json={}).status_code == 422
    assert client.post(f"{SANDBOX}/SIM-0001/acknowledge", json=True).status_code == 422
    assert client.get("/api/v1/incidents/other").status_code == 422
    for source, bad in (
        (SANDBOX, {"metric": "disk"}),
        (LOCAL, {"metric": "availability", "threshold": 0}),
        (LOCAL, {"threshold": 101}),
        (LOCAL, {"consecutive": 6}),
        (SANDBOX, {"url": "https://example.invalid"}),
    ):
        assert client.put(f"{source}/rules", json={**RULE, **bad}).status_code == 422
    assert client.get(SANDBOX).json()["run"] is None


def test_storage_outage_is_isolated_and_does_not_notify(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    with monkeypatch.context() as patch:
        patch.setattr(Store, "update_incidents", Mock(side_effect=SQLAlchemyError("private value")))
        assert client.post(METRICS).status_code == 201
        assert client.get("/health").status_code == 200
        assert client.post(START, json=RUN).status_code == 503
        response = client.get(SANDBOX)
        assert response.status_code == 503
        assert "private value" not in response.text + caplog.text
    assert client.get(SANDBOX).json()["run"] is None
    assert client.get(PREVIEWS).json() == []
    assert client.post(START, json=RUN).status_code == 200


def test_scenarios_expire_and_notify_without_an_open_browser(
    client: TestClient, clock: Mock, monkeypatch: pytest.MonkeyPatch
):
    delivered = Event()
    events = []

    def capture(source, item):
        events.append((source, item.status))
        if item.status == "resolved":
            delivered.set()

    monkeypatch.setattr(incident_service, "deliver", capture)
    assert client.post(START, json=RUN).status_code == 200
    clock.return_value = NOW + timedelta(minutes=1)
    assert delivered.wait(timeout=4)
    assert events == [("sandbox", "open"), ("sandbox", "resolved")]
    assert client.get(SANDBOX).json()["run"] is None


def test_notification_errors_do_not_discard_changes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(incident_service, "deliver", Mock(side_effect=OSError("offline")))
    assert client.put(f"{SANDBOX}/rules", json={**RULE, "consecutive": 1}).status_code == 200
    assert client.post(START, json=RUN).status_code == 200
    (item,) = client.get(SANDBOX).json()["incidents"]
    assert item["status"] == "open"
    assert client.post(STOP).status_code == 200
    assert client.get(SANDBOX).json()["incidents"][0]["status"] == "resolved"
