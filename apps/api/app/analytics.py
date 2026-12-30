"""Read-only, UTC performance and incident analysis for one selected source."""

import csv
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from io import StringIO
from math import cos, pi, sin
from typing import Literal

import sqlalchemy as sa
from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.analytics_forecast import Projection, Resource, project
from app.incident_engine import MAX_INCIDENTS, State
from app.storage import Store, samples

type Source = Literal["example", "local"]
EXAMPLE_SERVICES = ("api-gateway", "worker", "storefront")
EXAMPLE_START = date(2026, 1, 1)
EXAMPLE_END = date(2026, 3, 31)
DAY = timedelta(days=1)
MIN_HOURS = 18


class Stats(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    samples: int
    requests: int
    rated_requests: int
    cpu: float | None
    memory: float | None
    disk: float | None
    latency: float | None
    error_rate: float | None
    success_rate: float | None
    incidents: int
    resolved: int
    mttd_seconds: float | None
    mttr_seconds: float | None


class Daily(Stats):
    date: date
    partial: bool


class Service(Stats):
    service: str


class Report(BaseModel):
    source: Source
    service: str
    start: date
    end: date
    available_start: date
    available_end: date
    services: list[str]
    generated_at: AwareDatetime
    incidents_limited: bool
    summary: Stats
    daily: list[Daily]
    by_service: list[Service]
    forecast: Projection
    csv: str


class InvalidSelection(ValueError):
    """A well-formed query selected a service or date unavailable in this source."""


@dataclass
class _Mean:
    total: float = 0
    count: int = 0

    def add(self, value: float | None, weight: int = 1) -> None:
        if value is not None:
            self.total += value * weight
            self.count += weight

    @property
    def mean(self) -> float | None:
        return round(self.total / self.count, 4) if self.count else None


@dataclass
class _Totals:
    samples: int = 0
    requests: int = 0
    cpu: _Mean = field(default_factory=_Mean)
    memory: _Mean = field(default_factory=_Mean)
    disk: _Mean = field(default_factory=_Mean)
    latency: _Mean = field(default_factory=_Mean)
    errors: _Mean = field(default_factory=_Mean)
    detection: _Mean = field(default_factory=_Mean)
    resolution: _Mean = field(default_factory=_Mean)
    hours: int = 0
    metric_hours: int = 0

    def observe(
        self,
        metric: Resource,
        *,
        samples: int,
        requests: int,
        cpu: float | None,
        memory: float | None,
        disk: float | None,
        latency: float | None,
        error_rate: float | None,
        cpu_count: int = 1,
        memory_count: int = 1,
        disk_count: int = 1,
        latency_count: int | None = None,
        rated_requests: int | None = None,
    ) -> None:
        self.samples += samples
        self.requests += requests
        self.cpu.add(cpu, cpu_count)
        self.memory.add(memory, memory_count)
        self.disk.add(disk, disk_count)
        self.latency.add(latency, requests if latency_count is None else latency_count)
        self.errors.add(error_rate, requests if rated_requests is None else rated_requests)
        self.hours += 1
        self.metric_hours += {"cpu": cpu, "memory": memory, "disk": disk}[metric] is not None

    def stats(self) -> Stats:
        rate = self.errors.mean
        return Stats(
            samples=self.samples,
            requests=self.requests,
            rated_requests=self.errors.count,
            cpu=self.cpu.mean,
            memory=self.memory.mean,
            disk=self.disk.mean,
            latency=self.latency.mean,
            error_rate=rate,
            success_rate=round(100 - rate, 4) if rate is not None else None,
            incidents=self.detection.count,
            resolved=self.resolution.count,
            mttd_seconds=self.detection.mean,
            mttr_seconds=self.resolution.mean,
        )


def _local_hours(store: Store, start: datetime, stop: datetime) -> Iterator[tuple[date, dict]]:
    """Aggregate all readings at the database, without the dashboard's 360-row downsampling."""
    c = samples.c
    if store.backend == "postgresql":
        hour = sa.func.date_trunc("hour", sa.func.timezone("UTC", c.time))
    else:
        hour = sa.func.strftime("%Y-%m-%d %H", c.time)

    def weights(column):
        return sa.func.sum(sa.case((column.is_not(None), c.requests), else_=0))

    def weighted_mean(column):
        return sa.func.sum(column * c.requests) / sa.func.nullif(weights(column), 0)

    query = (
        sa.select(
            hour.label("hour"),
            sa.func.count().label("samples"),
            sa.func.sum(c.requests).label("requests"),
            sa.func.avg(c.cpu).label("cpu"),
            sa.func.avg(c.memory).label("memory"),
            sa.func.avg(c.disk).label("disk"),
            sa.func.count(c.cpu).label("cpu_count"),
            sa.func.count(c.memory).label("memory_count"),
            sa.func.count(c.disk).label("disk_count"),
            weighted_mean(c.latency).label("latency"),
            weighted_mean(c.error_rate).label("error_rate"),
            weights(c.latency).label("latency_count"),
            weights(c.error_rate).label("rated_requests"),
        )
        .where(c.host == "local", c.source == "local", c.time >= start, c.time < stop)
        .group_by(hour)
        .order_by(hour)
    )
    with store.engine.connect() as connection:
        for row in connection.execute(query).mappings():
            fields = dict(row)
            # PostgreSQL SUM(bigint) yields Decimal. Keep request weights integral
            # before combining them with floating point latency and error rates.
            for key in ("requests", "latency_count", "rated_requests"):
                fields[key] = int(fields[key])
            bucket = fields.pop("hour")
            yield date.fromisoformat(str(bucket)[:10]), fields


def _example(day: date, service: str, metric: Resource, groups: tuple[_Totals, ...]) -> None:
    """A fixed hourly simulation. Filtering dates or services never changes the observations."""
    d = (day - EXAMPLE_START).days
    s = EXAMPLE_SERVICES.index(service)
    weekday = 1 if day.weekday() < 5 else 0
    events = int((d + s * 2) % (4 + s) == 0) + 2 * int((d + s * 7) % 23 == 0)
    for n in range(events):
        for group in groups:
            group.detection.add(8 + (d * 43 + s * 3 + n * 7) % 57)
            group.resolution.add(110 + (d * 53 + s * 19 + n * 367) % 1450)
    for hour in range(24):
        peak = 1 if hour in range(12, 12 + events) else 0
        cycle = -cos(2 * pi * (hour + 2 * s) / 24)
        noise = sin(1.7 * d + 0.4 * hour + s)
        demand = 1.5 * cycle + 0.5 * noise + weekday + 0.009 * d + sin(d / 4 + s)
        requests = round((1000, 350, 1800)[s] * (1.1 + 0.18 * demand))
        errors = round(requests * (0.0012 + 0.0003 * demand + 0.13 * peak))
        for group in groups:
            group.observe(
                metric,
                samples=1,
                requests=requests,
                cpu=(35, 44, 29)[s] + 4 * demand + 0.1 * d + 18 * peak,
                memory=(48, 58, 53)[s] + 2 * demand + 0.08 * d + 9 * peak,
                disk=(26, 42, 37)[s] + 0.2 * d + sin(d / 3 + s),
                latency=(65, 145, 90)[s] + 12 * demand + 560 * peak,
                error_rate=100 * errors / requests,
            )


def _export(source: Source, service: str, daily: list[Daily]) -> str:
    # Cells contain only allowlisted identifiers, ISO dates, booleans and bounded numeric data.
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["source", "service", "date", "partial", *Stats.model_fields])
    for row in daily:
        values = row.model_dump()
        writer.writerow(
            [source, service, row.date, row.partial, *(values[k] for k in Stats.model_fields)]
        )
    return stream.getvalue()


