"""Incident state transitions with an explicit clock and no external I/O.

The caller serializes writes and persists State. Sandbox samples are arithmetic
only. They never flow through the host sampler or its metric history.
"""

from datetime import UTC, datetime, timedelta
from statistics import fmean
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas import Sample

type Source = Literal["local", "sandbox"]
type Metric = Literal["cpu", "memory", "latency", "error_rate", "availability", "disk"]
type Service = Literal["api-sandbox", "worker-sandbox", "db-sandbox"]
type Severity = Literal["warning", "critical"]
type Level = Literal["info", "warning", "error"]

STEP = timedelta(seconds=2)
MAX_LOCAL_GAP = timedelta(seconds=10)
MAX_INCIDENTS = 100
MAX_LOGS = 500

NAMES: dict[Metric, str] = {
    "cpu": "CPU usage",
    "memory": "Memory usage",
    "latency": "API latency",
    "error_rate": "API error rate",
    "availability": "Service availability",
    "disk": "Disk usage",
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Rule(Record, frozen=True):
    metric: Metric
    threshold: float = Field(strict=True, ge=0, le=5000)
    consecutive: int = Field(strict=True, ge=1, le=5)
    severity: Severity
    enabled: bool = Field(strict=True)

    @model_validator(mode="after")
    def threshold_range(self) -> Self:
        if self.metric == "availability":
            if self.threshold != 0:
                raise ValueError("An outage requires availability to be zero.")
        else:
            limit = 5000 if self.metric == "latency" else 100
            if not 1 <= self.threshold <= limit:
                raise ValueError(f"Use a threshold between 1 and {limit}.")
        return self


class RunRequest(Record, frozen=True):
    metric: Metric
    service: Service
    duration_seconds: Literal[15, 30, 60, 120]

    @field_validator("metric")
    @classmethod
    def sandbox_metric(cls, metric: Metric) -> Metric:
        if metric == "disk":
            raise ValueError("Disk usage is only available for the local host.")
        return metric

    @field_validator("duration_seconds", mode="before")
    @classmethod
    def whole_seconds(cls, value: object) -> int:
        if not isinstance(value, int):
            raise ValueError("Choose a duration in whole seconds.")
        return value


class Run(Record):
    service: Service
    metric: Metric
    started_at: AwareDatetime
    ends_at: AwareDatetime


class Reading(Record):
    time: AwareDatetime
    service: Service
    cpu: float
    memory: float
    latency: float
    error_rate: float
    availability: float
    disk: None = None


class Incident(Record):
    id: str
    service: Service | Literal["local"]
    metric: Metric
    severity: Severity
    status: Literal["open", "acknowledged", "resolved"] = "open"
    started_at: AwareDatetime
    detected_at: AwareDatetime
    acknowledged_at: AwareDatetime | None = None
    resolved_at: AwareDatetime | None = None
    value: float
    threshold: float


class Log(Record):
    time: AwareDatetime
    service: Service | Literal["local"]
    level: Level
    message: str
    incident_id: str | None = None


class Report(Record):
    source: Source
    rules: list[Rule]
    run: Run | None
    last_run: Run | None = None
    readings: list[Reading]
    incidents: list[Incident]
    logs: list[Log]
    mttd_seconds: float | None
    mttr_seconds: float | None


class Streak(Record):
    started_at: AwareDatetime
    count: int = 0


class Partition(Record):
    rules: list[Rule]
    run: Run | None = None
    last_run: Run | None = None
    readings: list[Reading] = Field(default_factory=list)
    incidents: list[Incident] = Field(default_factory=list)
    logs: list[Log] = Field(default_factory=list)
    pending: dict[Metric, Streak] = Field(default_factory=dict)
    last_observed_at: AwareDatetime | None = None
    next_id: int = 1

    def log(
        self,
        time: datetime,
        service: Service | Literal["local"],
        level: Level,
        message: str,
        incident_id: str | None = None,
    ) -> None:
        row = Log(time=time, service=service, level=level, message=message, incident_id=incident_id)
        self.logs.insert(0, row)
        del self.logs[MAX_LOGS:]

    def active(self, metric: Metric) -> Incident | None:
        # One local host and at most one active sandbox service per partition.
        return next((i for i in self.incidents if i.metric == metric and not i.resolved_at), None)


class State(Record):
    local: Partition
    sandbox: Partition

    def partition(self, source: Source) -> Partition:
        if source == "sandbox":
            return self.sandbox
        if source == "local":
            return self.local
        raise ValueError("Choose the local host or sandbox.")


def new_state() -> State:
    def default(metric: Metric, threshold: float, severity: Severity = "warning") -> Rule:
        return Rule(
            metric=metric, threshold=threshold, severity=severity, enabled=True, consecutive=2
        )

    common = [
        default("cpu", 90),
        default("memory", 90),
        default("latency", 500),
        default("error_rate", 10, "critical"),
    ]
    return State(
        local=Partition(rules=[*common, default("disk", 90)]),
        sandbox=Partition(rules=[*common, default("availability", 0, "critical")]),
    )


def _utc(now: datetime) -> datetime:
    if now.utcoffset() is None:
        raise ValueError("Supply a timestamp with a time zone.")
    return now.astimezone(UTC)


def _resolve(part: Partition, item: Incident, now: datetime, reason: str) -> None:
    item.status = "resolved"
    item.resolved_at = max(item.acknowledged_at or item.detected_at, now)
    part.log(
        item.resolved_at, item.service, "info", f"{NAMES[item.metric]} resolved. {reason}", item.id
    )


def _evaluate(
    part: Partition,
    rule: Rule,
    value: float | None,
    service: Service | Literal["local"],
    now: datetime,
) -> None:
    metric = rule.metric
    if not rule.enabled or value is None:
        # Missing data breaks a streak but cannot demonstrate recovery.
        part.pending.pop(metric, None)
        return
    active = part.active(metric)
    breached = value == 0 if metric == "availability" else value >= rule.threshold
    if not breached:
        part.pending.pop(metric, None)
        if active:
            _resolve(part, active, now, "The latest reading is within the rule.")
        return
    if active:
        return

    streak = part.pending.setdefault(metric, Streak(started_at=now))
    streak.count += 1
    unit = " ms" if metric == "latency" else "%"
    if streak.count < rule.consecutive:
        part.log(
            now,
            service,
            "warning",
            f"{NAMES[metric]} at {value:g}{unit}. "
            f"Reading {streak.count} of {rule.consecutive} outside the limit.",
        )
        return

    del part.pending[metric]
    prefix = "LOC" if service == "local" else "SIM"
    item = Incident(
        id=f"{prefix}-{part.next_id:04d}",
        service=service,
        metric=metric,
        severity=rule.severity,
        started_at=streak.started_at,
        detected_at=now,
        value=value,
        threshold=rule.threshold,
    )
    part.next_id += 1
    part.incidents.insert(0, item)
    if len(part.incidents) > MAX_INCIDENTS:
        # A long-running incident must survive even if another rule fires repeatedly.
        oldest = next(i for i in reversed(part.incidents) if i.resolved_at)
        part.incidents.remove(oldest)
    part.log(
        now,
        service,
        "error" if rule.severity == "critical" else "warning",
        f"{NAMES[metric]} incident opened at {value:g}{unit} "
        f"after {streak.count} consecutive reading{'s' if streak.count != 1 else ''}.",
        item.id,
    )


def observe(state: State, sample: Sample) -> None:
    """Evaluate only committed observations from the local collector."""
    if sample.host != "local":
        raise ValueError("Only local host readings are supported.")
    part = state.local
    now = _utc(sample.time)
    if part.last_observed_at is not None:
        if now <= part.last_observed_at:
            return
        if now - part.last_observed_at >= MAX_LOCAL_GAP:
            part.pending.clear()
    part.last_observed_at = now
    for rule in part.rules:
        _evaluate(part, rule, getattr(sample, rule.metric), "local", now)


def _sandbox_reading(run: Run, now: datetime, *, recovered: bool = False) -> Reading:
    """Synthetic values only. Simulate a single signal on one predefined service."""
    phase = ((now - run.started_at) // STEP) % 4
    baseline = {"cpu": 23, "memory": 46, "latency": 75, "error_rate": 0, "availability": 100}
    if not recovered:
        values = {
            "cpu": (97, 99, 98, 96),
            "memory": (95, 97, 98, 96),
            "latency": (1200, 1480, 1320, 1510),
            "error_rate": (55, 65, 60, 70),
            "availability": (0, 0, 0, 0),
        }
        baseline[run.metric] = values[run.metric][phase]
    return Reading(time=now, service=run.service, **baseline)


def _finish(part: Partition, run: Run, now: datetime, reason: str) -> None:
    part.readings.append(_sandbox_reading(run, now, recovered=True))
    part.pending.clear()
    for item in part.incidents:
        if not item.resolved_at:
            _resolve(part, item, now, reason)
    part.log(now, run.service, "info", reason)
    part.last_run = run
    part.run = None


def tick(state: State, now: datetime) -> None:
    """Advance simulated time in fixed steps, including after a restart.

    The bounded run permits at most 60 fault samples. Expiry always occurs at
    the original deadline, even when the next poll arrives much later.
    """
    now = _utc(now)
    part = state.sandbox
    run = part.run
    if run is None:
        return
    rule = next(r for r in part.rules if r.metric == run.metric)
    when = run.started_at + len(part.readings) * STEP
    while when <= now and when < run.ends_at:
        sample = _sandbox_reading(run, when)
        part.readings.append(sample)
        _evaluate(part, rule, getattr(sample, rule.metric), run.service, when)
        when += STEP
    if now >= run.ends_at:
        _finish(part, run, run.ends_at, "Simulation expired. Baseline restored.")


def start(state: State, req: RunRequest, now: datetime) -> None:
    now = _utc(now)
    tick(state, now)
    part = state.sandbox
    if part.run:
        raise ValueError("A simulation is already running. Stop it before starting another.")
    part.readings.clear()
    part.pending.clear()
    part.run = Run(
        service=req.service,
        metric=req.metric,
        started_at=now,
        ends_at=now + timedelta(seconds=req.duration_seconds),
    )
    part.log(
        now,
        req.service,
        "info",
        f"{NAMES[req.metric]} simulation started for {req.duration_seconds} seconds.",
    )
    tick(state, now)


def stop(state: State, now: datetime) -> None:
    now = _utc(now)
    tick(state, now)
    part = state.sandbox
    if not part.run:
        raise ValueError("No simulation is running.")
    if now < part.run.started_at:
        raise ValueError("Stop time precedes the start of this simulation.")
    _finish(part, part.run, now, "Simulation stopped. Baseline restored.")


def configure(state: State, source: Source, rule: Rule, now: datetime) -> None:
    now = _utc(now)
    part = state.partition(source)
    if source == "sandbox":
        tick(state, now)
    for index, old in enumerate(part.rules):
        if rule.metric != old.metric:
            continue
        if old == rule:
            return
        part.pending.pop(rule.metric, None)
        part.rules[index] = rule
        active = part.active(rule.metric)
        if active and not rule.enabled:
            _resolve(part, active, now, "Alert rule disabled.")
        action = "updated" if rule.enabled else "disabled"
        message = f"{NAMES[rule.metric]} alert rule {action}."
        if rule.enabled:
            message += f" Threshold {rule.threshold:g}, consecutive readings {rule.consecutive}."
        if source == "local":
            part.log(now, "local", "info", message)
        elif part.run:
            part.log(now, part.run.service, "info", message)
        return
    raise ValueError("This metric is unavailable for the selected source.")


def acknowledge(state: State, source: Source, incident_id: str, now: datetime) -> None:
    now = _utc(now)
    part = state.partition(source)
    if source == "sandbox":
        tick(state, now)
    item = next((item for item in part.incidents if item.id == incident_id), None)
    if item is None:
        raise ValueError("Incident not found in this source.")
    if item.status != "open":
        raise ValueError("Only open incidents can be acknowledged.")
    if now < item.detected_at:
        raise ValueError("Acknowledgment time precedes detection.")
    item.acknowledged_at = now
    item.status = "acknowledged"
    part.log(now, item.service, "info", f"{NAMES[item.metric]} incident acknowledged.", item.id)


def view(state: State, source: Source, now: datetime) -> Report:
    """Return a detached snapshot. The caller persists ticks separately."""
    now = _utc(now)
    part = state.partition(source)
    if part.run and now >= min(part.run.ends_at, part.run.started_at + len(part.readings) * STEP):
        state = state.model_copy(deep=True)
        tick(state, now)
        part = state.partition(source)
    detect = [(item.detected_at - item.started_at).total_seconds() for item in part.incidents]
    resolve = [
        (item.resolved_at - item.detected_at).total_seconds()
        for item in part.incidents
        if item.resolved_at
    ]
    return Report(
        source=source,
        rules=part.rules,
        run=part.run,
        last_run=part.last_run,
        readings=part.readings,
        incidents=part.incidents,
        logs=part.logs,
        mttd_seconds=fmean(detect) if detect else None,
        mttr_seconds=fmean(resolve) if resolve else None,
    ).model_copy(deep=True)
