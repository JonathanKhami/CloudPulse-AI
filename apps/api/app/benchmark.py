"""Repeatable, in-memory comparison on a labeled synthetic service trace.

Run with python -m app.benchmark. No host readings, live rules, network calls or
database writes are involved. Both detectors see only unlabeled samples.
"""

from datetime import UTC, datetime, timedelta
from math import pi, sin

import numpy as np
from pydantic import AwareDatetime, BaseModel
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

from app import incident_engine
from app.detector import Detector, Point
from app.schemas import Sample

SEED = 2027
TRAIN_SIZE = 720
TEST_SIZE = 240
TEST_START = datetime(2026, 1, 15, 9, tzinfo=UTC)
INTERVAL = timedelta(seconds=5)


class Performance(BaseModel):
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float


class Observation(BaseModel):
    point: Point
    label: bool
    scenario: str
    rule_alert: bool


class Benchmark(BaseModel):
    seed: int
    train_start: AwareDatetime
    train_end: AwareDatetime
    training_count: int
    features: list[str]
    threshold: float
    test_start: AwareDatetime
    test_end: AwareDatetime
    model: Performance
    rules: Performance
    points: list[Observation]


def _reading(index: int, rng: np.random.Generator) -> tuple[Sample, bool, str]:
    """Five-second aggregates for a fictional API. Test indices begin at zero."""
    load = sin(2 * pi * index / 96) + 0.4 * sin(2 * pi * index / 37)
    requests = int(400 + 75 * load + rng.normal(0, 12))
    cpu = 42 + 10 * load + rng.normal(0, 3)
    memory = 59 + 3 * load + rng.normal(0, 1.2)
    disk = 61 + (index % 180) / 900 + rng.normal(0, 0.015)
    latency = 100 + 18 * load + rng.normal(0, 8)
    error_probability = 0.004

    # Scheduled work is healthy by design and recurs in both time windows.
    activity = "Healthy"
    if 11 <= index % 120 < 15:
        activity = "Scheduled batch"
        cpu = rng.uniform(92, 98)
        memory += 3
        latency += 20
    if index % 90 == 63:
        activity = "Cache refresh"
        latency += 440

    # Predeclared test windows drive labels independently of either detector.
    # Multiple injections can affect the same sample, which gets counted once.
    faults = []
    if 30 <= index < 39:
        faults.append("CPU saturation")
        cpu = rng.uniform(94, 99)
        latency += 170
    if 73 <= index < 83:
        faults.append("Upstream errors")
        error_probability = 0.18
        latency += 550
    if 80 <= index < 90:
        faults.append("Memory pressure")
        memory = rng.uniform(92, 97)
        cpu += 14
    if 132 <= index < 148:
        faults.append("Queue buildup")
        latency += 30 + 6 * (index - 132)
        cpu += 4
    if 190 <= index < 198:
        faults.append("Slow database")
        latency += 640

    errors = rng.binomial(requests, error_probability)
    sample = Sample(
        time=TEST_START + index * INTERVAL,
        requests=requests,
        cpu=round(cpu, 2),
        memory=round(memory, 2),
        disk=round(disk, 2),
        latency=round(latency, 2),
        error_rate=round(100 * errors / requests, 2),
    )
    return sample, bool(faults), " + ".join(faults) or activity


def _performance(labels: list[bool], alerts: list[bool]) -> Performance:
    tn, fp, fn, tp = confusion_matrix(labels, alerts, labels=[False, True]).ravel()
    precision, recall, f1, _ = precision_recall_fscore_support(
        labels, alerts, average="binary", zero_division=0
    )
    return Performance(tp=tp, fp=fp, tn=tn, fn=fn, precision=precision, recall=recall, f1=f1)


def evaluate() -> Benchmark:
    """Fit only the earlier window. Replay both detectors on the same later readings."""
    rng = np.random.default_rng(SEED)
    training = [_reading(i, rng)[0] for i in range(-TRAIN_SIZE, 0)]
    test = [_reading(i, rng) for i in range(TEST_SIZE)]
    detector = Detector(training)
    predictions = detector.score([sample for sample, _, _ in test])

    # Use a fresh Phase 3 engine and give it the same preceding traffic as the forest.
    state = incident_engine.new_state()
    for sample in training:
        incident_engine.observe(state, sample)
    points = []
    for (sample, label, scenario), point in zip(test, predictions, strict=True):
        if point.time != sample.time or point.score is None:
            raise ValueError("Every benchmark observation must have one aligned score.")
        incident_engine.observe(state, sample)
        points.append(
            Observation(
                point=point,
                label=label,
                scenario=scenario,
                rule_alert=any(i.status != "resolved" for i in state.local.incidents),
            )
        )
    labels = [row.label for row in points]
    return Benchmark(
        seed=SEED,
        train_start=training[0].time,
        train_end=training[-1].time,
        training_count=detector.training_count,
        features=detector.features,
        threshold=detector.threshold,
        test_start=points[0].point.time,
        test_end=points[-1].point.time,
        model=_performance(
            labels, [row.point.severity in ("warning", "critical") for row in points]
        ),
        rules=_performance(labels, [row.rule_alert for row in points]),
        points=points,
    )


if __name__ == "__main__":
    print(evaluate().model_dump_json())
