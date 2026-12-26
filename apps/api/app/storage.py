"""Store host measurements and the independent incident snapshot in separate tables."""

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values

from app.schemas import Sample

API_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = API_DIR.parents[1] / ".env"
RETENTION = timedelta(days=7)
MAX_POINTS = 360


def database_url() -> sa.URL:
    """Use an explicit local PostgreSQL opt-in. Never silently change databases."""
    settings = {**dotenv_values(ENV_FILE, interpolate=False), **os.environ}
    backend = settings.get("CLOUDPULSE_DB", "sqlite")
    if backend == "sqlite":
        directory = API_DIR / ".data"
        directory.mkdir(exist_ok=True, mode=0o700)
        return sa.URL.create("sqlite", database=str(directory / "metrics.sqlite3"))
    if backend != "postgres":
        raise ValueError("CLOUDPULSE_DB must be sqlite or postgres")
    password = settings.get("POSTGRES_PASSWORD")
    if not password:
        raise ValueError("Set POSTGRES_PASSWORD in the root .env to use PostgreSQL")
    return sa.URL.create(
        "postgresql+psycopg",
        host="127.0.0.1",
        port=int(settings.get("POSTGRES_PORT") or 5432),
        username=settings.get("POSTGRES_USER") or "cloudpulse_owner",
        database=settings.get("POSTGRES_DB") or "cloudpulse",
        password=password,
        query={"connect_timeout": "5"},
    )


def migrate(url: str | sa.URL | None = None) -> None:
    """Apply all revisions to a file or server, e.g. a test's temporary database."""
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["url"] = url
    command.upgrade(config, "head")


metadata = sa.MetaData()
# Physical column names document units. Keys match the validated Sample fields.
samples = sa.Table(
    "metric_samples",
    metadata,
    sa.Column("host", sa.String(128), primary_key=True),
    sa.Column("time", sa.DateTime(timezone=True), primary_key=True),
    sa.Column("source", sa.String(16), nullable=False),
    sa.Column("cpu_percent", sa.Double, key="cpu"),
    sa.Column("memory_percent", sa.Double, key="memory"),
    sa.Column("memory_used_bytes", sa.BigInteger),
    sa.Column("memory_total_bytes", sa.BigInteger),
    sa.Column("disk_percent", sa.Double, key="disk"),
    sa.Column("disk_used_bytes", sa.BigInteger),
    sa.Column("disk_total_bytes", sa.BigInteger),
    sa.Column("inbound_mbps", sa.Double, key="inbound"),
    sa.Column("outbound_mbps", sa.Double, key="outbound"),
    sa.Column("uptime_seconds", sa.BigInteger),
    sa.Column("latency_ms", sa.Double, key="latency"),
    sa.Column("error_rate_percent", sa.Double, key="error_rate"),
    sa.Column("requests", sa.BigInteger, nullable=False),
    sa.CheckConstraint("length(host) BETWEEN 1 AND 128", name="valid_host_length"),
    sa.CheckConstraint("source = 'local'", name="local_source"),
    sa.CheckConstraint("cpu_percent BETWEEN 0 AND 100", name="valid_cpu"),
    sa.CheckConstraint("memory_percent BETWEEN 0 AND 100", name="valid_memory"),
    sa.CheckConstraint("disk_percent BETWEEN 0 AND 100", name="valid_disk"),
    sa.CheckConstraint("error_rate_percent BETWEEN 0 AND 100", name="valid_error_rate"),
    sa.CheckConstraint(
        "memory_used_bytes >= 0 AND memory_total_bytes >= 0 "
        "AND memory_used_bytes <= memory_total_bytes",
        name="valid_memory_bytes",
    ),
    sa.CheckConstraint(
        "disk_used_bytes >= 0 AND disk_total_bytes >= 0 AND disk_used_bytes <= disk_total_bytes",
        name="valid_disk_bytes",
    ),
    sa.CheckConstraint("inbound_mbps >= 0 AND outbound_mbps >= 0", name="valid_traffic"),
    sa.CheckConstraint("requests >= 0 AND latency_ms >= 0", name="valid_api"),
    sa.CheckConstraint("uptime_seconds >= 0", name="valid_uptime"),
    sa.Index("ix_metric_samples_time", "time"),
)


