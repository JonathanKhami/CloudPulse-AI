"""Estimate when the local disk may cross a configured usage threshold."""

from datetime import UTC, datetime, timedelta
from statistics import fmean, median
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas import Sample

type Status = Literal["insufficient", "uncertain", "stable", "forecast", "reached"]
type Observation = tuple[float, float]  # days relative to last reading, disk percentage

MIN_HOURS = 24
MAX_GAP = timedelta(hours=3)
MAX_AGE = timedelta(seconds=15)
DAY = timedelta(days=1)


class Forecast(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    status: Status
    reason: str
    threshold: float = Field(ge=1, le=100)
    current: float | None
    daily_change: float | None
    estimated_at: AwareDatetime | None
    validated_error: float | None
    observed_hours: float
    points: int


def _recent(history: list[Sample], now: datetime) -> list[Observation]:
    """Keep the most recent continuous history on a single disk capacity."""
    rows = {s.time: s for s in history if s.host == "local" and now - 7 * DAY <= s.time <= now}
    if not rows:
        return []
    latest = max(rows)
    if now - latest >= MAX_AGE or rows[latest].disk is None:
        return []
    capacity = None
    previous = latest
    points = []
    for timestamp in sorted(rows, reverse=True):
        sample = rows[timestamp]
        if sample.disk_total_bytes is not None:
            if capacity is not None and sample.disk_total_bytes != capacity:
                break
            capacity = sample.disk_total_bytes
        if sample.disk is None:
            continue
        if previous - timestamp > MAX_GAP:
            break
        points.append(((timestamp - latest) / DAY, sample.disk))
        previous = timestamp
    return points[::-1]


def _hourly(points: list[Observation]) -> list[Observation]:
    """Weight each observed hour once. Never fill missing hours."""
    buckets: dict[int, list[Observation]] = {}
    for x, y in points:
        buckets.setdefault(int(-x * 24), []).append((x, y))
    return [
        (median(x for x, _ in bucket), median(y for _, y in bucket)) for bucket in buckets.values()
    ]


def _line(points: list[Observation]) -> tuple[float, float]:
    """Theil–Sen slope and median intercept. At most 169 hourly points."""
    rate = median(
        (y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points) for x2, y2 in points[i + 1 :]
    )
    return rate, median(y - rate * x for x, y in points)


def forecast(history: list[Sample], threshold: float, *, now: datetime | None = None) -> Forecast:
    """Check a chronological holdout before projecting from the last reading."""
    if not 1 <= threshold <= 100:
        raise ValueError("The disk threshold must be between 1% and 100%.")
    now = now or datetime.now(UTC)
    if now.utcoffset() is None:
        raise ValueError("The forecast clock must include a UTC offset.")
    now = now.astimezone(UTC)
    points = _recent(history, now)
    current = points[-1][1] if points else None
    days = -points[0][0] if points else 0
    hourly = _hourly(points)
    rate = error = None

    def result(status: Status, reason: str, estimate: datetime | None = None) -> Forecast:
        return Forecast(
            status=status,
            reason=reason,
            threshold=threshold,
            current=current,
            observed_hours=round(days * 24, 2),
            points=len(hourly),
            daily_change=round(rate, 4) if rate is not None else None,
            validated_error=round(error, 4) if error is not None else None,
            estimated_at=estimate,
        )

    if current is None:
        return result("insufficient", "Waiting for a fresh disk reading.")
    if current >= threshold:
        return result("reached", "Disk usage is already at or above the configured threshold.")
    if days < 1 or len(hourly) < MIN_HOURS:
        return result(
            "insufficient",
            "Collect at least 24 hours of disk readings with no gaps over three hours.",
        )

    split = 3 * len(hourly) // 4
    early, late = hourly[:split], hourly[split:]
    early_rate, intercept = _line(early)
    error = fmean(abs(y - (intercept + early_rate * x)) for x, y in late)
    rate, fitted = _line(hourly)
    movement = rate * days

    # Disk counters resolve to tenths of a percentage point. Reject large errors
    # even if a fast apparent rise would otherwise mask their relative size.
    tolerance = min(0.5, max(0.15, abs(movement) * 0.1))
    if error > tolerance or abs(fitted - current) > tolerance:
        return result("uncertain", "Recent readings differ too much from the earlier trend.")
    if movement < 0.3:
        return result("stable", "Disk usage is falling or has too little sustained growth.")

    late_rate, _ = _line(late)
    if abs(early_rate - rate) > 0.35 * rate or abs(late_rate - rate) > 0.5 * rate:
        return result("uncertain", "The growth rate changed across the observation window.")
    margin = threshold - current
    if margin <= max(0.1, 2 * error) + 1e-9:
        return result("uncertain", "The remaining margin is too small for a reliable date.")
    horizon = margin / rate
    if horizon > 2 * days:
        return result("uncertain", "The threshold is too far ahead for the available history.")

    latest = max(s.time for s in history if s.host == "local" and s.time <= now)
    estimate = latest + horizon * DAY
    if estimate <= now:
        return result("uncertain", "Waiting for another reading near the threshold.")
    return result(
        "forecast",
        "Estimated crossing if recent disk growth continues.",
        estimate,
    )
