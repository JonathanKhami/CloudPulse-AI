# Analytics

The dashboard answers three questions about a selected period. How much of each resource did the services use? What fraction of measured requests succeeded? How often did CloudPulse detect incidents and how long did they take to close?

## Reproduce an example

1. In **Analytics**, select **Example** and **All services**. The initial report covers March 2–31, 2026 in UTC. It contains 2,160 simulated hourly observations, 3,032,292 requests and 27 detected incidents.
2. Select CPU. The forecast fits a line to the first 23 daily averages and compares its predictions with the final seven. The mean absolute error in this simulation is 4.64 percentage points. The projection uses all 30 days to estimate April 1–7.
3. Choose **worker** and apply February 26 through March 3, 2026. **Download CSV** contains six daily rows. Adding the request column gives 66,761. The one incident on February 28 took 54 seconds to detect and another 303 seconds to resolve.
4. Switch to **Local host** for your computer's stored observations. A fresh installation may have few observations and no forecast. Leave CloudPulse running to collect more. The local report reads existing data and cannot start a simulation or change an alert.

The example uses a deterministic fictional workload with hourly and weekly variation, gradual growth and occasional incident spikes. Each of the three services contributes one observation per hour. The same service and day always give the same observations, regardless of the selected date range. The numbers illustrate how the report works. They provide no evidence of reliability or forecast accuracy on production infrastructure.

## API

`GET /api/v1/analytics` returns JSON from the local, same-origin API. All filters are optional. This example uses the dashboard on port 3005. Use the dashboard port printed by the launcher.

```sh
curl 'http://127.0.0.1:3005/api/v1/analytics?source=example&service=worker&start=2026-02-26&end=2026-03-03&metric=cpu'
```

| Parameter | Accepted values |
| --- | --- |
| `source` | `example` (default) runs entirely in memory. `local` reads SQLite or PostgreSQL. |
| `service` | `all` (default), or one service from the source. Example has `api-gateway`, `worker` and `storefront`. Local has `local`. |
| `start`, `end` | Inclusive UTC dates in `YYYY-MM-DD`. Example supports Jan 1 through Mar 31, 2026 and defaults to the final 30 days. Local supports the last seven calendar dates through today. |
| `metric` | `cpu` (default), `memory` or `disk` for the utilization forecast. The report and CSV include all measurements. |

A successful response includes `summary`, `by_service`, `daily`, `forecast`, `csv`, the active filters, available dates and services, `generated_at` and `incidents_limited`. The browser downloads the CSV from the same response. This prevents a new sample arriving between rendering the page and requesting a download from changing the totals. The export has one row per UTC date for the selected source and service scope. Empty measurements become empty fields. Forecasts stay separate from observed rows.

Invalid filters, repeated query parameters or a request body return 422. Cross-origin requests return 403. If history cannot be read, the local report returns 503. The example remains independent of metric and incident storage.

## How to interpret a report

- **Coverage.** The SQL query aggregates every retained measurement for the local host directly into UTC hour buckets. The live chart's 360-point limit does not affect reports. A day is marked partial if it is today or has readings in fewer than 18 distinct hours. A day may still have shorter gaps. A date without observations has zero samples and missing rates.
- **Resource use.** CPU, memory and disk are percentages. Each average uses the count of valid readings of that metric. Missing values stay out of the denominator. Extra manual samples carry the same weight as scheduled observations.
- **Service reliability.** Request success is the percentage of observed HTTP responses with a status below 400. Each sample's error percentage is weighted by its request count. `rated_requests` counts the requests with error-rate data. Mean latency uses milliseconds and weights only requests with timing data. For example, one failing request followed by nine successful ones gives 90% success. Periods without measured traffic provide no evidence of availability. This report cannot establish wall-clock uptime.
- **Incident timing.** An incident belongs to the date CloudPulse detected it. Mean time to detect measures first breach to detection. Mean time to resolve measures detection to closure, using only incidents detected in range and resolved by the end of the period. Closing a case on a later date can change the resolved count of its original detection day when the report range expands. The local snapshot retains up to 100 incidents. The API flags possible earlier losses with `incidents_limited`. Sandbox incidents never contribute to local counts.

## Forecast and validation

The estimator fits an ordinary least-squares line to the latest run of consecutive eligible daily means in the selected range. It needs at least six completed days with the selected metric recorded in at least 18 distinct hours each. Missing days break the series. Today's partial observations remain visible in the report and stay out of the fit.

The validation period covers the last quarter of eligible days, rounded down and bounded to 2–7 days. Only earlier values enter the validation fit. If the selection includes today, the estimator also sets aside a one-day gap before the validation period to reproduce the delay between the most recent completed day and tomorrow. The API returns each held-out day's actual value and prediction together with their mean absolute error in percentage points.

An error over eight percentage points or a predicted utilization outside 0–100% suppresses the projection. These are conservative display rules. A short holdout cannot establish future accuracy. When the checks pass, the estimator refits using the full eligible run and projects the same number of days beyond the selected end date. The model does not account for deployments, capacity changes or holiday effects.

Run the checks from `apps/api` after setup.

```sh
.venv/bin/python -m pytest -q tests/test_analytics.py
```

See the [database guide](database.md) for running the same cases against disposable PostgreSQL schemas.
