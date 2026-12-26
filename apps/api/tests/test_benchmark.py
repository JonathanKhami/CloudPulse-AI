from datetime import timedelta

import pytest

from app.benchmark import Benchmark, _performance, evaluate


@pytest.fixture(scope="module")
def report() -> Benchmark:
    return evaluate()


def test_reproducible_json_and_chronological_split(report):
    assert Benchmark.model_validate_json(report.model_dump_json()) == evaluate()
    step = timedelta(seconds=5)
    assert report.training_count == 720
    assert report.train_end - report.train_start == (report.training_count - 1) * step
    assert report.test_start == report.train_end + step
    assert report.test_end == report.test_start + 239 * step
    assert [r.point.time for r in report.points] == [
        report.test_start + i * step for i in range(240)
    ]
    assert report.features == ["cpu", "memory", "disk", "latency", "error_rate"]


def test_labels_follow_injection_windows_even_when_faults_overlap(report):
    windows = [(30, 39), (73, 83), (80, 90), (132, 148), (190, 198)]
    injected = {i for start, stop in windows for i in range(start, stop)}
    assert {i for i, row in enumerate(report.points) if row.label} == injected
    assert len(injected) == 50
    assert report.points[80].scenario == "Upstream errors + Memory pressure"
    assert report.points[11].scenario == "Scheduled batch"
    assert report.points[63].scenario == "Cache refresh"


def test_default_rules_require_two_breaches_and_clear_on_recovery(report):
    alerts = [row.rule_alert for row in report.points]
    # A harmless high-CPU batch, then a genuine CPU fault.
    assert alerts[11:16] == [False, True, True, True, False]
    assert alerts[30:40] == [False] + [True] * 8 + [False]
    # Upstream errors clear at 83 but memory pressure keeps an incident open.
    assert alerts[73:91] == [False] + [True] * 16 + [False]


def test_confusion_counts_and_rates_match_the_timeline(report):
    for row in report.points:
        assert row.point.score is not None
        assert (row.point.score > report.threshold) == (
            row.point.severity in ("warning", "critical")
        )
    labels = {i for i, row in enumerate(report.points) if row.label}
    model = {i for i, row in enumerate(report.points) if row.point.score > report.threshold}
    rules = {i for i, row in enumerate(report.points) if row.rule_alert}
    for rates, alerts in [(report.model, model), (report.rules, rules)]:
        assert rates.tp == len(labels & alerts)
        assert rates.fp == len(alerts - labels)
        assert rates.tn == len(report.points) - len(labels | alerts)
        assert rates.fn == len(labels - alerts)
        assert rates.precision == pytest.approx(rates.tp / len(alerts))
        assert rates.recall == pytest.approx(rates.tp / len(labels))
        assert rates.f1 == pytest.approx(2 * rates.tp / (len(labels) + len(alerts)))


def test_zero_denominators_produce_finite_rates():
    result = _performance([False, False], [False, False])
    assert result.tn == 2
    assert result.precision == result.recall == result.f1 == 0
