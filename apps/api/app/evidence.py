"""Build cited report candidates from typed incident fields and approved source text."""

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from app import incident_engine as engine
from app.incident_engine import NAMES, Incident, Metric, Partition
from app.runbooks import RUNBOOKS

type Scope = Literal["local", "sandbox", "example"]
type Section = Literal["timeline", "impact", "hypothesis", "check"]


class Passage(BaseModel):
    id: str
    kind: Literal["incident", "log", "guide"]
    title: str
    text: str
    time: AwareDatetime | None = None
    incident_id: str | None = None
    metric: Metric


class Claim(BaseModel):
    section: Section
    text: str
    sources: list[str] = Field(min_length=1)


def example() -> Partition:
    """Replay one fixed example without touching either monitored partition."""
    state = engine.new_state()
    start = datetime(2026, 1, 15, 9, tzinfo=UTC)
    run = engine.RunRequest(metric="availability", service="worker-sandbox", duration_seconds=15)
    engine.start(state, run, start)
    engine.acknowledge(state, "sandbox", "SIM-0001", start + timedelta(seconds=6))
    engine.tick(state, start + timedelta(seconds=15))
    return state.sandbox


def _approved(item: Incident, scope: Scope) -> bool:
    """Only accept incidents the engine could have produced in this partition."""
    local = scope == "local"
    prefix = "LOC" if local else "SIM"
    if not re.fullmatch(rf"{prefix}-[0-9]{{4,20}}", item.id):
        return False
    number = int(item.id[4:])
    if not number or item.id != f"{prefix}-{number:04d}":
        return False
    if local:
        if item.service != "local" or item.metric == "availability":
            return False
    elif item.service == "local" or item.metric == "disk":
        return False
    if item.started_at > item.detected_at:
        return False
    if item.acknowledged_at and item.acknowledged_at < item.detected_at:
        return False
    if item.resolved_at and item.resolved_at < (item.acknowledged_at or item.detected_at):
        return False
    status = "resolved" if item.resolved_at else "acknowledged" if item.acknowledged_at else "open"
    if item.status != status:
        return False
    if item.metric == "availability":
        return item.threshold == item.value == 0
    if item.metric == "latency":
        return 1 <= item.threshold <= 5000 and item.value >= item.threshold
    return 1 <= item.threshold <= item.value <= 100


def _guide(metric: Metric) -> Passage:
    book = RUNBOOKS[metric]
    return Passage(
        id=f"guide-{metric}",
        kind="guide",
        title=f"{NAMES[metric]} runbook",
        text=" ".join((f"{NAMES[metric]} in a real workload.", *book.hypotheses, *book.checks)),
        metric=metric,
    )


def _amount(item: Incident, value: float) -> str:
    unit = " ms" if item.metric == "latency" else "%"
    return f"{value:g}{unit}"


def _case(item: Incident, scope: Scope) -> Passage:
    source = {
        "local": "Local host",
        "sandbox": f"Simulation on {item.service}",
        "example": f"Example simulation on {item.service}",
    }
    text = (
        f"{source[scope]}. {item.id} is {item.status}. "
        f"{NAMES[item.metric]} was {_amount(item, item.value)} at detection. "
        f"Threshold {_amount(item, item.threshold)}. Severity {item.severity}. "
        f"First breach {item.started_at.isoformat()}. Detected {item.detected_at.isoformat()}."
    )
    if item.acknowledged_at:
        text += f" Acknowledged {item.acknowledged_at.isoformat()}."
    if item.resolved_at:
        text += f" Resolved {item.resolved_at.isoformat()}."
    return Passage(
        id=f"case-{item.id}",
        kind="incident",
        title=f"{item.id} · {NAMES[item.metric]}",
        text=text,
        time=item.detected_at,
        incident_id=item.id,
        metric=item.metric,
    )


def _resolutions(item: Incident) -> dict[str, str]:
    """Map exact engine messages to what can safely be inferred from each."""
    reasons = {
        "Alert rule disabled.": "The rule was disabled. Recovery is unconfirmed.",
        "The latest reading is within the rule.": "The latest reading was within the rule.",
    }
    if item.service != "local":
        reasons["Simulation expired. Baseline restored."] = (
            "The simulation expired and restored the baseline."
        )
        reasons["Simulation stopped. Baseline restored."] = (
            "The simulation stopped and restored the baseline."
        )
    return {f"{NAMES[item.metric]} resolved. {k}": v for k, v in reasons.items()}


