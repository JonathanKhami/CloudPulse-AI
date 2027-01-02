# CloudPulse API 0.8.0

In normal mode the API measures the computer running the Python process. It records one snapshot at startup and another every five seconds, even when no browser is open. Switching the dashboard to simulated data changes what the browser displays. To stop collection, stop the API with Ctrl+C.

## Start locally

For the complete dashboard, run `python3 scripts/dev.py --setup` from the repository root. The launcher installs the dependencies, runs the migrations and starts a single API worker alongside Vite. Add `--postgres` to use the local Docker Compose database. See the [project README](../../README.md) for the full setup.

To run the API alone with Python 3.12 or 3.13, start in `apps/api`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100 --no-proxy-headers --no-access-log --log-level warning
```

Keep a single worker. Each worker would otherwise run its own sampler, maintain separate request counts and write to the same database. Bind to loopback and leave proxy header trust off.

By default the store is SQLite at `apps/api/.data/metrics.sqlite3`. For an existing Compose database, set `CLOUDPULSE_DB=postgres` in the root `.env` before migrating and starting the API. Process environment variables override `.env`. The two databases have separate histories. PostgreSQL connection errors leave that backend selected.

## Temporary demo

From the project root, run `python3 scripts/dev.py --demo`. The [walkthrough](../../docs/demo.md) opens on loopback. Use the ports printed at startup if the defaults are busy. The demo uses its own SQLite database and email inbox and removes both on normal shutdown. SMTP is disabled.

The API skips the host sampler and omits local metrics, live WebSocket, process and device routes. The sandbox, assistant, local request traces and Prometheus `/metrics` remain available. The browser release rehearsal makes no deployment requests. The demo has no configured revision, so an otherwise valid admin `POST /api/v1/releases` returns HTTP 409. The remaining examples describe the regular API.

## Explore the API

[Swagger UI](http://127.0.0.1:8100/docs) offers interactive HTTP requests. It loads its UI assets from a CDN. The [OpenAPI schema](http://127.0.0.1:8100/openapi.json) and the following commands work offline once dependencies are installed.

```sh
curl -i http://127.0.0.1:8100/health
curl -s 'http://127.0.0.1:8100/api/v1/metrics?host=local&window=15m'
curl -i -X POST http://127.0.0.1:8100/api/v1/metrics
curl -s http://127.0.0.1:8100/api/v1/processes
curl -fsS http://127.0.0.1:8100/api/v1/anomalies/local | python3 -m json.tool
curl -fsS http://127.0.0.1:8100/api/v1/anomalies/evaluation | python3 -m json.tool
```

| Request | Success | Meaning |
| --- | --- | --- |
| `GET /health` | 200 | API liveness, service name and version. This probe does not check the database or sampler. |
| `GET /api/v1/metrics` | 200 | History in chronological order, storage backend, sampling interval and platform. No readings yields an empty `samples` list. |
| `POST /api/v1/metrics` | 201 | Capture, persist and broadcast a new local sample. Body and query must be empty. One manual capture per five seconds across all clients. |
| `GET /api/v1/processes` | 200 | The latest in-memory process list and sample time. |
| `GET /api/v1/anomalies/local` | 200 | Local anomaly scores and an advisory disk forecast, including progress while the model gathers data. |
| `GET /api/v1/anomalies/evaluation` | 200 | A reproducible comparison of Isolation Forest and the default incident rules on synthetic data. |
| `GET /api/v1/assistant/{scope}/incidents` | 200 | List approved incidents, the search backend and the configured model tag for one source. |
| `POST /api/v1/assistant/{scope}/report` | 200 | Request a cited incident report, with optional local AI drafting. |
| `WS /api/v1/metrics/stream` | 101 | A read-only feed of individual JSON samples. The first message is the most recent fresh sample. |

### Query history

`host` defaults to `local`. The current collector uses only this identifier. `window` accepts `15m`, `1h` (default), `6h`, `24h` or `7d`. You can set `end` to an earlier timestamp to move the window back. Setting `start` overrides the window length. Both bounds are inclusive. Use ISO 8601 timestamps with offsets, such as `2026-05-01T12:00:00Z`. The end must follow the start by at most seven days.

Each successful write removes observations more than seven days older than the newest stored reading. History requests select at most 360 actual rows, retaining the first and last and sampling evenly by row count in between. A short spike can fall between selected points. No samples are invented to fill gaps.

### Read a sample

| Fields | Interpretation |
| --- | --- |
| `time`, `source`, `host` | UTC sample time and local identifiers. Only real host readings enter metric history. |
| `cpu`, `memory`, `disk` | System busy CPU, memory in use and root filesystem usage, in percent. |
| `memory_used_bytes`, `memory_total_bytes`, `disk_used_bytes`, `disk_total_bytes` | Memory used is total minus available. Filesystem percentages account for reserved space on some platforms. |
| `inbound`, `outbound` | Received and transmitted megabits per second from counter changes, excluding the standard Linux and macOS loopback interfaces. Virtual interfaces may count the same traffic twice. |
| `uptime_seconds` | Seconds since the host booted. |
| `requests`, `latency`, `error_rate` | Completed HTTP request count, mean server response time in milliseconds and percentage with status 400 or greater since the prior collection attempt. Includes local dashboard polling and health checks. Excludes assistant, anomaly and sandbox routes, WebSocket traffic and requests blocked before routing. |

A null value means unavailable. CPU and network rates need two valid readings. During an interval with zero requests the API reports null for both latency and error rate. Manual captures create an extra interval and do not reset the automatic schedule.

On supported POSIX systems the process endpoint reports accessible processes belonging to the current user. Each entry contains a PID, short name, CPU usage and resident memory in MiB. A process using two full logical cores can reach 200% CPU. Process names, PIDs and per-process readings stay in memory. Process arguments, environment variables and file contents are outside the collection scope.

## Anomaly detection and disk forecasts

Both anomaly endpoints are read-only. They require the same local client, Host and browser Origin checks as telemetry. Send no query parameters or request body. Neither endpoint contributes to the API's request, latency or error counters.

The local endpoint returns a `LocalReport`. The dashboard polls every five seconds while the Local model view is open. The [architecture guide](../../docs/architecture.md#how-the-local-analysis-works) explains how the API separates training and scoring windows and refreshes the baseline.

| Fields | Interpretation |
| --- | --- |
| `status`, `reason`, `last_sample` | `warming` needs more readings, `waiting` needs more variation and `ready` means a baseline is available. Check the explanation and latest local timestamp, which can be null. |
| `training_count`, `minimum`, `train_start`, `train_end` | Training count, minimum of 60 complete readings and the time bounds of the baseline when available. |
| `features`, `threshold` | Measurements used by the model and its anomaly score cutoff, which is null before fitting. Higher scores indicate more unusual observations. |
| `points` | Up to 120 recent points with time, readings, score, severity and up to three deviations from the baseline. An incomplete CPU, memory or disk reading has a null score and `unavailable` severity. |
| `forecast`, `disk_rule_enabled` | The [forecast](../../docs/forecast.md) uses the saved local disk percentage threshold even when alerts are disabled. Only `forecast.status` of `forecast` includes a crossing date. |

The evaluation endpoint returns a `Benchmark` cached per API process. Its `model` and `rules` results summarize the labeled `points`. The [evaluation guide](../../docs/evaluation.md) explains the test cases and how to reproduce the results. The replay uses fixed defaults and leaves user rules and incidents unchanged.

## Troubleshooting assistant

Use `example` for a repeatable outage, `sandbox` for saved simulations or `local` for incidents on this computer. Always send the scope and incident ID together. The example and sandbox can both contain `SIM-0001` and describe different events.

Try the [assistant walkthrough](../../docs/assistant.md) from Terminal with the API running. The following report needs no model installation.

```sh
api=http://127.0.0.1:8100/api/v1/assistant
curl -fsS "$api/example/incidents" | python3 -m json.tool
curl -fsS "$api/example/report" \
  -H 'Content-Type: application/json' \
  -d '{"incident_id":"SIM-0001","question":"How long did detection take?"}' | python3 -m json.tool
