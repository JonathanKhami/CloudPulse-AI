"""Isolate notifications and provision disposable SQL stores for integration tests."""

import os
from collections.abc import Iterator
from pathlib import Path
from secrets import token_hex

import pytest
import sqlalchemy as sa

from app import notifications
from app.storage import database_url


@pytest.fixture(autouse=True)
def isolated_outbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notifications, "OUTBOX", tmp_path / "outbox")
    monkeypatch.delenv("CLOUDPULSE_SMTP_PORT", raising=False)


BACKENDS = ["sqlite"]
if os.getenv("CLOUDPULSE_TEST_POSTGRES") == "1":
    BACKENDS.append("postgres")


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