def _events(item: Incident) -> list[tuple[str, datetime, str, list[str]]]:
    """Reconstruct allowed log strings, independent of current rule edits."""
    name = NAMES[item.metric]
    opening = f"{name} incident opened at {_amount(item, item.value)} after "
    gap = item.detected_at - item.started_at
    messages = []
    for count in range(1, 6):
        if item.service == "local":
            possible = (
                gap == timedelta()
                if count == 1
                else timedelta() < gap < engine.MAX_LOCAL_GAP * (count - 1)
            )
        else:
            possible = gap == engine.STEP * (count - 1)
        if possible:
            messages.append(f"{opening}{count} consecutive reading{'s' if count != 1 else ''}.")
    level = "error" if item.severity == "critical" else "warning"
    events = [("opened", item.detected_at, level, messages)]
    if item.acknowledged_at:
        events.append(
            ("acknowledged", item.acknowledged_at, "info", [f"{name} incident acknowledged."])
        )
    if item.resolved_at:
        events.append(("resolved", item.resolved_at, "info", list(_resolutions(item))))
    return events


def corpus(part: Partition, scope: Scope) -> dict[str, Passage]:
    """Never index raw log text. Only an unambiguous match admits a generated event."""
    passages = {f"guide-{metric}": _guide(metric) for metric in RUNBOOKS}
    ids = Counter(item.id for item in part.incidents)
    logs = {
        (row.incident_id, row.service, row.time, row.level, row.message)
        for row in part.logs
        if row.incident_id
    }
    for item in part.incidents:
        if ids[item.id] != 1 or not _approved(item, scope):
            continue
        case = _case(item, scope)
        passages[case.id] = case
        for event, when, level, options in _events(item):
            matched = [s for s in options if (item.id, item.service, when, level, s) in logs]
            if len(matched) != 1:
                continue
            key = f"event-{item.id}-{event}"
            passages[key] = Passage(
                id=key,
                kind="log",
                title=f"{item.id} · {event.capitalize()}",
                time=when,
                text=matched[0],
                incident_id=item.id,
                metric=item.metric,
            )
    return passages


def _at(time: datetime) -> str:
    return time.astimezone(UTC).strftime("%H:%M:%S UTC · ")


def duration_label(span: timedelta) -> str:
    seconds = span.total_seconds()
    return f"{seconds:.3f}".rstrip("0").rstrip(".") + (" second" if seconds == 1 else " seconds")


def claims(item: Incident, scope: Scope, passages: dict[str, Passage]) -> list[Claim]:
    """Fail closed without a case. Timeline facts survive expiry of individual log rows."""
    if not _approved(item, scope):
        return []
    case = _case(item, scope)
    if passages.get(case.id) != case:
        return []
    name = NAMES[item.metric]
    result = []
    events = {}
    for event, when, _, options in _events(item):
        key = f"event-{item.id}-{event}"
        source = passages.get(key)
        if (
            source
            and source.id == key
            and source.kind == "log"
            and source.incident_id == item.id
            and source.metric == item.metric
            and source.time == when
            and source.text in options
        ):
            events[event] = source

    def timeline(time: datetime, text: str, event: str = "") -> None:
        sources = [case.id]
        if event in events:
            sources.append(events[event].id)
        result.append(Claim(section="timeline", text=_at(time) + text, sources=sources))

    timeline(item.started_at, f"{name} first breached the rule on {item.service}.")
    delay = duration_label(item.detected_at - item.started_at)
    timeline(
        item.detected_at, f"CloudPulse opened a {item.severity} alert after {delay}.", "opened"
    )
    if item.acknowledged_at:
        timeline(item.acknowledged_at, "CloudPulse recorded an acknowledgment.", "acknowledged")
    if item.resolved_at:
        elapsed = duration_label(item.resolved_at - item.detected_at)
        reason = "The reason for closure is unknown."
        if "resolved" in events:
            reason = _resolutions(item)[events["resolved"].text]
        timeline(
            item.resolved_at, f"The incident closed {elapsed} after detection. {reason}", "resolved"
        )

    impact = f"{name} was {_amount(item, item.value)} at detection"
    if item.metric != "availability":
        impact += f" against a threshold of {_amount(item, item.threshold)}"
    if scope == "local":
        impact += ". This reading cannot establish how many users were affected."
    else:
        impact += ". This simulated reading cannot establish real user impact."
    result.append(Claim(section="impact", text=impact, sources=[case.id]))

    guide = _guide(item.metric)
    if passages.get(guide.id) == guide:
        book = RUNBOOKS[item.metric]
        for hypothesis in book.hypotheses:
            result.append(Claim(section="hypothesis", text=hypothesis, sources=[guide.id]))
        for check in book.checks:
            result.append(Claim(section="check", text=check, sources=[guide.id]))
    return result
