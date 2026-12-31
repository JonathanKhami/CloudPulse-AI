"""Request metrics, bounded tracing and the access boundary for both readers."""

import json
import re
from pathlib import Path
from secrets import token_hex

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from app import __version__
from app.main import create_app
from app.observability import TRACES, install_observability
from app.storage import migrate


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.delenv("CLOUDPULSE_OBSERVABILITY", raising=False)
    monkeypatch.delenv("CLOUDPULSE_AUTH", raising=False)
    url = f"sqlite:///{tmp_path / 'test.sqlite3'}"
    migrate(url)
    return url


def connect(database: str, ip: str = "127.0.0.1") -> TestClient:
    return TestClient(create_app(database), base_url="http://127.0.0.1:8105", client=(ip, 51515))


def test_default_metrics_and_scrape_isolation(database: str, capsys) -> None:
    with connect(database) as client:
        response = client.get("/api/v1/analytics?metric=invalid")
        assert response.status_code == 422
        assert "x-trace-id" not in response.headers
        assert client.get(TRACES).json() == {"enabled": False, "traces": []}
        scrape = client.get("/metrics")
        assert scrape.status_code == 200
        assert scrape.headers["cache-control"] == "no-store"
        assert scrape.headers["content-type"].startswith("text/plain")
        assert client.get("/metrics").text == scrape.text
        assert client.app.state.monitor.traffic.requests == 0
        assert "http.request" not in capsys.readouterr().out

        families = list(text_string_to_metric_families(scrape.text))
        assert all(f.name.startswith("cloudpulse_http_") for f in families)
        requests = [
            s for f in families for s in f.samples if s.name == "cloudpulse_http_requests_total"
        ]
        assert len(requests) == 1
        assert requests[0].labels == {
            "method": "GET",
            "route": "/api/v1/analytics",
            "status": "422",
        }
        assert requests[0].value == 1
        [duration] = [
            s
            for f in families
            for s in f.samples
            if s.name == "cloudpulse_http_request_duration_seconds_count"
        ]
        assert duration.labels == {"method": "GET", "route": "/api/v1/analytics"}
        assert duration.value == 1

    with connect(database) as restarted:
        assert 'status="422"' not in restarted.get("/metrics").text


def test_trace_matches_log_and_response_without_private_data(
    database: str, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setenv("CLOUDPULSE_OBSERVABILITY", "1")
    secret = token_hex(16)
    with connect(database) as client:
        response = client.get(
            f"/api/v1/incidents/{secret}?value={secret}",
            headers={
                "traceparent": f"00-{secret}-0123456789abcdef-00",
                "authorization": f"Bearer {secret}",
                "baggage": f"key={secret}",
            },
        )
        assert response.status_code == 422
        trace_id = response.headers["x-trace-id"]
        assert re.fullmatch(r"[a-f0-9]{32}", trace_id)
        assert trace_id != secret
        report = client.get(TRACES)
        assert report.json()["enabled"] is True
        [trace] = report.json()["traces"]
        assert trace["trace_id"] == trace_id
        assert re.fullmatch(r"[a-f0-9]{16}", trace["span_id"])
        assert trace["route"] == "/api/v1/incidents/{source}"
        assert trace["method"] == "GET"
        assert trace["status"] == 422
        assert trace["duration_ms"] >= 0
        assert trace["time"].endswith("Z")
        assert json.loads(capsys.readouterr().out) == {
            "event": "http.request",
            "service": "cloudpulse-api",
            "version": __version__,
            **trace,
        }
        assert client.post(f"/unknown/{secret}", content=secret).status_code == 404
        assert client.request("CUSTOM", f"/unknown/{secret}").status_code == 404
        scrape = client.get("/metrics")
        report = client.get(TRACES)
        assert "x-trace-id" not in report.headers and "x-trace-id" not in scrape.headers
        assert 'route="/api/v1/incidents/{source}"' in scrape.text
        assert 'method="_OTHER",route="unmatched",status="404"' in scrape.text
        assert secret not in report.text + scrape.text + capsys.readouterr().out


def test_traces_bounded_and_per_worker(database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLOUDPULSE_OBSERVABILITY", "1")
    with connect(database) as client:
        ids = [client.get("/health").headers["x-trace-id"] for _ in range(101)]
        assert len(set(ids)) == 101
        records = client.get(TRACES).json()["traces"]
        assert [r["trace_id"] for r in records] == list(reversed(ids[1:]))
    with connect(database) as restarted:
        assert restarted.get(TRACES).json() == {"enabled": True, "traces": []}


def test_readers_local_only_by_default(database: str) -> None:
    with connect(database, ip="192.0.2.1") as remote:
        for path in ("/metrics", TRACES):
            assert remote.get(path).status_code == 403
    with connect(database) as local:
        for path in ("/metrics", TRACES):
            assert local.get(path, headers={"Origin": "https://example.org"}).status_code == 403


def test_readers_require_admin(database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    admin, viewer = token_hex(32), token_hex(32)
    monkeypatch.setenv("CLOUDPULSE_AUTH", "required")
    monkeypatch.setenv("CLOUDPULSE_ADMIN_TOKEN", admin)
    monkeypatch.setenv("CLOUDPULSE_VIEWER_TOKEN", viewer)
    monkeypatch.setenv("CLOUDPULSE_OBSERVABILITY", "1")
    with connect(database) as client:
        for path in ("/metrics", TRACES):
            assert client.get(path).status_code == 401
            assert (
                client.get(path, headers={"Authorization": f"Bearer {viewer}"}).status_code == 403
            )
            assert client.get(path, headers={"Authorization": f"Bearer {admin}"}).status_code == 200


def test_unhandled_failure_has_a_redacted_server_span(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setenv("CLOUDPULSE_OBSERVABILITY", "1")
    secret = token_hex(16)
    application = FastAPI()

    @application.get("/failure/{identifier}")
    def fail(identifier: str) -> None:
        raise RuntimeError(identifier)

    install_observability(application)
    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get(f"/failure/{secret}")
        assert response.status_code == 500
        [trace] = client.get(TRACES).json()["traces"]
        assert trace["route"] == "/failure/{identifier}"
        assert trace["status"] == 500
        metrics = client.get("/metrics").text
        assert 'route="/failure/{identifier}",status="500"' in metrics
        assert secret not in metrics + json.dumps(trace) + capsys.readouterr().out