# Keep the bounded JSON document as text so Pydantic can validate the original
# ISO timestamps and types directly after a restart.
incident_state = sa.Table(
    "incident_state",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
    sa.Column("snapshot", sa.Text, nullable=True),
    sa.CheckConstraint("id = 1", name="single_incident_state"),
)


class Store:
    """One connection pool per API process. Each operation gets its own connection."""

    def __init__(self, url: str | sa.URL | None = None):
        self.engine = sa.create_engine(url or database_url(), pool_pre_ping=True)
        self.backend = self.engine.dialect.name

    def save(self, sample: Sample) -> None:
        with self.engine.begin() as connection:
            connection.execute(samples.insert(), sample.model_dump())
            # Anchor retention to the newest observation even if a reading arrives late.
            newest = connection.execute(sa.select(sa.func.max(samples.c.time))).scalar_one()
            if newest.tzinfo is not None:
                newest = newest.astimezone(UTC)
            connection.execute(samples.delete().where(samples.c.time < newest - RETENTION))

    def history(
        self, host: str, start: datetime, end: datetime, limit: int = MAX_POINTS
    ) -> list[Sample]:
        """Read a closed interval in chronological order, with no fabricated observations."""
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError("History bounds require UTC offsets")
        if start > end or limit < 1:
            raise ValueError("Invalid time range or limit")
        columns = samples.c
        filtered = sa.and_(
            columns.host == host,
            columns.time.between(start.astimezone(UTC), end.astimezone(UTC)),
        )
        readings = sa.select(*(column.label(column.key) for column in columns))
        if limit == 1:
            query = readings.where(filtered).order_by(columns.time.desc()).limit(1)
        else:
            # Split only timestamps into equal-sized groups. Keep the first and last
            # sample plus one observed row per interior group. No averaged server states.
            groups = (
                sa.select(
                    columns.time,
                    sa.func.ntile(min(limit, MAX_POINTS))
                    .over(order_by=columns.time)
                    .label("bucket"),
                )
                .where(filtered)
                .subquery()
            )
            selected_times = sa.select(
                sa.case(
                    (groups.c.bucket == 1, sa.func.min(groups.c.time)),
                    else_=sa.func.max(groups.c.time),
                )
            ).group_by(groups.c.bucket)
            query = readings.where(columns.host == host, columns.time.in_(selected_times)).order_by(
                columns.time
            )

        return self._read_samples(query)

    def recent(self, host: str, start: datetime, end: datetime, limit: int) -> list[Sample]:
        """Read a contiguous tail for model fitting, without chart downsampling."""
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError("History bounds require UTC offsets")
        if start > end or limit < 1:
            raise ValueError("Invalid time range or limit")
        columns = samples.c
        query = (
            sa.select(*(column.label(column.key) for column in columns))
            .where(
                columns.host == host,
                columns.time.between(start.astimezone(UTC), end.astimezone(UTC)),
            )
            .order_by(columns.time.desc())
            .limit(limit)
        )
        return self._read_samples(query)[::-1]

    def incident_snapshot(self) -> str | None:
        with self.engine.connect() as connection:
            query = sa.select(incident_state.c.snapshot).where(incident_state.c.id == 1)
            return connection.execute(query).scalar_one()

    def _read_samples(self, query: sa.Select) -> list[Sample]:
        with self.engine.connect() as connection:
            result = []
            for row in connection.execute(query).mappings():
                timestamp = row["time"]
                # SQLite serializes UTC without an offset. PostgreSQL keeps it aware.
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=UTC)
                result.append(Sample.model_validate({**row, "time": timestamp}))
            return result

    def update_incidents[T](self, change: Callable[[str | None], tuple[str, T]]) -> T:
        """Return a result only after committing its corresponding state."""
        with self.engine.begin() as connection:
            row = self._incident_row(connection)
            snapshot, result = change(row)
            if row != snapshot:
                connection.execute(
                    incident_state.update()
                    .where(incident_state.c.id == 1)
                    .values(snapshot=snapshot)
                )
        return result

    @staticmethod
    def _incident_row(connection: sa.Connection) -> str | None:
        # PostgreSQL locks the singleton. SQLite relies on the service lock
        # in the single API worker that also owns sampling.
        query = sa.select(incident_state.c.snapshot).where(incident_state.c.id == 1)
        return connection.execute(query.with_for_update()).scalar_one()

    def close(self) -> None:
        self.engine.dispose()