def report(
    store: Store,
    *,
    source: Source = "example",
    service: str = "all",
    start: date | None = None,
    end: date | None = None,
    metric: Resource = "cpu",
    now: datetime | None = None,
) -> Report:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    local = source == "local"
    available_end = now.date() if local else EXAMPLE_END
    available_start = available_end - 6 * DAY if local else EXAMPLE_START
    end = end or available_end
    if not available_start <= end <= available_end:
        raise InvalidSelection("Choose an end date inside the available dates.")
    start = start or max(available_start, end - 29 * DAY)
    choices = ["local"] if local else list(EXAMPLE_SERVICES)
    if service != "all" and service not in choices:
        raise InvalidSelection("Choose a service in the selected source.")
    if not available_start <= start <= end <= available_end:
        raise InvalidSelection("Choose an increasing date range inside the available dates.")

    days = {start + n * DAY: _Totals() for n in range((end - start).days + 1)}
    services = {name: _Totals() for name in choices if service in ("all", name)}
    summary = _Totals()
    limited = False
    if local:
        first = datetime.combine(start, time.min, UTC)
        stop = min(datetime.combine(end + DAY, time.min, UTC), now + timedelta(microseconds=1))
        for day, fields in _local_hours(store, first, stop):
            for group in (summary, services["local"], days[day]):
                group.observe(metric, **fields)
        raw = store.incident_snapshot()
        partition = State.model_validate_json(raw).local if raw is not None else None
        if partition:
            limited = partition.next_id > MAX_INCIDENTS + 1
            for event in partition.incidents:
                if event.service != "local" or not first <= event.detected_at < stop:
                    continue
                day = event.detected_at.astimezone(UTC).date()
                for group in (summary, services["local"], days[day]):
                    group.detection.add((event.detected_at - event.started_at).total_seconds())
                    if event.resolved_at and event.resolved_at < stop:
                        group.resolution.add(
                            (event.resolved_at - event.detected_at).total_seconds()
                        )
    else:
        for name, totals in services.items():
            for day, bucket in days.items():
                _example(day, name, metric, (summary, totals, bucket))

    today = local and end == now.date()
    daily = [
        Daily(
            date=day,
            partial=bucket.hours < MIN_HOURS or (today and day == end),
            **bucket.stats().model_dump(),
        )
        for day, bucket in days.items()
    ]
    series = [
        (day, getattr(bucket, metric).mean if bucket.metric_hours >= MIN_HOURS else None)
        for day, bucket in days.items()
    ]
    return Report(
        source=source,
        service=service,
        start=start,
        end=end,
        available_start=available_start,
        available_end=available_end,
        services=choices,
        generated_at=now,
        incidents_limited=limited,
        summary=summary.stats(),
        daily=daily,
        by_service=[Service(service=k, **v.stats().model_dump()) for k, v in services.items()],
        forecast=project(metric, series, end, skip_today=today),
        csv=_export(source, service, daily),
    )
