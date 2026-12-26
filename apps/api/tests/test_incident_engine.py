from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app import incident_engine as engine
from app.incident_engine import (
    Rule,
    RunRequest,
    State,
    acknowledge,
    configure,
    new_state,
    observe,
    start,
    stop,
    tick,
    view,
)
from app.schemas import Sample

EPOCH = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
RUN = RunRequest(metric="cpu", service="api-sandbox", duration_seconds=15)
CPU = Rule(metric="cpu", threshold=90, consecutive=2, severity="warning", enabled=True)


def at(seconds: float) -> datetime:
    return EPOCH + timedelta(seconds=seconds)


@pytest.mark.parametrize(
    "override",
    [
        {"service": "localhost"},
        {"service": "api-prod-02"},
        {"service": "https://example.org"},
        {"metric": "disk"},
        {"metric": "shell"},
        {"duration_seconds": 121},
        {"duration_seconds": "30"},
        {"duration_seconds": 15.0},
        {"target": "127.0.0.1"},
    ],
)
def test_sandbox_accepts_only_predefined_scenarios(override):
    with pytest.raises(ValidationError):
        RunRequest.model_validate({**RUN.model_dump(), **override})


@pytest.mark.parametrize(
    "override",
    [
        {"threshold": 0},
        {"threshold": 101},
        {"threshold": float("nan")},
        {"threshold": "90"},
        {"metric": "latency", "threshold": 5001},
        {"metric": "availability", "threshold": 1},
        {"enabled": 1},
        {"consecutive": 0},
        {"consecutive": 6},
        {"consecutive": True},
        {"severity": "info"},
        {"webhook": "https://example.org"},
    ],
)
def test_rule_inputs_are_strict(override):
    with pytest.raises(ValidationError):
        Rule.model_validate({**CPU.model_dump(), **override})


@pytest.mark.parametrize(
    ("metric", "normal"),
    [("cpu", 23), ("memory", 46), ("latency", 75), ("error_rate", 0), ("availability", 100)],
)
def test_sandbox_detects_once_and_expires_with_deterministic_times(metric, normal):
    state = new_state()
    before = view(state, "local", EPOCH)
    start(state, RunRequest(metric=metric, service="worker-sandbox", duration_seconds=15), EPOCH)
    assert len(state.sandbox.readings) == 1
    assert getattr(state.sandbox.readings[0], metric) != normal
    tick(state, at(1.999))
    assert not state.sandbox.incidents
    tick(state, at(2))
    running = view(state, "sandbox", at(2))
    assert len(running.incidents) == 1
    assert running.incidents[0].status == "open"
    assert running.mttr_seconds is None
    assert running.mttd_seconds == 2
    for second in (2, 4, 4.5, 5, 14.999):
        tick(state, at(second))
        assert len(state.sandbox.incidents) == 1
        assert state.sandbox.run is not None
    tick(state, at(15))
    report = view(state, "sandbox", at(15))
    assert report.run is None
    assert report.last_run == running.run
    assert report.mttd_seconds == 2
    assert report.mttr_seconds == 13
    assert len(report.incidents) == 1
    incident = report.incidents[0]
    assert incident.service == "worker-sandbox"
    assert incident.id == "SIM-0001"
    assert incident.metric == metric
    assert incident.status == "resolved"
    assert incident.resolved_at == at(15)
    assert [point.time for point in report.readings] == [at(t) for t in range(0, 15, 2)] + [at(15)]
    assert getattr(report.readings[-1], metric) == normal
    assert all(log.service == "worker-sandbox" for log in report.logs)
    assert [log.time for log in report.logs if log.incident_id == incident.id] == [at(15), at(2)]
    assert view(state, "local", at(15)) == before


def test_only_one_run_and_early_stop_cancels_pending_breach():
    state = new_state()
    start(state, RUN, EPOCH)
    with pytest.raises(ValueError, match="already running"):
        start(state, RUN, at(0.5))
    stop(state, at(1))
    tick(state, at(50))
    assert state.sandbox.run is None
    assert not state.sandbox.incidents
    assert not state.sandbox.pending
    report = view(state, "sandbox", at(50))
    assert report.last_run.metric == "cpu"
    assert report.last_run.started_at == EPOCH
    assert report.last_run.ends_at == at(15)
    assert report.readings[-1].time == at(1)
    with pytest.raises(ValueError, match="No simulation"):
        stop(state, at(51))
    start(state, RUN, at(52))
    assert len(state.sandbox.readings) == 1
    assert state.sandbox.readings[0].time == at(52)


def test_restart_replays_at_most_120_seconds_of_simulation():
    state = new_state()
    long_run = RunRequest(service="db-sandbox", duration_seconds=120, metric="availability")
    start(state, long_run, EPOCH)
    restored = State.model_validate_json(state.model_dump_json())
    later = at(86400)
    preview = view(restored, "sandbox", later)
    assert restored == state  # Read-only views cannot commit events or alter the persisted cursor.
    tick(restored, later)
    tick(restored, later)
    assert preview == view(restored, "sandbox", later)
    assert preview.incidents[0].resolved_at == at(120)
    assert preview.incidents[0].severity == "critical"
    assert preview.mttr_seconds == 118
    assert len(preview.readings) == 61


