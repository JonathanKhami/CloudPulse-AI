"""Enrolled agents can only append aggregate measurements to their own server identity."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app import devices, monitor
from app.main import create_app
from app.storage import MAX_POINTS, RETENTION, migrate

PATH = "/api/v1/devices"
INGEST = PATH + "/ingest"
START = datetime(2026, 6, 10, 0, tzinfo=UTC)
VALUES = {"cpu": 14.7, "memory": 54, "disk": 33.1}


@pytest.fixture
def clock(monkeypatch):
    clock = Mock(return_value=START)
    monkeypatch.setattr(devices, "now", clock)
    monkeypatch.setattr(monitor, "INTERVAL", 600)
    return clock


def connect(url: sa.URL) -> TestClient:
    return TestClient(create_app(url), base_url="http://127.0.0.1:3005", client=("127.0.0.1", 4000))


@pytest.fixture
def client(url: sa.URL, clock) -> Iterator[TestClient]:
    migrate(url)
    with connect(url) as client:
        yield client


def enroll(client, name):
    issued = client.post(PATH, json={"name": name})
    assert issued.status_code == 201 and issued.headers["cache-control"] == "no-store"
    device, token = issued.json()["device"], issued.json()["token"]
    assert device["status"] == "pending"
    assert device["last_seen"] is device["latest"] is device["revoked_at"] is None
    return PATH + "/" + device["id"], {"Authorization": "Bearer " + token}


def test_isolation_freshness_and_permanent_revocation(client, clock, url):
    a, first = enroll(client, "Lab 1")
    b, second = enroll(client, "Lab 2")
    assert client.post(PATH, json={"name": " LAB 1 "}).status_code == 409
    assert a != b and first != second
    issued = client.post(INGEST, json=VALUES, headers=first)
    assert issued.status_code == 200
    assert issued.json() == {**VALUES, "time": "2026-06-10T00:00:00Z"}
    other = client.post(INGEST, json={**VALUES, "cpu": 79}, headers=second)
    assert other.status_code == 200
    assert client.get(a + "/history").json()["samples"] == [issued.json()]
    assert client.get(b + "/history").json()["samples"] == [other.json()]
    response = client.get(PATH)
    one, two = response.json()["devices"]
    assert one["status"] == two["status"] == "online"
    assert one["latest"] == issued.json() and two["latest"] == other.json()
    assert "token" not in response.text and "cpd_" not in response.text
    with client.app.state.monitor.store.engine.connect() as conn:
        hashes = conn.scalars(sa.select(devices.devices.c.token_hash)).all()
        assert len(set(hashes)) == 2 and all(len(h) == 64 and "cpd_" not in h for h in hashes)
    clock.return_value += timedelta(seconds=31)
    assert client.get(a + "/history").json()["device"]["status"] == "offline"
    assert client.post(INGEST, json=VALUES, headers=first).status_code == 200
    revoked = client.post(a + "/revoke")
    assert revoked.json()["status"] == "revoked"
    assert client.post(a + "/revoke").json() == revoked.json()
    with connect(url) as reopened:
        assert reopened.post(INGEST, json=VALUES, headers=first).status_code == 401
        assert reopened.post(INGEST, json=VALUES, headers=second).status_code == 200
        prior = reopened.get(a + "/history").json()
        assert len(prior["samples"]) == 2 and prior["device"]["status"] == "revoked"


def test_no_other_identity_or_timestamp_inputs(client, clock):
    path, headers = enroll(client, "test")
    fake = {"Authorization": "Bearer cpd_" + "x" * 43}
    for bad in ({}, fake, {"Authorization": "Bearer viewer"}, list(headers.items()) * 2):
        assert client.post(INGEST, headers=bad, json=VALUES).status_code == 401
    for entry in (
        {"id": "other"},
        {"host": "local"},
        {"time": "2026-07-12"},
        {"cpu": True},
        {"disk": -1},
        {"memory": 101},
        {"memory": "10"},
        {"process": "sensitive"},
    ):
        bad = client.post(INGEST, headers=headers, json={**VALUES, **entry})
        assert bad.status_code == 422 and "sensitive" not in bad.text
    assert client.post(INGEST, headers=headers, content="text").status_code == 415
    assert client.post(INGEST, headers=headers, json={"x": "y" * 1025}).status_code == 413
    assert client.post(INGEST + "?token=hidden", headers=headers, json=VALUES).status_code == 422
    assert client.get(path + "/history").json()["samples"] == []
    assert client.get(path + "/history?window=24h&window=7d").status_code == 422
    assert client.get(path + "/history?host=other").status_code == 422
    assert client.get(PATH + "/" + "0" * 32 + "/history").status_code == 404
    assert client.post(PATH, json={"name": "!invalid"}).status_code == 422
    assert client.post(PATH, json={"name": "a" * 49}).status_code == 422
    assert client.post(PATH, json={"name": "ok", "token": "secret"}).status_code == 422
    assert client.get(PATH, headers={"Origin": "https://other.test"}).status_code == 403
    active = {**headers, "Origin": "https://other.test"}
    assert client.post(INGEST, json=VALUES, headers=active).status_code == 403


def test_atomic_rate_limit_and_retention(client, clock):
    path, headers = enroll(client, "lab")
    _, other = enroll(client, "lab2")

    def send(_):
        return client.post(INGEST, headers=headers, json=VALUES).status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sorted(pool.map(send, range(3))) == [200, 429, 429]
    clock.return_value += timedelta(seconds=4)
    assert client.post(INGEST, headers=headers, json=VALUES).status_code == 429
    clock.return_value += timedelta(seconds=1)
    assert client.post(INGEST, headers=headers, json=VALUES).status_code == 200
    clock.return_value += timedelta(minutes=15)
    assert len(client.get(path + "/history?window=15m").json()["samples"]) == 1
    assert len(client.get(path + "/history?window=1h").json()["samples"]) == 2
    clock.return_value += RETENTION
    assert client.get(path + "/history?window=7d").json()["device"]["latest"] is None
    assert client.post(INGEST, headers=other, json=VALUES).status_code == 200
    with client.app.state.monitor.store.engine.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(devices.readings)) == 1


def test_server_timestamps_and_downsampled_history(client, clock):
    path, headers = enroll(client, "office")
    device_id = path.rsplit("/", 1)[1]
    total = MAX_POINTS * 2
    engine = client.app.state.monitor.store.engine
    rows = [
        {**VALUES, "device_id": device_id, "time": START + timedelta(seconds=i * 10)}
        for i in range(total)
    ]
    with engine.begin() as conn:
        conn.execute(devices.readings.insert(), rows)
    clock.return_value += timedelta(seconds=total * 10)
    newest = client.post(INGEST, headers=headers, json=VALUES).json()
    data = client.get(path + "/history?window=24h").json()
    assert data["device"]["latest"] == newest == data["samples"][-1]
    times = [datetime.fromisoformat(row["time"]) for row in data["samples"]]
    assert len(times) == MAX_POINTS
    assert times[0] == START and times == sorted(set(times))