```

The first request returns `source`, `incidents`, `index` (`memory` or `pgvector`) and `model`. The model tag describes configuration. Listing incidents does not contact the model. The example report records a two-second detection delay and closure 15 seconds after the first breach.

Both routes reject query parameters. Send no body with GET. POST accepts an `application/json` object up to 2 KiB and only these fields.

| Field | Meaning |
| --- | --- |
| `incident_id` | Required. Choose an ID in the list for this scope, with `LOC-` or `SIM-` followed by 4–20 digits. |
| `question` | Optional, up to 320 characters. Omit for an overview. Ask about duration, thresholds, timeline, impact, possible causes or next checks. |
| `use_model` | Optional Boolean, default `false`. Set to `true` to request drafting from a local model when enough evidence is available. |

Read `focus` for the recognized topic and `notices` for gaps or limitations. Each claim in `answer` or `findings` cites IDs from the report's `sources` list. Findings distinguish timeline and impact from possible explanations and checks. Unsupported or restricted questions return HTTP 200 with a notice, a null answer and no findings.

The `mode` field distinguishes an `evidence` report, a validated `local_ai` selection from approved sentences, and a `fallback` to evidence if drafting fails. Optional drafting sends the topic, approved evidence and candidate sentences to `127.0.0.1:11434`. The API keeps free-form questions out of the model request and the [search index](../../docs/database.md#assistant-search-index). Avoid entering sensitive data. The assistant can refresh derived vectors. It cannot edit rules, change incidents, issue commands or send notifications.

The [routes](app/routes/assistant.py) return HTTP 404 for an unavailable incident in the chosen scope, 413 for an oversized body, 415 for the wrong media type, 422 for invalid input and 503 for unavailable evidence storage. Refresh the list if the incident has expired.

## Cost and analytics reports

All routes below run on the local API. The middleware excludes reporting requests from the latency and error-rate measurements they help analyze.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/costs/report` | Validate a sample bill or an authorized CSV and return daily and monthly costs, utilization checks and a seven-day forecast when available. |
| `POST /api/v1/costs/export` | Apply the same selection and return daily or monthly USD totals in a CSV download. |
| `GET /api/v1/costs/example.csv` | Download a synthetic CSV with per-resource CPU and memory data. |
| `GET /api/v1/analytics` | Return a UTC snapshot of performance and incident statistics, a backtested trend when available and the daily CSV for that selection. |

