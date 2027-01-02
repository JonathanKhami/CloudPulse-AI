from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastapi.websockets import WebSocketDisconnect
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.main import create_app
from app.storage import Store, migrate

ORIGIN = "http://127.0.0.1:3000"
METRICS = "/api/v1/metrics"
PROCESSES = "/api/v1/processes"
STREAM = f"ws://127.0.0.1:3000{METRICS}/stream"


@pytest.fixture
def database(tmp_path: Path) -> str:
    url = f"sqlite:///{tmp_path / 'test.sqlite3'}"
    migrate(url)
    return url


def connect(database: str, ip: str = "127.0.0.1") -> TestClient:
    return TestClient(create_app(database), base_url=ORIGIN, client=(ip, 51515))


@pytest.fixture
def client(database: str) -> Iterator[TestClient]:
    with connect(database) as connection:
        yield connection


def test_health_and_documented_endpoints(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "status": "ok",
        "service": "cloudpulse-api",
        "version": __version__,
    }
    schema = client.get("/openapi.json").json()
    assert schema["info"]["version"] == __version__
    assert set(schema["paths"][METRICS]) == {"get", "post"}
    assert "get" in schema["paths"][PROCESSES]


def test_history_is_durable_and_processes_stay_in_memory(database: str) -> None:
    with connect(database) as client:
        response = client.get(METRICS, params={"window": "15m", "host": "local"})
        assert response.headers["cache-control"] == "no-store"
        history = response.json()
        assert history["backend"] == "sqlite"
        assert history["interval_seconds"] == 5
        assert history["platform"]
        first = history["samples"][-1]
        assert first["source"] == "local"
        assert first["time"].endswith("Z")
        assert "processes" not in first
        processes = client.get(PROCESSES).json()
        assert processes["time"] == first["time"]
        for process in processes["processes"]:
            assert set(process) == {"pid", "name", "cpu", "memory_mib"}
    with connect(database) as restarted:
        history = restarted.get(METRICS, params={"window": "7d"}).json()
        assert history["samples"][0] == first
        assert history["samples"][-1]["time"] > first["time"]
        assert restarted.get(METRICS, params={"host": "other"}).json()["samples"] == []
        # End is inclusive even when the client asks for an earlier snapshot.
        assert restarted.get(METRICS, params={"end": first["time"]}).json()["samples"] == [first]


@pytest.mark.parametrize(
    "query",
    [
        {"window": "3m"},
        {"host": "with spaces"},
        {"unknown": "parameter"},
        {"start": "2026-04-01T00:00:00"},
        {"start": "2026-04-02T12:00:00Z", "end": "2026-04-01T12:00:00Z"},
        {"start": "2026-04-01T12:00:00Z", "end": "2026-04-09T12:00:00Z"},
        {"end": "0001-01-01T00:00:00Z"},
    ],
)
def test_invalid_filters_rejected(client: TestClient, query: dict) -> None:
    assert client.get(METRICS, params=query).status_code == 422


def test_live_sample_matches_storage_and_actual_http_requests(client: TestClient) -> None:
    with client.websocket_connect(STREAM, headers={"origin": ORIGIN}) as socket:
        initial = socket.receive_json()
        assert initial["requests"] == 0
        assert initial["latency"] is None and initial["error_rate"] is None

        assert client.get(PROCESSES).status_code == 200
        assert client.get("/unknown").status_code == 404
        created = client.post(METRICS)
        assert created.status_code == 201
        sample = created.json()
        assert sample["time"] > initial["time"]
        assert sample["requests"] == 2
        assert sample["latency"] > 0
        assert sample["error_rate"] == 50
        assert sample == socket.receive_json() == client.get(METRICS).json()["samples"][-1]


def test_manual_sampling_rejects_external_data_and_enforces_cooldown(client: TestClient) -> None:
    assert client.post(METRICS, json={"cpu": 99}).status_code == 422
    assert client.post(METRICS, params={"host": "other"}).status_code == 422
    assert client.post(METRICS).status_code == 201
    denied = client.post(METRICS)
    assert denied.status_code == 429
    assert 1 <= int(denied.headers["retry-after"]) <= 5


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "null"},
        {"origin": "http://127.0.0.1:8123"},
        {"origin": "https://example.org"},
        {"host": "localhost.example.org"},
        {"sec-fetch-site": "cross-site"},
    ],
)
def test_local_host_and_origin_required(client: TestClient, headers: dict) -> None:
    assert client.get(PROCESSES, headers=headers).status_code == 403
    assert client.post(METRICS, headers=headers).status_code == 403
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        client.websocket_connect(STREAM, headers=headers),
    ):
        pytest.fail("Accepted a cross-origin connection")
    assert exc.value.code == 1008


