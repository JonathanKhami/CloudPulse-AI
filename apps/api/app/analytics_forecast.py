"""Short, time-ordered forecasts of daily mean resource use."""

from datetime import date, timedelta
from statistics import fmean, linear_regression
from typing import Literal

from pydantic import BaseModel

type Resource = Literal["cpu", "memory", "disk"]
MIN_DAYS = 6
MAX_MAE = 8.0  # percentage points, an explicit product guardrail


class Prediction(BaseModel):
    date: date
    predicted: float


class Comparison(Prediction):
    actual: float


class Projection(BaseModel):
    metric: Resource
    status: Literal["ready", "insufficient", "unstable"]
    reason: str | None
    mae: float | None
    backtest: list[Comparison]
    predictions: list[Prediction]


def _project(values: list[float], gap: int, horizon: int) -> list[float]:
    slope, intercept = linear_regression(range(len(values)), values)
    return [round(intercept + slope * (len(values) + gap + i), 2) for i in range(horizon)]


def project(
    metric: Resource,
    observations: list[tuple[date, float | None]],
    end: date,
    *,
    skip_today: bool,
) -> Projection:
    """Compare future and test estimates at the same lead times, skipping partial days."""
    gap = int(skip_today)
    expected = end - timedelta(days=gap)
    usable = []
    for day, value in reversed(observations):
        if day > expected:
            continue
        if day != expected or value is None:
            break
        usable.append((day, value))
        expected -= timedelta(days=1)
    if len(usable) < MIN_DAYS:
        return Projection(
            metric=metric,
            status="insufficient",
            reason="Need 6 consecutive past days with readings in at least 18 hours each.",
            mae=None,
            backtest=[],
            predictions=[],
        )

    usable.reverse()
    horizon = min(7, max(2, len(usable) // 4))
    values = [value for _, value in usable]
    # The holdout (plus an optional one-day gap) never enters the validation fit.
    estimates = _project(values[: -(horizon + gap)], gap, horizon)
    backtest = [
        Comparison(date=day, actual=value, predicted=estimate)
        for (day, value), estimate in zip(usable[-horizon:], estimates, strict=True)
    ]
    mae = fmean(abs(point.actual - point.predicted) for point in backtest)
    future = _project(values, gap, horizon)
    reason = None
    if mae > MAX_MAE:
        reason = "The average validation error exceeded 8 percentage points."
    elif any(not 0 <= value <= 100 for value in estimates + future):
        reason = "The trend would put utilization outside the 0–100% range."
    return Projection(
        metric=metric,
        status="unstable" if reason else "ready",
        reason=reason,
        mae=round(mae, 2),
        backtest=backtest,
        predictions=[
            Prediction(date=end + timedelta(days=i), predicted=value)
            for i, value in enumerate(future, 1)
            if reason is None
        ],
    )