Try the sample and a service-specific report using the default port.

```sh
curl -H 'Content-Type: application/json' -d '{"source":"example","service":"Amazon EC2","start":"2026-04-01","end":"2026-04-30","period":"monthly"}' http://127.0.0.1:8100/api/v1/costs/export
curl 'http://127.0.0.1:8100/api/v1/analytics?source=example&service=worker&metric=memory'
```

See [cost imports](../../docs/costs.md) for the CSV formats, body limits and calculation rules. The [analytics guide](../../docs/analytics.md) covers local and example sources, service filters, inclusive date ranges, request weighting and forecast checks.

## Incident management

The API has two incident sources. `local` evaluates committed samples from this computer. `sandbox` generates synthetic readings for a single fictitious service. The browser's 24-server demo is independent of both sources.

All paths below begin with `/api/v1`. Incident and sandbox routes return HTTP 200 with the updated report for the requested source. They reject query parameters. Among these routes, only rule updates and simulation starts accept JSON bodies.

| Request | Purpose |
| --- | --- |
| `GET /incidents/{source}` | Read rules, incidents, event logs, timing averages and sandbox activity. |
| `PUT /incidents/{source}/rules` | Replace one metric's rule, including its enabled state and severity. |
| `POST /incidents/{source}/{incident_id}/acknowledge` | Record when someone acknowledged an open incident. Send an empty body. |
| `POST /sandbox/start` | Start one simulated failure with a fixed duration. |
| `POST /sandbox/stop` | End the active run early and resolve any associated incident. Send an empty body. |
| `GET /notifications/{source}` | List up to 30 archived email previews for this source, newest first. |
| `GET /notifications/{source}/{id}` | Download an email by the preview's archive ID as a `.eml` file. |

### Try a timed failure

Use a second Terminal while the API is running. This example saves a sandbox CPU rule and starts a 15-second simulation. It leaves local thresholds unchanged.

