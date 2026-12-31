"""A separate registry for enrolled agents and their server-timestamped readings."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

import sqlalchemy as sa
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas import Percent
from app.storage import MAX_POINTS, RETENTION, metadata

devices = sa.Table(
    "devices",
    metadata,
    sa.Column("id", sa.String(32), primary_key=True),
    sa.Column("name", sa.String(48), nullable=False),
    sa.Column("token_hash", sa.String(64), unique=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen", sa.DateTime(timezone=True)),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
)
sa.Index("uq_devices_lower_name", sa.func.lower(devices.c.name), unique=True)
readings = sa.Table(
    "device_readings",
    metadata,
    sa.Column(
        "device_id",
        sa.String(32),
        sa.ForeignKey("devices.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    sa.Column("time", sa.DateTime(timezone=True), primary_key=True),
    sa.Column("cpu", sa.Double, nullable=False),
    sa.Column("memory", sa.Double, nullable=False),
    sa.Column("disk", sa.Double, nullable=False),
    sa.CheckConstraint("cpu BETWEEN 0 AND 100", name="valid_device_cpu"),
    sa.CheckConstraint("memory BETWEEN 0 AND 100", name="valid_device_memory"),
    sa.CheckConstraint("disk BETWEEN 0 AND 100", name="valid_device_disk"),
    sa.Index("ix_device_readings_time", "time"),
)

MIN_INTERVAL = 5
FRESH = timedelta(seconds=30)
type Window = Literal["15m", "1h", "24h", "7d"]
WINDOWS = {
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "24h": timedelta(days=1),
    "7d": RETENTION,
}


class Enrollment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}$")


class Measurements(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cpu: Percent
    memory: Percent
    disk: Percent


class Reading(Measurements):
    time: AwareDatetime


class Device(BaseModel):
    id: str
    name: str
    created_at: AwareDatetime
    last_seen: AwareDatetime | None
    revoked_at: AwareDatetime | None
    status: Literal["pending", "online", "offline", "revoked"]
    latest: Reading | None


class Registry(BaseModel):
    devices: list[Device]


class Issued(BaseModel):
    device: Device
    token: str = Field(repr=False)


class History(BaseModel):
    device: Device
    window: Window
    samples: list[Reading]


class NameTaken(Exception):
    pass


class Throttled(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime) -> datetime:
    # SQLite stores UTC without an offset. PostgreSQL preserves time zones.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _digest(token: str) -> str:
    # This credential has 256 random bits, never a user-selected password.
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def enroll(engine: sa.Engine, registration: Enrollment) -> Issued:
    token = "cpd_" + secrets.token_urlsafe(32)
    device = Device(
        id=secrets.token_hex(16),
        name=registration.name,
        status="pending",
        created_at=now(),
        last_seen=None,
        revoked_at=None,
        latest=None,
    )
    try:
        with engine.begin() as connection:
            connection.execute(
                devices.insert().values(
                    id=device.id,
                    name=device.name,
                    created_at=device.created_at,
                    token_hash=_digest(token),
                )
            )
    except sa.exc.IntegrityError:
        raise NameTaken from None
    return Issued(device=device, token=token)


def ingest(engine: sa.Engine, token: str, payload: Measurements) -> Reading | None:
    """Bind identity exclusively to the bearer credential. None means unauthorized."""
    received = now()
    authorized = sa.and_(devices.c.token_hash == _digest(token), devices.c.revoked_at.is_(None))
    with engine.begin() as connection:
        # Authentication, revocation and the rate limit share a single conditional write.
        updated = connection.execute(
            devices.update()
            .where(
                authorized,
                sa.or_(
                    devices.c.last_seen.is_(None),
                    devices.c.last_seen <= received - timedelta(seconds=MIN_INTERVAL),
                ),
            )
            .values(last_seen=received)
            .returning(devices.c.id)
        ).scalar_one_or_none()
        if updated is None:
            if connection.scalar(sa.select(devices.c.id).where(authorized)) is not None:
                raise Throttled
            return None
        reading = Reading(time=received, **payload.model_dump())
        connection.execute(readings.insert().values(device_id=updated, **reading.model_dump()))
        connection.execute(readings.delete().where(readings.c.time < received - RETENTION))
        return reading


def _registry(
    connection: sa.Connection, at: datetime, device_id: str | None = None
) -> list[Device]:
    d = devices.c
    r = readings.c
    # The last-seen pointer and the corresponding observation commit together.
    query = (
        sa.select(d.id, d.name, d.created_at, d.last_seen, d.revoked_at, r.cpu, r.memory, r.disk)
        .select_from(
            devices.outerjoin(readings, sa.and_(d.id == r.device_id, d.last_seen == r.time))
        )
        .order_by(sa.func.lower(d.name))
    )
    if device_id is not None:
        query = query.where(d.id == device_id)
    result = []
    for row in connection.execute(query).mappings():
        seen = _utc(row.last_seen) if row.last_seen else None
        revoked = _utc(row.revoked_at) if row.revoked_at else None
        status = "offline"
        if revoked:
            status = "revoked"
        elif seen is None:
            status = "pending"
        elif timedelta(0) <= at - seen <= FRESH:
            status = "online"
        latest = None
        if seen and at - RETENTION <= seen <= at and row.cpu is not None:
            latest = Reading(time=seen, cpu=row.cpu, memory=row.memory, disk=row.disk)
        result.append(
            Device(
                id=row.id,
                name=row.name,
                created_at=_utc(row.created_at),
                last_seen=seen,
                revoked_at=revoked,
                status=status,
                latest=latest,
            )
        )
    return result


def registry(engine: sa.Engine) -> Registry:
    with engine.connect() as connection:
        return Registry(devices=_registry(connection, now()))


def revoke(engine: sa.Engine, device_id: str) -> Device | None:
    at = now()
    with engine.begin() as connection:
        connection.execute(
            devices.update()
            .where(devices.c.id == device_id, devices.c.revoked_at.is_(None))
            .values(revoked_at=at, token_hash=None)
        )
        rows = _registry(connection, at, device_id)
        return rows[0] if rows else None


def history(engine: sa.Engine, device_id: str, window: Window) -> History | None:
    at = now()
    with engine.connect() as connection:
        rows = _registry(connection, at, device_id)
        if not rows:
            return None
        columns = readings.c
        # Keep both endpoints and a real sample from each intervening bucket.
        buckets = (
            sa.select(
                columns.time,
                sa.func.ntile(MAX_POINTS).over(order_by=columns.time).label("bucket"),
            )
            .where(columns.device_id == device_id, columns.time.between(at - WINDOWS[window], at))
            .subquery()
        )
        times = sa.select(
            sa.case(
                (buckets.c.bucket == 1, sa.func.min(buckets.c.time)),
                else_=sa.func.max(buckets.c.time),
            )
        ).group_by(buckets.c.bucket)
        q = (
            sa.select(columns.time, columns.cpu, columns.memory, columns.disk)
            .where(columns.device_id == device_id, columns.time.in_(times))
            .order_by(columns.time)
        )
        samples = [
            Reading(time=_utc(row.time), cpu=row.cpu, memory=row.memory, disk=row.disk)
            for row in connection.execute(q)
        ]
        return History(device=rows[0], window=window, samples=samples)
