"""Compare the in-process and PostgreSQL searches over the same bounded history."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa

from app import vector_index
from app.evidence import corpus, example
from app.storage import migrate
from app.vector_index import VectorIndex


@pytest.fixture
def index(url: sa.URL) -> Iterator[VectorIndex]:
    migrate(url)
    engine = sa.create_engine(url)
    try:
        yield VectorIndex(engine)
    finally:
        engine.dispose()


def test_matching_case_log_and_runbook_rank_above_unrelated_data(index: VectorIndex):
    passages = {
        "case-SIM-0001": "SIM-0001 CPU usage",
        "event-SIM-0001-1": "SIM-0001 CPU usage incident opened at 98 percent.",
        "guide-cpu": "CPU usage may rise during a scheduled workload.",
        "case-SIM-0002": "SIM-0002 service availability incident.",
        "guide-latency": "Investigate slow requests.",
    }
    assert index.search("sandbox", passages, "SIM-0001 CPU usage", 3) == [
        "case-SIM-0001",
        "event-SIM-0001-1",
        "guide-cpu",
    ]
    assert index.search("sandbox", passages, "CPU usage", 1, keys=["guide-cpu", "gone"]) == [
        "guide-cpu"
    ]
    assert index.search("sandbox", passages, "CPU", keys=[]) == []
    assert index.search("sandbox", passages, "unknown") == []
    assert index.search("sandbox", passages, "    ") == []


def test_changed_text_replaces_old_vectors_and_scopes_never_mix(index: VectorIndex):
    index.search("example", {"case": "disk usage"}, "disk")
    old = {"case": "disk usage", "event": "disk capacity"}
    assert index.search("local", old, "disk usage") == ["case", "event"]
    new = {"case": "latency spike", "guide": "disk usage"}
    assert index.search("local", new, "disk usage") == ["guide"]
    assert index.search("local", new, "latency spike") == ["case"]
    assert index.search("local", {}, "disk usage") == []
    assert index.search("example", {"case": "disk usage"}, "disk") == ["case"]
    with pytest.raises(ValueError):
        index.search("other", old, "disk")
    with pytest.raises(ValueError):
        index.search("local", old, "disk", limit=0)


def test_repeated_queries_embed_unchanged_passages_once(index: VectorIndex, monkeypatch):
    batches = []
    embed = vector_index._embed

    def record(texts):
        batches.append(texts)
        return embed(texts)

    monkeypatch.setattr(vector_index, "_embed", record)
    docs = {"b": "CPU spike", "a": "CPU spike"}
    assert index.search("local", docs, "CPU") == ["a", "b"]
    assert index.search("local", dict(reversed(docs.items())), "spike") == ["a", "b"]
    assert batches.count(["CPU spike", "CPU spike"]) == 1
    assert sum(batch.count("CPU spike") for batch in batches) == 2


def test_migration_keeps_derived_data_separate_from_incident_state(index: VectorIndex, url: sa.URL):
    docs = {"case": "error rate", "event": "high error rate"}
    assert index.search("sandbox", docs, "error rate", keys=["case"]) == ["case"]
    migrate(url)
    with index.engine.connect() as conn:
        assert conn.scalar(sa.text("SELECT snapshot FROM incident_state WHERE id = 1")) is None
        if index.engine.dialect.name == "sqlite":
            assert index.backend == "memory"
            assert "assistant_vectors" not in sa.inspect(conn).get_table_names()
            return
        assert index.backend == "pgvector"
        assert conn.scalar(sa.text("SELECT current_schema()")).startswith("cloudpulse_test_")
        columns = conn.execute(sa.text("SELECT * FROM assistant_vectors LIMIT 0")).keys()
        assert list(columns) == ["scope", "passage_id", "fingerprint", "embedding"]
        # Ranking a subset must still index all approved documents.
        assert conn.scalar(sa.text("SELECT count(*) FROM assistant_vectors")) == 2
        assert (
            conn.scalar(sa.text("SELECT public.vector_dims(embedding) FROM assistant_vectors"))
            == 1024
        )

    restarted = VectorIndex(index.engine)
    assert restarted.search("sandbox", {"case": "error rate"}, "error") == ["case"]
    with index.engine.connect() as conn:
        assert conn.scalars(sa.text("SELECT passage_id FROM assistant_vectors")).all() == ["case"]


def test_example_incident_returns_logs_and_relevant_runbook(index: VectorIndex):
    source = example()
    docs = {k: f"{p.title} {p.text}" for k, p in corpus(source, "example").items()}
    result = index.search("example", docs, "SIM-0001 service availability", limit=5)
    assert set(result) == {
        "case-SIM-0001",
        "event-SIM-0001-opened",
        "event-SIM-0001-acknowledged",
        "event-SIM-0001-resolved",
        "guide-availability",
    }


def test_concurrent_snapshots_with_reused_keys_return_their_own_ranking(index: VectorIndex):
    def rank(primary: str):
        secondary = "b" if primary == "a" else "a"
        docs = {primary: "CPU usage", secondary: "CPU usage above threshold"}
        assert index.search("local", docs, "CPU usage", 1) == [primary]

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(rank, ["a", "b", "a", "b", "a", "b"]))
