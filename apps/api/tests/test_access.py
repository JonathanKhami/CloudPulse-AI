"""Role and credential boundaries for a single worker behind a private port forward."""

from collections.abc import Iterator
from datetime import UTC, datetime
from secrets import token_hex
from unittest.mock import Mock

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from fastapi.websockets import WebSocketDisconnect

from app import access, monitor
from app.main import create_app
from app.observability import TRACES
from app.storage import migrate

ORIGIN = "http://127.0.0.1"
STREAM = "ws://127.0.0.1/api/v1/metrics/stream"
AUTH = "/api/v1/auth"
METRICS = "/api/v1/metrics"
DEVICES = "/api/v1/devices"
RELEASES = "/api/v1/releases"
ADMIN = token_hex(32)
VIEWER = token_hex(32)


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + key}


@pytest.fixture(autouse=True)
def private_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDPULSE_AUTH", "required")
    monkeypatch.setenv("CLOUDPULSE_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("CLOUDPULSE_VIEWER_TOKEN", VIEWER)
    monkeypatch.delenv("CLOUDPULSE_REVISION", raising=False)
    monkeypatch.setattr(monitor, "INTERVAL", 600)


def connect(url: sa.URL) -> TestClient:
    return TestClient(create_app(url), base_url=ORIGIN, client=("172.17.0.1", 3333))


@pytest.fixture
def client(url: sa.URL) -> Iterator[TestClient]:
    migrate(url)
    with connect(url) as session:
        yield session


@pytest.mark.parametrize(
    ("setting", "invalid"),
    [
        ("AUTH", "optional"),
        ("ADMIN_TOKEN", "a" * 63),
        ("VIEWER_TOKEN", "g" * 64),
        ("VIEWER_TOKEN", ADMIN),
        ("REVISION", "main"),
    ],
)
def test_invalid_configuration_fails_closed(monkeypatch, setting, invalid):
    monkeypatch.setenv("CLOUDPULSE_" + setting, invalid)
    with pytest.raises(RuntimeError):
        create_app()


def test_missing_key_fails_closed(monkeypatch, tmp_path):
    monkeypatch.delenv("CLOUDPULSE_ADMIN_TOKEN")
    # Ignore any secrets mounted in the test runner.
    monkeypatch.setattr(access, "Path", lambda _: tmp_path / "missing")
    with pytest.raises(RuntimeError, match="admin token"):
        create_app()


def test_anonymous_access_and_origin_guard(client):
    assert client.get("/health").status_code == 200
    assert client.get(AUTH + "/session").json() == {"required": True, "role": None}
    assert client.post(AUTH + "/login", headers=bearer("wrong")).status_code == 401
    for path in (DEVICES, RELEASES, METRICS, TRACES, "/metrics", "/api/v1/processes"):
        assert client.get(path).status_code == 401
    assert client.post(DEVICES, json={"name": "Mac"}).status_code == 401
    repeated = [("sec-fetch-site", "same-origin"), ("sec-fetch-site", "cross-site")]
    assert client.get(AUTH + "/session", headers=repeated).status_code == 403
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(STREAM):
        pytest.fail("Accepted an unauthenticated live stream")
    assert exc.value.code == 1008

    for extra in (
        {"host": "external.test"},
        {"origin": "http://127.0.0.1:3005"},
        {"sec-fetch-site": "cross-site"},
    ):
        headers = {**bearer(ADMIN), **extra}
        assert client.get(METRICS, headers=headers).status_code == 403
        assert client.post(AUTH + "/login", headers=headers).status_code == 403
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            client.websocket_connect(STREAM, headers=headers),
        ):
            pytest.fail("Accepted a cross-origin live stream")
        assert exc.value.code == 1008