```sh
api=http://127.0.0.1:8100/api/v1
curl -fsS -X PUT "$api/incidents/sandbox/rules" \
  -H 'Content-Type: application/json' \
  -d '{"metric":"cpu","threshold":90,"consecutive":2,"severity":"warning","enabled":true}'
curl -fsS -X POST "$api/sandbox/start" \
  -H 'Content-Type: application/json' \
  -d '{"metric":"cpu","service":"worker-sandbox","duration_seconds":15}'
sleep 3
curl -fsS "$api/incidents/sandbox" | python3 -m json.tool
```

The first synthetic reading happens immediately. The next reading follows two seconds later. Two consecutive breaches open one incident. In a fresh database this is `SIM-0001`. While it is open, replace the ID below with the one returned in your report.

```sh
curl -fsS -X POST "$api/incidents/sandbox/SIM-0001/acknowledge"
```

Wait for expiry, or end the run early with `curl -fsS -X POST "$api/sandbox/stop"`. Inspect the stored timeline and the opening and resolution emails.

```sh
curl -fsS "$api/incidents/sandbox" | python3 -m json.tool
curl -fsS "$api/notifications/sandbox" | python3 -m json.tool
```

Only `api-sandbox`, `worker-sandbox` and `db-sandbox` are valid services. Allowed durations are 15, 30, 60 and 120 seconds. The simulator calculates numbers in memory. It accepts no hostnames, URLs, process IDs or commands. It never sends synthetic readings into `metric_samples` or the local WebSocket. Requests under `/sandbox`, `/incidents/sandbox` and `/notifications/sandbox` are also excluded from local HTTP counters.

### Interpret a report

- **Rules** use `cpu`, `memory`, `latency` or `error_rate`. The local source adds `disk` and the sandbox adds `availability`. Percentage thresholds range from 1 to 100 and latency thresholds from 1 to 5000 ms. A reading at or above the threshold counts as a breach. Availability is a special case with a fixed threshold of zero, breached during an outage.
- **Detection** requires `consecutive` readings from 1 to 5, with a default of 2. Select `warning` or `critical` severity and a Boolean `enabled` flag. Missing values, a gap of at least ten seconds between local samples or a changed rule reset the pending count. A missing measurement cannot resolve an incident.
- **Incidents** move from `open` to optional `acknowledged` and then `resolved`. A continuing breach keeps one incident open. A normal reading, disabling the rule or ending its simulation resolves it. IDs begin with `LOC-` or `SIM-` according to source.
- **Timings** use UTC timestamps. `mttd_seconds` averages `detected_at - started_at` over retained incidents. `mttr_seconds` averages `resolved_at - detected_at` over resolved incidents. An empty population returns null. In a fresh sandbox the example above yields 2 seconds to detection and 13 seconds to resolution if it expires automatically.
- **History** includes up to 100 incidents and 500 logs per source, newest first. Filter `logs` by `service`, `level`, `time` or `incident_id` in the client. The sandbox report includes the current `run`, most recent completed `last_run` and chronological `readings` for the current or most recent run. The original scheduled deadline is `ends_at`. Check the final log and recovery reading for an early stop.

### Persistence and notifications

Alembic revision `0002` adds one `incident_state` row to the selected database. Its bounded JSON snapshot holds both sources' rules, pending counts, incident history, logs and sandbox progress. The service serializes changes and commits each transaction before publishing email notifications. A restart advances a saved run according to its original deadline, even if the dashboard stayed closed. Host measurements retain their separate seven-day cleanup policy.

Opening or resolving an incident creates a local email preview under `apps/api/.data/outbox`. This directory is independent of database selection. Changing databases can leave previews from earlier sessions visible. The fixed address is `oncall@example.test`. Optional SMTP delivery supports only a local test inbox on loopback. See the [notification guide](../../docs/notifications.md) for configuration and limitations. A notification failure leaves the incident intact.

Read [the alert engine](app/incident_engine.py) for the timed state transitions, [the service](app/incident_service.py) for transaction and clock handling, and [the HTTP routes](app/routes/incidents.py) for the request contracts. See the [integration tests](tests/test_incident_api.py) for restart, concurrency, isolation and error cases.

## Access, devices and deployment