def test_loopback_peer_required_even_with_local_headers(database: str) -> None:
    with connect(database, ip="192.0.2.1") as remote:
        assert remote.get("/health").status_code == 200
        assert remote.get(METRICS).status_code == 403
        with pytest.raises(WebSocketDisconnect), remote.websocket_connect(STREAM):
            pytest.fail("Accepted a remote connection")


def test_stream_is_read_only(client: TestClient) -> None:
    with client.websocket_connect(STREAM) as socket:
        socket.receive_json()
        socket.send_json({"cpu": 100})
        with pytest.raises(WebSocketDisconnect) as exc:
            socket.receive_json()
        assert exc.value.code == 1008


def test_stale_data_remains_historical_only(client: TestClient) -> None:
    client.app.state.monitor.latest.time = datetime.now(UTC) - timedelta(seconds=16)
    assert client.get(PROCESSES).status_code == 503
    assert client.get(METRICS).json()["samples"]
    with client.websocket_connect(STREAM) as socket, pytest.raises(WebSocketDisconnect) as exc:
        socket.receive_json()
    assert exc.value.code == 1013


def test_storage_failure_is_recoverable_and_logs_no_values(
    database: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def unavailable(*args):
        raise SQLAlchemyError("private database value")

    monkeypatch.setattr(Store, "save", unavailable)
    monkeypatch.setattr(Store, "history", unavailable)
    with connect(database) as client:
        assert client.get("/health").status_code == 200
        assert client.get(PROCESSES).status_code == 503
        history = client.get(METRICS)
        assert history.status_code == 503
        assert "private database value" not in history.text + caplog.text
        assert "SQLAlchemyError" in caplog.text
        monkeypatch.undo()
        assert client.post(METRICS).status_code == 201
        assert client.get(PROCESSES).status_code == 200


def test_control_inputs_are_bounded_and_do_not_echo_rejected_content(client: TestClient):
    marker = "private-submitted-value"
    for verb, route in (
        ("POST", "/api/v1/releases"),
        ("POST", "/api/v1/sandbox/start"),
        ("PUT", "/api/v1/incidents/local/rules"),
    ):
        invalid = client.request(verb, route, json={marker: marker})
        assert invalid.status_code == 422 and marker not in invalid.text
        malformed = client.request(
            verb, route, content='{"' + marker, headers={"content-type": "application/json"}
        )
        assert malformed.status_code == 422 and marker not in malformed.text
        assert client.request(verb, route, content="{}").status_code == 415
        duplicate = [("content-type", "application/json"), ("content-type", "text/plain")]
        assert client.request(verb, route, content="{}", headers=duplicate).status_code == 415
        assert client.request(verb, route, json={"x": marker * 50}).status_code == 413
        streamed = client.request(
            verb,
            route,
            content=iter([b" " * 1024, b"{}"]),
            headers={"content-type": "application/json"},
        )
        assert streamed.status_code == 413
    assert client.get("/api/v1/releases").json()["events"] == []
    assert client.get("/api/v1/incidents/sandbox").json()["run"] is None


def test_readers_reject_ambiguous_input_without_echo(client: TestClient):
    marker = "private-submitted-value"
    for path in (
        f"{METRICS}?window=1h&window=7d",
        f"{METRICS}?{marker}={marker}",
        f"{PROCESSES}?token={marker}",
        f"/api/v1/incidents/{marker}",
        f"/api/v1/notifications/sandbox?token={marker}",
    ):
        response = client.get(path)
        assert response.status_code == 422 and marker not in response.text
    assert client.request("GET", METRICS, content=marker).status_code == 422
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(STREAM + "?token=x"):
        pytest.fail("The stream accepts no query parameters")
    assert exc.value.code == 1008