def test_viewer_permissions_and_logout_close_live_stream(client):
    response = client.post(AUTH + "/login", headers={**bearer(VIEWER), "origin": ORIGIN})
    assert response.json() == {"required": True, "role": "viewer"}
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v1" in cookie
    assert VIEWER not in cookie + response.text
    assert response.headers["cache-control"] == "no-store"
    assert client.get(AUTH + "/session").json()["role"] == "viewer"
    for path in (METRICS, DEVICES, RELEASES):
        assert client.get(path).status_code == 200
        assert client.post(path, json={}).status_code == 403
    for path in (TRACES, "/metrics"):
        assert client.get(path, headers=bearer(VIEWER)).status_code == 403
        assert client.get(path, headers=bearer(ADMIN)).status_code == 200
    report = client.post("/api/v1/costs/report", json={"source": "example"})
    assert report.status_code == 200

    previous = client.cookies[access.COOKIE]
    with client.websocket_connect(STREAM, headers={"origin": ORIGIN}) as socket:
        assert socket.receive_json()["source"] == "local"
        assert client.post(AUTH + "/logout").status_code == 204
        assert access.COOKIE not in client.cookies
        assert client.get(METRICS).status_code == 401
        stale = {"Cookie": access.COOKIE + "=" + previous}
        assert client.get(METRICS, headers=stale).status_code == 401
        # Trigger the next update immediately and verify the existing socket rechecks access.
        assert client.post(METRICS, headers=bearer(ADMIN)).status_code == 201
        with pytest.raises(WebSocketDisconnect) as exc:
            socket.receive_json()
        assert exc.value.code == 1008


def test_device_credential_can_only_submit_readings(client):
    assert client.post(AUTH + "/login", headers=bearer(ADMIN)).json()["role"] == "admin"
    response = client.post(DEVICES, json={"name": "Mac"})
    assert response.status_code == 201
    result = response.json()
    agent = bearer(result["token"])
    revoke = DEVICES + "/" + result["device"]["id"] + "/revoke"
    # A device token must not inherit permissions from a dashboard session cookie.
    for path in (DEVICES, RELEASES, METRICS, TRACES):
        assert client.get(path, headers=agent).status_code == 401
    for path in (revoke, AUTH + "/login", DEVICES):
        assert client.post(path, headers=agent).status_code == 401
    assert client.post(revoke, headers=bearer(VIEWER)).status_code == 403
    data = {"cpu": 20, "memory": 40, "disk": 60}
    ingest = DEVICES + "/ingest"
    for headers in ({}, bearer(ADMIN), bearer(VIEWER)):
        assert client.post(ingest, headers=headers, json=data).status_code == 401
    assert client.post(ingest, headers=agent, json=data).status_code == 200
    assert client.post(revoke).json()["status"] == "revoked"
    assert client.post(ingest, headers=agent, json=data).status_code == 401


def test_running_release_only_and_history_across_restarts(url, monkeypatch):
    migrate(url)
    original, update = token_hex(20), token_hex(20)
    admin = bearer(ADMIN)
    with connect(url) as client:
        deploy = {"action": "deploy", "revision": original}
        assert client.post(RELEASES, headers=admin, json=deploy).status_code == 409
    events = []
    for action, revision in [("deploy", original), ("deploy", update), ("rollback", original)]:
        monkeypatch.setenv("CLOUDPULSE_REVISION", revision)
        with connect(url) as client:
            assert client.get("/health").json()["revision"] == revision
            body = {"action": action, "revision": revision}
            wrong = {**body, "revision": token_hex(20)}
            assert client.post(RELEASES, headers=admin, json=wrong).status_code == 409
            extra = {**body, "service": "other"}
            assert client.post(RELEASES, headers=admin, json=extra).status_code == 422
            assert client.post(RELEASES, headers=bearer(VIEWER), json=body).status_code == 403
            recorded = client.post(RELEASES, headers=admin, json=body)
            assert recorded.status_code == 201
            event = recorded.json()
            assert event["action"] == action and event["revision"] == revision
            assert event["service"] == "cloudpulse-api"
            assert datetime.fromisoformat(event["time"]).tzinfo == UTC
            events.insert(0, event)
    with connect(url) as restarted:
        assert restarted.get(RELEASES, headers=bearer(VIEWER)).json() == {
            "service": "cloudpulse-api",
            "revision": original,
            "events": events,
        }


