"""The demo must work even if the normal database and SMTP host are unreachable."""

import os
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app import demo, incident_service, notifications
from app.collector import Collector
from app.main import create_app

HOST = "http://127.0.0.1:3005"
API = "/api/v1"


def test_explicit_demo_database_required():
    with pytest.raises(ValueError, match="separate database"):
        create_app(demo=True)


def test_disposable_sandbox_has_no_host_sampler_or_real_inbox(monkeypatch):
    previous = notifications.OUTBOX
    monkeypatch.setenv("CLOUDPULSE_DB", "postgres")
    monkeypatch.setenv("CLOUDPULSE_SMTP_PORT", "2525")
    monkeypatch.setenv("CLOUDPULSE_OBSERVABILITY", "1")
    monkeypatch.setenv("CLOUDPULSE_REVISION", "a" * 40)
    collect = Mock(side_effect=AssertionError("Host polling in demo"))
    monkeypatch.setattr(Collector, "collect", collect)
    start = datetime(2026, 9, 22, tzinfo=UTC)
    clock = Mock(return_value=start)
    monkeypatch.setattr(incident_service, "utc_now", clock)
    with (
        demo.session() as api,
        TestClient(api, base_url=HOST, client=("127.0.0.1", 44777)) as client,
    ):
        lab = notifications.OUTBOX.parent
        assert (lab / "demo.sqlite3").exists()
        assert "CLOUDPULSE_SMTP_PORT" not in os.environ
        for route in ["metrics", "processes", "devices"]:
            assert client.get(f"{API}/{route}").status_code == 404
            assert client.post(f"{API}/{route}").status_code == 404
        assert "revision" not in client.get("/health").json()
        scenario = {"metric": "availability", "service": "worker-sandbox", "duration_seconds": 15}
        assert client.post(API + "/sandbox/start", json=scenario).status_code == 200
        clock.return_value = start + timedelta(seconds=15)
        result = client.get(API + "/incidents/sandbox").json()
        assert result["incidents"][0]["status"] == "resolved"
        assert client.get(API + "/incidents/local").json()["incidents"] == []
        assert len(list(notifications.OUTBOX.glob("*.eml"))) == 2
        assert client.get(API + "/observability/traces").json()["enabled"]
        activation = {"action": "rollback", "revision": "a" * 40}
        assert client.post(API + "/releases", json=activation).status_code == 409
        assert client.get(API + "/releases").json()["events"] == []
        collect.assert_not_called()
    assert notifications.OUTBOX == previous
    assert not previous.exists()
    assert os.environ["CLOUDPULSE_SMTP_PORT"] == "2525"
    assert not lab.exists()
    with (
        demo.session() as api,
        TestClient(api, base_url=HOST, client=("127.0.0.1", 44777)) as client,
    ):
        assert client.get(API + "/incidents/sandbox").json()["incidents"] == []
