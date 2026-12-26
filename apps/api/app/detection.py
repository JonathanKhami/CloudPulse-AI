"""Read-only analysis of persisted local observations, independent of incident creation."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from app.detector import MIN_TRAIN, Detector, InsufficientHistory, Point
from app.forecast import Forecast, forecast
from app.incident_engine import State, new_state
from app.schemas import Sample
from app.storage import RETENTION, Store

TRAIN_LIMIT = 720
DISPLAY_LIMIT = 120
REFRESH_AFTER = 240
RAW_LIMIT = 1000


class LocalReport(BaseModel):
    status: Literal["warming", "waiting", "ready"]
    reason: str
    training_count: int
    minimum: int = MIN_TRAIN
    threshold: float | None = None
    features: list[str] = []
    train_start: AwareDatetime | None = None
    train_end: AwareDatetime | None = None
    last_sample: AwareDatetime | None
    points: list[Point] = []
    forecast: Forecast
    disk_rule_enabled: bool


@dataclass
class Baseline:
    detector: Detector
    start: datetime
    end: datetime
    points: list[Point]

    def update(self, rows: list[Sample]) -> bool:
        if not rows or rows[0].time > self.start or rows[-1].time < self.points[-1].time:
            return False
        later = [s for s in rows if s.time > self.end]
        if len(later) >= REFRESH_AFTER:
            return False
        new = [s for s in later if s.time > self.points[-1].time]
        self.points = (self.points + self.detector.score(new))[-DISPLAY_LIMIT:]
        return True


class AnalysisService:
    """Serialize refits within one worker. Never block the sampling loop on a fit."""

    def __init__(self, store: Store):
        self.store = store
        self._lock = Lock()
        self._baseline: Baseline | None = None
        self._disk: list[Sample] = []
        self._read_at: datetime | None = None

    def _disk_history(self, now: datetime, rows: list[Sample]) -> list[Sample]:
        # Avoid running a week-long SQL window query every five seconds.
        if self._read_at is None or not timedelta(0) <= now - self._read_at < timedelta(minutes=1):
            self._disk = self.store.history("local", now - RETENTION, now)
            self._read_at = now
        elif rows:
            last = self._disk[-1].time if self._disk else self._read_at
            self._disk.extend(row for row in rows if row.time > last)
        return self._disk

    def report(self, now: datetime | None = None) -> LocalReport:
        with self._lock:
            now = now or datetime.now(UTC)
            if now.utcoffset() is None:
                raise ValueError("Analysis needs a timezone-aware timestamp.")
            now = now.astimezone(UTC)
            rows = self.store.recent("local", now - timedelta(days=1), now, RAW_LIMIT)
            raw = self.store.incident_snapshot()
            state = State.model_validate_json(raw) if raw is not None else new_state()
            rule = next(rule for rule in state.local.rules if rule.metric == "disk")
            disk = forecast(self._disk_history(now, rows), rule.threshold, now=now)
            result = LocalReport(
                status="warming",
                reason="Collecting complete CPU, memory and disk readings.",
                training_count=0,
                last_sample=rows[-1].time if rows else None,
                forecast=disk,
                disk_rule_enabled=rule.enabled,
            )
            if not self._baseline or not self._baseline.update(rows):
                self._baseline = self._fit(rows, result)
            baseline = self._baseline
            if baseline:
                result.status = "ready"
                result.reason = "Scores compare later observations with the earlier baseline."
                result.train_start = baseline.start
                result.train_end = baseline.end
                result.training_count = baseline.detector.training_count
                result.features = baseline.detector.features
                result.threshold = baseline.detector.threshold
                result.points = baseline.points
            return result

    @staticmethod
    def _fit(rows: list[Sample], result: LocalReport) -> Baseline | None:
        complete = [i for i, row in enumerate(rows) if None not in (row.cpu, row.memory, row.disk)]
        result.training_count = len(complete)
        if len(complete) < MIN_TRAIN:
            return None
        first = complete[MIN_TRAIN - 1] + 1
        if first == len(rows):
            result.reason = "Baseline collected. Waiting for a later observation to score."
            return None

        # If the first window is flat, try a longer one, still reserving the last reading.
        split = max(first, len(rows) - DISPLAY_LIMIT)
        for cut in dict.fromkeys((split, len(rows) - 1)):
            training = [rows[i] for i in complete if i < cut][-TRAIN_LIMIT:]
            try:
                model = Detector(training)
            except InsufficientHistory as exc:
                result.status = "waiting"
                result.reason = str(exc)
                result.training_count = len(training)
                continue
            return Baseline(model, training[0].time, training[-1].time, model.score(rows[cut:]))
        return None
