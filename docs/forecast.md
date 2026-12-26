# Disk usage forecast

CloudPulse estimates when local disk usage could reach the configured disk threshold if the recent trend continues. The estimate changes as new measurements arrive. A large download, cache cleanup or change to the volume can invalidate it. The forecast never opens an incident or changes a rule.

| Status | Meaning |
| --- | --- |
| `insufficient` | The latest reading is missing or stale, or the continuous history is too short. |
| `reached` | The latest measured usage meets or exceeds the threshold. Incident rules may still require additional readings. |
| `stable` | Usage is falling or the observed growth is too small to project. |
| `uncertain` | The trend fails a consistency check, or the crossing is too close or too distant to estimate reliably. The `reason` field gives the specific cause. |
| `forecast` | The trend passes the checks. Only this status includes a UTC crossing time in `estimated_at`. |

## How CloudPulse checks the trend

1. Keep up to seven days of local readings through the analysis time, counting each timestamp once. The newest sample must include disk usage and be less than 15 seconds old. Work backwards until a known change in disk capacity or a gap of more than three hours between disk readings.
2. Group observations into one-hour intervals measured backwards from the latest reading. Use the median timestamp and usage for each occupied interval. Leave missing intervals empty. The result reports the number of occupied intervals in `points` and the actual elapsed time in `observed_hours`. Fitting requires at least 24 occupied intervals spanning at least 24 hours of raw readings.
3. Fit a Theil–Sen line to the earliest 75% of the intervals, rounding the count down. The slope is the median of all pairwise slopes and the intercept is the median of the resulting offsets. This limits the effect of isolated spikes. Test that line on the later intervals. The mean absolute prediction error on those unseen observations is `validated_error`, measured in percentage points.
4. Refit on all intervals to report `daily_change` in percentage points per day. Both the validation error and the distance between the latest reading and the refitted line must stay within 10% of the fitted change over the window, with the tolerance bounded between 0.15 and 0.5 percentage points.
5. Require at least 0.3 percentage points of fitted growth across the observed window. The slopes for the earlier and later periods must be within 35% and 50% of the full slope, respectively. The remaining margin to the threshold must exceed both 0.1 percentage points and twice the validation error.
6. Divide the remaining margin by the daily growth rate to estimate days from the latest actual reading. Publish a future time only if this horizon is at most twice the observed span.

These checks are conservative heuristics. The error measures recent performance on the available observations. It gives no guarantee about future error. The history query may reduce a busy week to 360 readings, so brief changes between readings can go unseen. Missing capacity measurements can also hide a resize.

## Reproduce the synthetic checks

After [setup](../README.md), run the focused tests from the project root.

```sh
cd apps/api
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q tests/test_forecast.py
```

The crossing test generates 73 hourly readings starting at 82.8% and rising 0.1 percentage points each hour. Only the first 49 go into the forecast. The model trains on 36, validates on 13 and refits on 49. At 87.6% usage, the resulting 2.4 percentage points per day predicts 90% in 24 hours. The test compares that date to the first actual crossing in the 24 unseen readings.

In a second case, lowering all 13 validation readings by one percentage point produces a validation error of 1.0 and suppresses the crossing date. Other tests cover a week of 360 rounded readings, isolated spikes, changing growth, stale samples, gaps and capacity changes. These are controlled examples of model behavior. Accuracy on a particular machine depends on its workload.
