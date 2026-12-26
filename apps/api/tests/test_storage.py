"""Exercise the real migrations and SQL on SQLite and, on request, local PostgreSQL."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from secrets import token_hex

import pytest
import sqlalchemy as sa

from app import storage
from app.detection import AnalysisService
from app.incident_engine import new_state
from app.schemas import Sample
from app.storage import MAX_POINTS, RETENTION, Store, database_url, migrate, samples

BACKENDS = ["sqlite"]
if os.getenv("CLOUDPULSE_TEST_POSTGRES") == "1":
    BACKENDS.append("postgres")

START = datetime(2026, 7, 22, 13, 30, 0, 123456, tzinfo=UTC)
SECOND = timedelta(seconds=1)


@pytest.fixture(params=BACKENDS)
def url(request, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sa.URL]:
    if request.param == "sqlite":
        yield sa.URL.create("sqlite", database=str(tmp_path / "test.sqlite3"))
        return

    # Never write test observations to the collector's tables.
    monkeypatch.setenv("CLOUDPULSE_DB", "postgres")
    base = database_url()
    engine = sa.create_engine(base)
    schema = f"cloudpulse_test_{token_hex(10)}"
    with engine.begin() as connection:
        connection.execute(sa.schema.CreateSchema(schema))
    try:
        yield base.update_query_dict({"options": f"-csearch_path={schema}"})
    finally:
        with engine.begin() as connection:
            connection.execute(sa.schema.DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def store(url: sa.URL) -> Iterator[Store]:
    migrate(url)
    db = Store(url)
    try:
        yield db
    finally:
        db.close()


def test_migration_and_reopening_preserve_readings(store: Store, url: sa.URL):
    sample = Sample(
        time=START,
        cpu=56.22,
        memory=25,
        memory_total_bytes=2**35,
        memory_used_bytes=2**33,
        disk=50,
        disk_total_bytes=2**40,
        disk_used_bytes=2**39,
        inbound=1.24,
        outbound=2.21,
        uptime_seconds=724,
        latency=11.82,
        error_rate=0.5,
        requests=200,
    )
    store.save(sample)
    store.close()
    migrate(url)
    restarted = Store(url)
    try:
        assert restarted.backend == url.get_backend_name()
        assert restarted.history("local", START, START) == [sample]
    finally:
        restarted.close()


def test_bounds_hosts_and_missing_values(store: Store):
    eastern = timezone(timedelta(hours=-5))
    one = Sample(time=START.astimezone(eastern))
    two = Sample(time=START + SECOND)
    for sample in (two, one, Sample(time=START, host="other"), Sample(time=START - SECOND)):
        store.save(sample)

    result = store.history("local", START.astimezone(eastern), two.time)
    assert result == [one, two]
    assert result[0].time.tzinfo == UTC
    assert result[0].cpu is None
    assert store.history("unknown", START, two.time) == []
    assert store.history("local", START, two.time, limit=1) == [two]
    with pytest.raises(ValueError):
        store.history("local", two.time, START)
    with pytest.raises(ValueError):
        store.history("local", START.replace(tzinfo=None), two.time)
    with pytest.raises(ValueError):
        store.history("local", START, two.time, limit=0)


def test_downsampling_retains_real_rows_and_endpoints(store: Store):
    readings = [Sample(time=START + SECOND * i, cpu=i % 101) for i in range(2 * MAX_POINTS + 1)]
    with store.engine.begin() as connection:
        connection.execute(samples.insert(), [reading.model_dump() for reading in readings])
    end = readings[-1].time
    selected = store.history("local", START, end, limit=1000)
    assert len(selected) == MAX_POINTS
    assert selected[0] == readings[0]
    assert selected[-1] == readings[-1]
    assert all(a.time < b.time for a, b in zip(selected, selected[1:], strict=False))
    assert all(s == readings[(s.time - START) // SECOND] for s in selected)
    assert store.history("local", START, end, limit=2) == [readings[0], readings[-1]]


def test_retention_keeps_exact_boundary(store: Store):
    old = Sample(time=START - RETENTION - SECOND)
    boundary = Sample(time=START - RETENTION)
    new = Sample(time=START)
    store.save(old)
    store.save(boundary)
    store.save(new)
    store.save(old)  # A late write cannot extend the retention period.
    assert store.history("local", old.time, START) == [boundary, new]


def test_database_rejects_duplicates_and_invalid_measurements(store: Store):
    sample = Sample(time=START, cpu=12)
    store.save(sample)
    with pytest.raises(sa.exc.IntegrityError):
        store.save(sample)
    # Bypass Pydantic to check that storage constraints also protect direct inserts.
    for fields in (
        {"source": "simulated"},
        {"cpu": 101},
        {"inbound": -1},
        {"disk_used_bytes": 2, "disk_total_bytes": 1},
        {"requests": -5},
    ):
        row = {**sample.model_dump(), "time": START + SECOND, **fields}
        with pytest.raises(sa.exc.IntegrityError), store.engine.begin() as connection:
            connection.execute(samples.insert(), row)
    assert store.history("local", START, START + SECOND) == [sample]


def test_database_configuration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    env = tmp_path / ".env"
    monkeypatch.setattr(storage, "ENV_FILE", env)
    monkeypatch.setattr(storage, "API_DIR", tmp_path)
    for key in ("CLOUDPULSE_DB", "POSTGRES_PORT", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    assert database_url().database == str(tmp_path / ".data" / "metrics.sqlite3")
    monkeypatch.setenv("CLOUDPULSE_DB", "unknown")
    with pytest.raises(ValueError, match="CLOUDPULSE_DB"):
        database_url()
    monkeypatch.setenv("CLOUDPULSE_DB", "postgres")
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
        database_url()
    password = f"{token_hex(12)}@%:/?"
    env.write_text(f"POSTGRES_PASSWORD={password}\nPOSTGRES_PORT=5433\n")
    configured = database_url()
    assert configured.host == "127.0.0.1"
    assert configured.port == 5433
    assert configured.password == password
    assert password not in str(configured)


def test_incident_snapshot_survives_restart_and_failed_writes(store: Store, url: sa.URL):
    first = '{"sandbox":{"readings":[]}}'
    assert store.update_incidents(lambda previous: (first, previous)) is None
    with pytest.raises(sa.exc.IntegrityError), store.engine.begin() as connection:
        connection.execute(storage.incident_state.update().values(snapshot="uncommitted"))
        connection.execute(storage.incident_state.insert().values(id=2, snapshot="{}"))
    store.close()
    reopened = Store(url)
    try:
        assert reopened.update_incidents(lambda raw: (raw, raw)) == first
        assert reopened.history("local", START, START + SECOND) == []
    finally:
        reopened.close()


def test_analysis_reads_a_contiguous_tail_and_committed_disk_rule(store: Store):
    rows = [
        Sample(time=START + i * 5 * SECOND, cpu=10 + i % 20, memory=30, disk=64) for i in range(61)
    ]
    with store.engine.begin() as connection:
        connection.execute(samples.insert(), [row.model_dump() for row in rows])
    eastern = timezone(timedelta(hours=-5))
    now = rows[-1].time
    assert store.recent("local", START, now.astimezone(eastern), 3) == rows[-3:]

    state = new_state()
    state.local.rules = [
        rule.model_copy(update={"threshold": 63.0}) if rule.metric == "disk" else rule
        for rule in state.local.rules
    ]
    store.update_incidents(lambda _: (state.model_dump_json(), None))
    result = AnalysisService(store).report(now)
    assert result.forecast.status == "reached"
    assert result.forecast.threshold == 63
    assert result.train_end == rows[-2].time
    assert result.points[0].time == now
