"""Fit one fixed reference window and score later observations without future leakage."""

from datetime import datetime
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sklearn.ensemble import IsolationForest

from app.schemas import Sample

FEATURES = ("cpu", "memory", "disk", "latency", "error_rate")
MIN_TRAIN = 60
_REQUIRED = ("cpu", "memory", "disk")
_CRITICAL_MARGIN = 0.05


class InsufficientHistory(ValueError):
    """A meaningful detector needs enough complete, varying observations."""


class Deviation(BaseModel):
    """One observed measurement alongside its training median and 5th–95th percentiles."""

    model_config = ConfigDict(allow_inf_nan=False)
    feature: str
    value: float
    median: float
    low: float
    high: float


class Point(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    time: AwareDatetime
    score: float | None
    severity: Literal["normal", "warning", "critical", "unavailable"]
    readings: dict[str, float | None]
    deviations: list[Deviation]


def _frame(samples: list[Sample], after: datetime | None = None) -> pd.DataFrame:
    """Keep only the common measurements that Phase 3 can also evaluate."""
    rows = []
    for sample in samples:
        if after is not None and sample.time <= after:
            raise ValueError("Sample times must increase strictly, including across the split.")
        after = sample.time
        rows.append([getattr(sample, feature) for feature in FEATURES])
    frame = pd.DataFrame(rows, columns=FEATURES, dtype=float)
    # IsolationForest converts inputs to float32. Treat unrepresentable counters
    # as missing instead of overflowing during that conversion.
    return frame.where(frame.abs() <= float(np.finfo(np.float32).max))


class Detector:
    """A reproducible Isolation Forest. Scoring never updates the fitted baseline."""

    def __init__(self, training: list[Sample]):
        frame = _frame(training).dropna(subset=list(_REQUIRED))
        self.training_count = len(frame)
        if self.training_count < MIN_TRAIN:
            raise InsufficientHistory(
                f"Need {MIN_TRAIN} readings with CPU, memory and disk measurements."
            )
        # Reserve the entire training window, even if its last reading was incomplete.
        self._end = training[-1].time
        # Optional HTTP metrics need observations in at least half the complete rows.
        # Constant columns cannot split a tree, even if a future value changes.
        usable = (frame.count() * 2 >= len(frame)) & (frame.astype(np.float32).nunique() > 1)
        self.features = frame.columns[usable].tolist()
        if not self.features:
            raise InsufficientHistory("Need variation in the training measurements.")

        observed = frame[self.features]
        self._median = observed.median()
        self._low = observed.quantile(0.05)
        self._high = observed.quantile(0.95)
        self.model = IsolationForest(random_state=42, n_jobs=1, contamination=0.02)
        self.model.fit(observed.fillna(self._median).to_numpy())
        # Positive scores increase with unusualness. They are not probabilities.
        self.threshold = -float(self.model.offset_)

    def _deviations(self, row: dict[str, float | None]) -> list[Deviation]:
        """Rank measured differences for inspection, without attributing causes."""
        ranked = []
        for name in self.features:
            value = row[name]
            if value is None or value == self._median[name]:
                continue
            low, high, median = self._low[name], self._high[name], self._median[name]
            # Rare spikes can leave a zero-width central interval. Use one percentage
            # point or millisecond as the fallback denominator in that case.
            distance = abs(value - median) / (high - low or 1.0)
            ranked.append(
                (distance, Deviation(feature=name, value=value, low=low, high=high, median=median))
            )
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in ranked[:3]]

    def score(self, samples: list[Sample]) -> list[Point]:
        """Score a chronological batch. Preserve holes in the displayed timeline."""
        if not samples:
            return []
        frame = _frame(samples, after=self._end)
        complete = frame.dropna(subset=list(_REQUIRED))
        scores = {}
        if not complete.empty:
            matrix = complete[self.features].fillna(self._median).to_numpy()
            scores = dict(zip(complete.index, -self.model.score_samples(matrix), strict=True))

        points = []
        for i, sample in enumerate(samples):
            # Keep the original nulls visible. Only the model receives imputed values.
            values = frame.iloc[i]
            readings = {k: None if pd.isna(v) else float(v) for k, v in values.items()}
            score = scores.get(i)
            if score is None:
                severity = "unavailable"
            elif score <= self.threshold:
                # Ties are normal, just as in IsolationForest.predict.
                severity = "normal"
            elif score >= self.threshold + _CRITICAL_MARGIN:
                # An operational display convention, independent of the model cut-off.
                severity = "critical"
            else:
                severity = "warning"
            points.append(
                Point(
                    time=sample.time,
                    score=score,
                    severity=severity,
                    readings=readings,
                    deviations=self._deviations(readings) if score is not None else [],
                )
            )
        return points