def test_viewer_can_investigate_but_cannot_control_the_sandbox(client):
    viewer = bearer(VIEWER)
    sandbox = "/api/v1/incidents/sandbox"
    before = client.get(sandbox, headers=viewer).json()
    scenario = {"metric": "cpu", "service": "worker-sandbox", "duration_seconds": 15}
    for method, path, payload in (
        ("POST", "/api/v1/sandbox/start", scenario),
        ("POST", "/api/v1/sandbox/stop", None),
        ("PUT", sandbox + "/rules", before["rules"][0]),
        ("POST", sandbox + "/SIM-0001/acknowledge", None),
    ):
        assert client.request(method, path, headers=viewer, json=payload).status_code == 403
    assert client.get(sandbox, headers=viewer).json() == before
    report = "/api/v1/assistant/example/report"
    assert client.post(report, json={"incident_id": "SIM-0001"}).status_code == 401
    example = client.post(report, headers=viewer, json={"incident_id": "SIM-0001"})
    assert example.status_code == 200 and example.json()["source"] == "example"
    assert client.post("/api/v1/sandbox/start", headers=bearer(ADMIN), json=scenario).is_success
    assert client.get(sandbox, headers=viewer).json()["run"]["service"] == "worker-sandbox"
    assert client.post("/api/v1/sandbox/stop", headers=viewer).status_code == 403
    assert client.post("/api/v1/sandbox/stop", headers=bearer(ADMIN)).is_success


def test_credential_precedence_and_scrape_boundary(client):
    assert client.post(AUTH + "/login", headers=bearer(ADMIN)).is_success
    cookie = access.COOKIE + "=" + client.cookies[access.COOKIE]
    assert client.get(TRACES).is_success
    assert client.get("/metrics", headers={"Cookie": cookie}).status_code == 401
    assert client.get("/metrics", headers=bearer(ADMIN)).is_success
    assert client.get(TRACES, headers=bearer(VIEWER)).status_code == 403
    for headers in (
        [("Authorization", "Bearer invalid")],
        [("Authorization", "Bearer " + ADMIN), ("Authorization", "Bearer " + VIEWER)],
    ):
        assert client.get(METRICS, headers=headers).status_code == 401
        assert client.post(AUTH + "/login", headers=headers).status_code == 401
    assert client.get(METRICS).is_success


def test_session_expiry_and_capacity(client, monkeypatch):
    # Freeze only the access module clock, leaving the ASGI event loop untouched.
    clock = Mock()
    clock.monotonic.return_value = 0
    monkeypatch.setattr(access, "time", clock)
    assert client.post(AUTH + "/login", headers=bearer(VIEWER)).is_success
    policy = client.app.state.access
    clock.monotonic.return_value = access.TTL - 1
    assert client.get(METRICS).is_success
    clock.monotonic.return_value = access.TTL
    assert client.get(METRICS).status_code == 401
    assert not policy.sessions
    assert client.post(AUTH + "/login", headers=bearer(VIEWER)).is_success
    for _ in range(128):
        policy.issue("admin")
    assert len(policy.sessions) == 128
    assert client.get(METRICS).status_code == 401


def test_release_storage_errors_are_safe(client, monkeypatch, caplog):
    db = client.app.state.monitor.store.engine
    revision = token_hex(20)
    monkeypatch.setattr(client.app.state, "revision", revision)

    def unavailable():
        raise sa.exc.SQLAlchemyError("sensitive database diagnostics")

    with monkeypatch.context() as patch:
        patch.setattr(db, "connect", unavailable)
        for response in (
            client.get(RELEASES, headers=bearer(VIEWER)),
            client.post(
                RELEASES, headers=bearer(ADMIN), json={"action": "deploy", "revision": revision}
            ),
        ):
            assert response.status_code == 503
            assert "sensitive database diagnostics" not in response.text + caplog.text
    assert not client.get(RELEASES, headers=bearer(VIEWER)).json()["events"]
