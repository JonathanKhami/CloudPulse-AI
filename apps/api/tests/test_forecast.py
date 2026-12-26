from datetime import UTC, datetime, timedelta

import pytest

from app.forecast import forecast
from app.schemas import Sample

NOW = datetime(2026, 3, 8, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


def trace(
    *, start: float = 82.8, slope: float = 0.1, hours: int = 48, end: datetime = NOW
) -> list[Sample]:
    return [
        Sample(
            time=end - (hours - index) * HOUR,
            disk=round(start + slope * index, 1),
            disk_total_bytes=1000,
        )
        for index in range(hours + 1)
    ]


def test_forecast_checked_against_unseen_crossing() -> None:
    # No reading after the cutoff participates in fitting or validation.
    series = trace(hours=72, end=NOW + 24 * HOUR)
    early = series[:49]
    result = forecast(early, 90, now=NOW)
    actual = next(sample.time for sample in series[49:] if sample.disk >= 90)
    assert result.status == "forecast"
    assert result.estimated_at == actual == NOW + 24 * HOUR
    assert result.daily_change == 2.4
    assert result.validated_error == 0
    assert result.observed_hours == 48
    assert result.points == 49
    # Future rows, other hosts, duplicates and arrival order cannot bias this estimate.
    mixed = [*series, *early, Sample(time=NOW, host="other", disk=99)]
    assert forecast(mixed[::-1], 90, now=NOW) == result
    assert forecast(early, 89, now=NOW).estimated_at == NOW + 14 * HOUR


def test_isolated_outlier_does_not_control_the_slope() -> None:
    samples = trace()
    samples[4].disk = 99
    result = forecast(samples, 90, now=NOW)
    assert result.status == "forecast"
    assert result.daily_change == 2.4
    assert result.estimated_at == NOW + 24 * HOUR


def test_later_data_can_invalidate_a_clean_training_trend() -> None:
    samples = trace()
    for point in samples[36:]:
        point.disk -= 1
    result = forecast(samples, 90, now=NOW)
    assert result.validated_error == 1
    assert result.status == "uncertain"
    assert result.estimated_at is None


def test_tail_with_changing_slope_has_no_date_even_with_small_average_error() -> None:
    samples = trace(start=87, slope=0.04)
    for point in samples[-12:]:
        point.disk = 88.7
    result = forecast(samples, 90, now=NOW)
    assert result.validated_error < 0.2
    assert result.status == "uncertain"
    assert result.estimated_at is None


def test_a_single_recent_jump_blocks_forecast() -> None:
    samples = trace()
    samples[-1].disk = 89.0
    result = forecast(samples, 90, now=NOW)
    assert result.validated_error < 0.2
    assert result.status == "uncertain"
    assert result.estimated_at is None


@pytest.mark.parametrize("slope", [0, -0.1, 0.002])
def test_flat_falling_or_below_resolution(slope: float) -> None:
    result = forecast(trace(slope=slope), 90, now=NOW)
    assert result.status == "stable"
    assert result.estimated_at is None


@pytest.mark.parametrize("threshold", [100, 87.65, 87.7])
def test_no_long_extrapolation_or_false_precision(threshold: float) -> None:
    result = forecast(trace(), threshold, now=NOW)
    assert result.status == "uncertain"
    assert result.estimated_at is None


def test_already_reached_does_not_require_a_training_window() -> None:
    result = forecast([Sample(time=NOW, disk=90)], 90, now=NOW)
    assert result.status == "reached"
    assert result.current == 90
    assert result.estimated_at is result.validated_error is result.daily_change is None


def test_no_fresh_reading() -> None:
    missing = trace()
    missing[-1].disk = None
    for history in ([], missing, trace(end=NOW - timedelta(seconds=15))):
        result = forecast(history, 85, now=NOW)
        assert result.status == "insufficient"
        assert result.current is None
        assert result.estimated_at is None


def test_dense_samples_do_not_count_as_hours() -> None:
    history = [Sample(time=NOW - timedelta(seconds=i), disk=70.0) for i in range(300)]
    for samples in (history, trace(hours=23), trace(hours=40)[::2]):
        result = forecast(samples, 90, now=NOW)
        assert result.status == "insufficient"
        assert result.estimated_at is None


def test_large_gap_or_capacity_change_resets_history() -> None:
    resized = trace()
    for point in resized[-18:]:
        point.disk_total_bytes = 2000
    missing = trace()
    for point in missing[26:31]:
        point.disk = None
    for samples in (resized, missing):
        result = forecast(samples, 90, now=NOW)
        assert result.status == "insufficient"
        assert result.points == 18
        assert result.observed_hours == 17


def test_missing_hours_keep_actual_time_spacing() -> None:
    samples = trace()
    del samples[4:6]
    result = forecast(samples, 90, now=NOW)
    assert result.points == 47
    assert result.daily_change == 2.4
    assert result.estimated_at == NOW + 24 * HOUR


def test_week_of_quantized_readings_after_downsampling() -> None:
    # One week at the analysis sampling budget and the collector's precision.
    samples = [
        Sample(time=NOW - i * 7 * 24 * HOUR / 359, disk=round(88 - i * 3.5 / 359, 1))
        for i in range(360)
    ]
    result = forecast(samples, 90, now=NOW)
    assert result.status == "forecast"
    assert result.observed_hours == 168
    assert result.points == 169
    assert result.daily_change == pytest.approx(0.5, abs=0.01)
    assert result.validated_error < 0.1
    assert abs(result.estimated_at - (NOW + 96 * HOUR)) < HOUR


@pytest.mark.parametrize("threshold", [0, 101, float("nan"), float("inf")])
def test_invalid_threshold(threshold: float) -> None:
    with pytest.raises(ValueError):
        forecast([], threshold, now=NOW)


def test_naive_time_is_rejected() -> None:
    with pytest.raises(ValueError):
        forecast([], 90, now=NOW.replace(tzinfo=None))