The default launcher uses local access. The deployment server requires two keys and disables interactive docs. See [access and role configuration](../../docs/access.md) and the [device walkthrough](../../docs/devices.md). Unless specified, a protected reader accepts an authenticated admin or viewer. Requests to these routes use no query string except for the optional history window.

| Route | Contract |
| --- | --- |
| `GET /api/v1/auth/session` | Return `required` and the current role, or null when signed out. |
| `POST /api/v1/auth/login` | Pass an admin or viewer key in the Authorization bearer header with no body. Issues an eight-hour session. |
| `POST /api/v1/auth/logout` | Invalidate the current cookie and return 204. |
| `GET /api/v1/devices` | Return registered computers, connection state and latest retained reading. |
| `POST /api/v1/devices` | Admin only. Send `{"name":"Office Mac"}` to obtain a device and a one-time token with HTTP 201. |
| `POST /api/v1/devices/ingest` | Device bearer token only. Send `{"cpu":21.5,"memory":45,"disk":72}` as percentages. Minimum interval is five seconds. |
| `GET /api/v1/devices/{id}/history` | Select `window` of `15m`, `1h` (default), `24h` or `7d`. Returns up to 360 measurements. |
| `POST /api/v1/devices/{id}/revoke` | Admin only. Invalidate the device credential permanently. |
| `GET /api/v1/releases` | Return the running service, optional revision and latest 100 activation events. |
| `POST /api/v1/releases` | Admin only. Set `action` to `deploy` or `rollback` with the full lowercase 40-character `revision`. Returns 201 only when this matches the configured revision. This records an event and never starts a deployment. |
| `GET /api/v1/observability/traces` | Admin only. Up to 100 recent request spans when tracing is enabled. |
| `GET /metrics` | Prometheus exposition. Use an admin bearer key in required mode. See [verification](../../docs/observability.md). |

## Failures and privacy

- The development API requires a loopback peer and local Host for protected routes. Required mode permits Docker peers while retaining the Host and browser origin checks. Missing credentials return 401. A denied role or origin returns 403. The health probe and compiled web assets are public within the tunnel.
- Send JSON with a single `Content-Type: application/json` header. Rule changes, simulation starts, device JSON and release events accept up to 1 KiB. Assistant requests allow 2 KiB. Cost reports allow 3 MiB of JSON with at most 1 MiB of CSV content. Exceeding a request body limit returns HTTP 413. An unsupported JSON media type returns HTTP 415.
- Supply each report filter once. Omit bodies on reads and extra query parameters. Validation errors omit submitted values and field names. See the [security review](../../docs/security.md) for regression checks.
- HTTP 422 signals invalid input. HTTP 409 means a valid action cannot be completed in the current state, such as starting a second simulation. Reload the report before retrying. HTTP 429 includes `Retry-After` in seconds.
- Failed writes never reach the stream. The sampler logs an error type, skips that observation and retries at the next tick. Unavailable history, incident or release storage and failed manual captures return HTTP 503. Alert processing runs after the local sample commits, so alert failures leave saved measurements available.
- A process snapshot expires after 15 seconds. HTTP 503 indicates that no fresh snapshot exists. Stored history can still include past readings.
- A stale stream closes with code 1013. Reconnect with backoff and refresh history to recover missed observations. Slow readers may skip updates. Sending data to this feed closes it with code 1008.

## Verify and maintain

From the activated environment in `apps/api`, run the following checks.

```sh
python -m pytest
ruff check .
ruff format --check .
```

Tests run the migrations against temporary SQLite files. They exercise real HTTP and WebSocket handlers in memory, with separate tests for counter arithmetic and failed samples. To repeat the storage, retrieval and assistant checks against PostgreSQL, follow the [database test instructions](../../docs/database.md#migrations-and-automated-checks). The tests simulate the local model transport.

Read `app/main.py` for startup and shutdown, `app/monitor.py` for the sampling loop and `app/middleware.py` for request timing. `app/collector.py` reads the OS, `app/storage.py` handles database work and `app/schemas.py` defines their shared types. Blocking collection and database calls run on worker threads so WebSockets can continue serving readers.

Direct dependencies are in `pyproject.toml`. To update the pinned pip requirements, use the `uv pip compile` commands in their headers, starting with `requirements.txt` followed by `requirements-dev.txt`. Normal setup only requires pip.