def test_acknowledgment_is_source_scoped_and_history_survives_next_run():
    state = new_state()
    start(state, RUN, EPOCH)
    tick(state, at(2))
    item = state.sandbox.incidents[0]
    with pytest.raises(ValueError, match="not found"):
        acknowledge(state, "local", item.id, at(3))
    acknowledge(state, "sandbox", item.id, at(4))
    assert item.status == "acknowledged"
    with pytest.raises(ValueError, match="Only open"):
        acknowledge(state, "sandbox", item.id, at(5))
    stop(state, at(7))
    with pytest.raises(ValueError, match="Only open"):
        acknowledge(state, "sandbox", item.id, at(8))
    assert item.status == "resolved"
    assert item.acknowledged_at == at(4)
    assert [log.time for log in state.sandbox.logs if log.incident_id] == [at(7), at(4), at(2)]
    configure(state, "sandbox", CPU.model_copy(update={"consecutive": 3}), at(9))
    start(state, RUN, at(10))
    tick(state, at(14))
    report = view(state, "sandbox", at(14))
    assert [i.id for i in report.incidents] == ["SIM-0002", "SIM-0001"]
    assert report.mttd_seconds == 3  # mean of 2 and 4 seconds
    assert report.mttr_seconds == 5  # exclude the active run
    stop(state, at(23))
    assert view(state, "sandbox", at(23)).mttr_seconds == 7  # mean of 5 and 9 seconds


def test_strict_threshold_can_prevent_detection_and_does_not_change_local_rules():
    state = new_state()
    configure(state, "sandbox", CPU.model_copy(update={"threshold": 100}), EPOCH)
    start(state, RUN, at(1))
    tick(state, at(20))
    report = view(state, "sandbox", at(20))
    assert not report.incidents
    assert report.mttd_seconds is None and report.mttr_seconds is None
    assert state.local.rules[0] == CPU
    with pytest.raises(ValueError, match="unavailable"):
        configure(state, "sandbox", state.local.rules[-1], at(21))
    with pytest.raises(ValueError, match="unavailable"):
        configure(state, "local", state.sandbox.rules[-1], at(21))


def test_rule_changes_reset_pending_streak_and_disabled_rule_stays_quiet():
    state = new_state()
    observe(state, Sample(time=EPOCH, cpu=95))
    updated = CPU.model_copy(update={"threshold": 75, "severity": "critical"})
    configure(state, "local", updated, at(1))
    observe(state, Sample(time=at(5), cpu=75))
    assert not state.local.incidents
    observe(state, Sample(time=at(10), cpu=80))
    item = state.local.incidents[0]
    assert item.threshold == 75 and item.value == 80 and item.severity == "critical"
    assert item.started_at == at(5)
    configure(state, "local", updated.model_copy(update={"enabled": False}), at(11))
    assert item.resolved_at == at(11)
    assert "disabled" in state.local.logs[1].message.lower()
    observe(state, Sample(time=at(15), cpu=100))
    observe(state, Sample(time=at(20), cpu=100))
    assert len(state.local.incidents) == 1


def test_local_replays_missing_observations_and_gaps_do_not_create_false_alerts():
    state = new_state()
    with pytest.raises(ValueError):
        observe(state, Sample(time=at(0), host="other"))
    observe(state, Sample(time=at(0), cpu=99))
    observe(state, Sample(time=at(0), cpu=99))
    observe(state, Sample(time=at(-1), cpu=99))
    observe(state, Sample(time=at(5), cpu=None))
    observe(state, Sample(time=at(10), cpu=99))
    observe(state, Sample(time=at(30), cpu=99))
    assert not state.local.incidents
    observe(state, Sample(time=at(35), cpu=90))
    item = state.local.incidents[0]
    assert item.started_at == at(30) and item.detected_at == at(35)
    assert item.id == "LOC-0001"
    observe(state, Sample(time=at(40), cpu=None))
    assert item.status == "open"
    observe(state, Sample(time=at(45), cpu=91))
    assert len(state.local.incidents) == 1
    observe(state, Sample(time=at(50), cpu=89.9))
    assert item.status == "resolved"
    assert view(state, "local", at(50)).mttr_seconds == 15
    assert not state.sandbox.incidents


def test_bounded_history_preserves_the_oldest_active_alert():
    state = new_state()
    for index in range(200):
        for delta, usage in [(0, 99), (1, 99), (2, 20)]:
            observe(state, Sample(time=at(index * 3 + delta), cpu=usage, memory=98))
    report = view(state, "local", at(600))
    assert len(report.logs) == engine.MAX_LOGS
    assert len(report.incidents) == engine.MAX_INCIDENTS
    assert len({item.id for item in report.incidents}) == engine.MAX_INCIDENTS
    assert report.incidents[-1].metric == "memory"
    assert report.incidents[-1].status == "open"
    assert all(a.time >= b.time for a, b in zip(report.logs, report.logs[1:], strict=False))


def test_clock_requires_aware_datetimes_and_outputs_utc():
    state = new_state()
    with pytest.raises(ValueError, match="time zone"):
        start(state, RUN, EPOCH.replace(tzinfo=None))
    start(state, RUN, EPOCH.astimezone(timezone(timedelta(hours=-5))))
    assert state.sandbox.run.started_at == EPOCH
    assert state.sandbox.run.started_at.tzinfo is UTC
    report = view(state, "sandbox", EPOCH)
    assert "2026-05-01T12:00:00Z" in report.model_dump_json()
    report.logs.clear()
    assert state.sandbox.logs
