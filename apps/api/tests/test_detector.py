"""Behavioral contracts for temporal separation, data preparation and scoring."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from app.detector import FEATURES, MIN_TRAIN, Detector, InsufficientHistory
from app.schemas import Sample

START = datetime(2026, 1, 1, tzinfo=UTC)


def reading(index: int, **changes) -> Sample:
    fields = {
        "cpu": 25 + index % 19,
        "memory": 50 + index % 13,
        "disk": 70 + index % 6,
        "latency": 6 + index % 7,
        "error_rate": index % 3,
    }
    return Sample(time=START + timedelta(seconds=index * 5), **(fields | changes))


@pytest.fixture(scope="module")
def model() -> Detector:
    return Detector([reading(i) for i in range(240)])


def test_real_estimator_reproducible_and_agrees_with_anomaly_labels(model):
    evaluation = [
        reading(240),
        reading(241, cpu=99, memory=100, disk=95, latency=1500, error_rate=50),
    ]
    result = model.score(evaluation)
    assert model.features == list(FEATURES)
    assert model.training_count == 240
    assert model.model.random_state == 42
    assert model.model.n_jobs == 1
    assert model.model.contamination == 0.02
    assert model.threshold == -model.model.offset_
    assert result[0].severity == "normal"
    assert result[1].severity in ("warning", "critical")
    assert result[1].score > model.threshold > result[0].score > 0
    matrix = [[getattr(row, f) for f in model.features] for row in evaluation]
    assert model.model.predict(matrix).tolist() == [1, -1]
    assert Detector([reading(i) for i in range(240)]).score(evaluation) == result


def test_fit_rejects_too_few_complete_readings_or_all_constant_features():
    rows = [reading(i) for i in range(MIN_TRAIN - 1)]
    with pytest.raises(InsufficientHistory, match="60"):
        Detector([])
    with pytest.raises(InsufficientHistory, match="60"):
        Detector(
            [*rows, reading(100, memory=None), reading(101, cpu=None), reading(102, disk=None)]
        )
    with pytest.raises(InsufficientHistory, match="variation"):
        Detector(
            [reading(i, cpu=5, memory=20, disk=44, latency=None, error_rate=0) for i in range(90)]
        )


def test_order_and_boundary_include_discarded_rows():
    rows = [reading(i) for i in range(MIN_TRAIN)]
    with pytest.raises(ValueError, match="strictly"):
        Detector([*rows, rows[-1]])
    with pytest.raises(ValueError, match="strictly"):
        Detector(rows[::-1])
    detector = Detector([*rows, reading(60, disk=None)])
    assert detector.training_count == MIN_TRAIN
    assert detector.score([]) == []
    for batch in [[reading(60)], [reading(61), reading(61)], [reading(66), reading(65)]]:
        with pytest.raises(ValueError, match="strictly"):
            detector.score(batch)


def test_feature_selection_and_imputation_use_observed_training_values_only():
    # Of the 60 complete rows, latency is present on 30 and error rate on 29.
    rows = [
        reading(
            i,
            latency=i if i < 30 else None,
            error_rate=i if i < 29 else None,
            disk=20,
        )
        for i in range(60)
    ]
    detector = Detector([*rows, reading(60, cpu=None, latency=1000, error_rate=100)])
    assert detector.features == ["cpu", "memory", "latency"]
    first = reading(61, latency=None, error_rate=100)
    later = [reading(i, latency=10_000, error_rate=100) for i in range(62, 110)]
    observed = detector.score([first])[0]
    assert detector.score([first, *later])[0] == observed
    assert observed.score == detector.score([reading(61, latency=14.5, error_rate=0)])[0].score
    assert detector.score([reading(62, latency=None, requests=500, inbound=12)])[0].score == (
        detector.score([reading(62, latency=None)])[0].score
    )
    assert observed.readings["latency"] is None
    assert observed.readings["error_rate"] == 100
    assert {d.feature for d in observed.deviations} <= {"cpu", "memory"}


def test_missing_required_values_stay_unavailable_and_preserve_alignment(model):
    missing = [reading(240 + i, **{feature: None}) for i, feature in enumerate(FEATURES[:3])]
    complete = reading(250, latency=None)
    invalid = model.score(missing)
    assert all(
        p.severity == "unavailable" and p.score is None and not p.deviations for p in invalid
    )
    assert model.score([*missing, complete]) == [*invalid, *model.score([complete])]
    assert [p.time for p in invalid] == [s.time for s in missing]


def test_deviations_rank_observed_features_using_training_quantiles(model):
    observation = reading(245, cpu=95, memory=80, disk=90, error_rate=30, latency=300)
    point = model.score([observation])[0]
    assert len(point.deviations) == 3
    assert point.deviations[0].feature == "latency"
    assert point.deviations[0].value == 300
    for d in point.deviations:
        history = [getattr(reading(i), d.feature) for i in range(240)]
        assert [d.low, d.median, d.high] == pytest.approx(np.percentile(history, [5, 50, 95]))


def test_rare_measurements_and_extreme_inputs_never_produce_nonfinite_results():
    detector = Detector([reading(i, error_rate=int(i == 0)) for i in range(100)])
    first, second = detector.score([reading(100, error_rate=90), reading(101, latency=1e250)])
    assert first.deviations[0].feature == "error_rate"
    assert first.deviations[0].low == first.deviations[0].high == 0
    assert second.readings["latency"] is None
    assert np.isfinite([first.score, second.score]).all()
    assert "NaN" not in second.model_dump_json()


def test_severity_convention_and_boundary_ties(model, monkeypatch):
    cutoff = model.threshold
    scores = np.array([cutoff, cutoff + 0.01, cutoff + 0.05])
    monkeypatch.setattr(model.model, "score_samples", lambda _: -scores)
    points = model.score([reading(240), reading(241), reading(242)])
    assert [p.severity for p in points] == ["normal", "warning", "critical"]
