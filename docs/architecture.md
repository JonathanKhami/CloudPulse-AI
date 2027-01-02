# CloudPulse AI architecture

CloudPulse runs a React dashboard and one FastAPI worker. The default database is SQLite. The [interview demo](demo.md) starts an isolated session with `python3 scripts/dev.py --setup --demo`. For live measurements, stop the demo with **Control+C** and run `python3 scripts/dev.py` from the project root.

## Where each reading comes from

| Source | What it measures | Where it goes |
| --- | --- | --- |
| Local host | Operating system counters visible to the API process, plus CloudPulse request timings | Seven days of host samples and a separate local incident history. Process details stay in memory. |
| Devices | CPU, memory and disk percentages submitted by an enrolled agent | A time series per device ID. The agent never submits process names. |
| Simulated data | A browser-generated fleet of 24 servers | React state in the browser. The fleet does not feed incident rules. |
| Failure Simulator | A timed sequence of synthetic readings for one fictional service | A sandbox with independent rules, logs, incidents and email previews. |
| Evaluation | A fixed, labeled synthetic workload for comparing detectors | An in-memory replay with fresh rules and a separate baseline. |

The `--demo` option opens Failure Simulator with tracing enabled. A temporary database and inbox isolate the session from saved data. The host collector, real device reporting and external mail delivery are inactive. Choosing **Simulated data** during a normal launch only changes the browser view. The local sampler keeps running until you stop the API.

## Local application

This diagram shows a normal launch. In a demo session, the sandbox clock runs without the host and device inputs.

```mermaid
flowchart TB
  subgraph browser["Browser"]
    fleet["24 simulated servers"] --> ui["React and Recharts"]
  end
  ui <-->|"HTTP and WebSocket"| vite["Vite proxy"]
  vite <-->|"Same origin"| guard["Loopback, origin and access checks"]
  guard <--> api["FastAPI • one worker"]
  subgraph sources["Inputs"]
    host["Host collector • 5 s"]
    lab["Sandbox clock • 2 s"]
    agent["Enrolled agent • 10 s"]
  end
  host -->|"Commit sample"| db[("SQLite or PostgreSQL")]
  host -->|"Saved reading"| rules["Incident rules by source"]
  lab -->|"Synthetic reading"| rules
  rules -->|"Separate incident histories"| db
  agent -->|"Device token"| guard
  api <-->|"Read history and store device samples"| db
  api -->|"Start or stop scenario"| lab
  db --> analysis["Anomaly scores, forecasts and analytics"]
  analysis --> api
  db -->|"Selected incident and verified events"| report["Cited report"]
  guides["Reviewed runbooks"] --> report
  report --> api
```

The [launcher](../scripts/dev.py) applies Alembic migrations before starting the API and [Vite](../apps/web/vite.config.ts). The browser uses one origin for requests, even though Vite and FastAPI listen on different ports. In normal local mode, use `--postgres` for a separate [Docker Compose database](database.md) with pgvector. The two stores keep independent histories.

The API also accepts [approved cost exports](costs.md) for in-memory analysis. The [optional local language model](assistant.md) can select sentences for a report. Both paths work with the same dashboard. The default demo needs neither AWS access nor a model download.

## Optional private deployment

```mermaid
flowchart LR
  main["Reviewed commit"] --> checks["Tests and image checks"]
  checks --> approval["Manual production approval"]
  approval --> publish["GitHub Actions via OIDC"]
  publish --> ecr["Private ECR image tagged by commit"]
  publish --> ssm["Bounded Systems Manager command"]
  ecr --> host["EC2 • Docker on loopback"]
  ssm --> host
  browser["Browser through SSM tunnel"] --> host
  device["Enrolled device through tunnel"] --> host
  host --> auth["Origin checks and credential policy"]
  auth --> api["FastAPI and compiled dashboard"]
  api --> db[("Local SQLite on encrypted disk")]
  api --> signals["OpenTelemetry spans and JSON logs"]
  prom["Authorized Prometheus scraper"] --> api
```

The [AWS design](aws.md) is optional. The [demo rehearsal](demo.md#4-rehearse-a-rollback-and-trace-a-request) adds fictional release and rollback events to the demonstration timeline. The trace check sends a real local HTTP request. Terraform tests use mock resources, and recovery tests simulate host commands. GitHub Actions tests changes on pull requests and pushes to the main branch. A separate manual workflow reruns checks and waits for approval. It requests temporary credentials and publishes an immutable image tag. The release script checks that the service answers with the requested commit before recording the event. On failure it attempts to restart the previous container. Both versions must be compatible with the current database schema. Live provisioning and recovery still require an approved rehearsal.

An [enrolled device](devices.md) submits a small aggregate sample to a dedicated endpoint. The API associates that credential with exactly one device, timestamps the sample and keeps its history separate from the host sampler and sandbox. The dashboard polls these records. A device can misreport its measurements. The connection indicator only describes recent delivery.

[Request tracing](observability.md) attaches one trace ID to the HTTP response, OpenTelemetry server span and structured log entry. The dashboard shows the latest 100 spans in memory. A Prometheus scraper can count responses by method, route template and status across requests. Trace IDs stay out of Prometheus labels so the number of metric series stays bounded.

## Follow one real reading

These steps describe a normal launch with the host collector active.

1. **Collect.** The [monitor](../apps/api/app/monitor.py) takes a sample at startup and every five seconds. The [collector](../apps/api/app/collector.py) reads CPU, memory, root disk usage, network counters and uptime. CPU and network rates need two observations, so a dash on startup is expected. Blocking work runs on background threads so the API can keep serving requests.
2. **Measure the API.** [Middleware](../apps/api/app/middleware.py) counts completed CloudPulse HTTP requests, elapsed time and responses with status 400 or higher. The sample includes mean response time and error percentage. When there are no requests, both measurements are unavailable. Dashboard requests and health checks contribute to these figures. The API excludes WebSocket traffic, sandbox controls, sandbox incidents and notifications, analysis, assistant, device, release, authentication, static asset and observability routes. Prometheus has separate counters for HTTP requests, including validation errors.
3. **Save.** [SQLAlchemy](../apps/api/app/storage.py) writes the sample and removes readings more than seven days older than the newest stored observation in one transaction. Cleanup runs on each write. If a write fails, the monitor skips publishing that reading and tries again on the next tick.
4. **Load and stream.** [The local dashboard hook](../apps/web/src/hooks/useLocalFeed.ts) requests `GET /api/v1/metrics?host=local&window=1h` for the default chart window and opens `/api/v1/metrics/stream` for live updates. The WebSocket sends the latest fresh reading and new samples as they arrive. A separate `GET /api/v1/processes` retrieves the latest process list.
5. **Reconcile and display.** [Zod schemas](../apps/web/src/data/local.ts) validate the responses. The browser keeps newer readings that arrive while history is loading, removes duplicate timestamps and sorts the results. [Recharts](../apps/web/src/features/overview/Metrics.tsx) displays the selected interval. A history request returns up to 360 observed points, including the endpoints. A short spike can fall between points in a long window.

## Follow one assistant request

1. The React [assistant view](../apps/web/src/features/assistant/Assistant.tsx) lists incidents in one source. Opening an incident sends its ID in a [report request](../apps/api/app/routes/assistant.py). The backend reads one committed snapshot. The fixed example uses the same rule engine on its own timeline.
2. The [evidence builder](../apps/api/app/evidence.py) admits structured incident fields, verified linked log messages and six reviewed runbooks. The backend maps questions to supported topics. Raw questions and arbitrary log lines stay out of retrieval and drafting.
3. The [vector index](../apps/api/app/vector_index.py) uses a fixed vocabulary of 1,024 hashed word and word-pair features. It compares normalized vectors by cosine similarity with an exact scan over a few hundred passages. PostgreSQL stores the derived vectors using [pgvector](database.md#assistant-search-index). The default SQLite setup keeps vectors in process memory.
4. The [report builder](../apps/api/app/assistant.py) restricts candidates to the exact incident, its logs and the reviewed guides. It keeps up to five matching passages, checks the metric and always anchors the report to the selected record. Timestamps and alert values come from stored observations. Hypotheses and suggested checks require a matching guide.
5. A request for an AI draft uses a [loopback chat API](../apps/api/app/local_draft.py). The model can select approved sentences. The server rejects an unknown selection, preserves the original source IDs and builds the final report itself. No model output becomes a command, SQL query or URL. The [assistant guide](assistant.md) covers the fallback and the limits of this constrained form of retrieval-augmented generation.

## How the local analysis works

While the Local model view is open, the browser requests `GET /api/v1/anomalies/local` every five seconds. A synchronous FastAPI handler runs in a worker thread and reads up to the latest 1,000 raw local samples from the past 24 hours. The dashboard chart's time range has no effect on this request.

1. **Fit a baseline.** Reserve the latest 120 readings for scoring, or as many as remain after the first 60 complete readings. Train the [Isolation Forest](../apps/api/app/detector.py) on up to 720 of the most recent earlier readings with CPU, memory and disk data. Constant features are excluded. Latency and error rate each need observations in at least half the training rows. The model fills missing optional values with training medians. If all usable measurements are constant, [the service](../apps/api/app/detection.py) retries with a later cutoff, reserving one reading for scoring.
2. **Score later readings.** Keep the model and latest 120 points in memory. Each poll scores only new readings. After 240 observations beyond training, when the cached baseline falls outside the raw window, or after a restart, fit again and replay the recent readings. A point's score can change when its baseline changes.
3. **Estimate disk growth.** Separately, `Store.history` supplies up to 360 readings over seven days. The process caches that history for up to 60 seconds and adds newer readings between refreshes. The [disk forecast](forecast.md) uses the threshold in the committed local rule even when the rule is disabled. Predictions and anomaly scores are advisory. Only incident rules open alerts.

`GET /api/v1/anomalies/evaluation` compares the model and default rules on a [labeled synthetic replay](evaluation.md). The API caches this result per process. The replay leaves local measurements, user settings and incident history untouched.

## Follow an incident from a reading to an email preview

```mermaid
flowchart TB
  local["Committed host measurement"] --> host["Local rules"]
  run["Timed scenario"] --> math["Synthetic readings every two seconds"]
  math --> sandbox["Sandbox rules"]
  host --> engine["Evaluate consecutive readings by source and metric"]
  sandbox --> engine
  engine --> state[("Incident state with separate local and sandbox histories")]
  state -->|"HTTP report"| ui["Incidents, timings and logs"]
  state -->|"After commit on open or resolution"| mail["Local email previews"]
```

### Two sources, one rule engine

Choose **Local host** and open **Incidents** for real alerts. Open **Failure Simulator** for sandbox alerts. Each view has its own **History**, **Alert rules**, **Logs** and **Email** tabs.

**Local readings.** After a host sample is saved, the monitor passes that observation to the [incident service](../apps/api/app/incident_service.py). This happens before any chart downsampling, even with no browser open. The local rules cover CPU, memory, disk usage, CloudPulse API latency and API error rate. The API can record a measurement even if the separate alert transaction fails.

**Sandbox readings.** The simulator accepts one of three service names, `api-sandbox`, `worker-sandbox` or `db-sandbox`. These are labels for a calculation. A CPU spike cycles through 97%, 99%, 98% and 96% on a two-second schedule. Memory pressure, high latency, API errors and a service outage have their own sequences. The simulator changes one synthetic signal and evaluates its rule. It accepts no server address, sends no workload to a target and never inserts these values into host history.

Only one scenario can run at a time. Choose 15, 30, 60 or 120 seconds. FastAPI advances the scenario independently of the browser, so leaving the page or closing the tab lets it continue. An early stop or expiry records a baseline sample and resolves any active sandbox incident. After an API restart, the service catches up from saved timestamps and honors the original deadline. It never invents local host samples for the downtime.

### How an incident changes status

1. The [rule engine](../apps/api/app/incident_engine.py) counts consecutive readings at or above a configured threshold. A service outage uses zero availability. Each rule specifies one to five readings, a severity and whether it is enabled. By default, two readings are required.
2. Reaching that count opens one incident for the metric in its source. Continued breaches keep that incident open. Acknowledging it records a timestamp and leaves it active. Host incident IDs start with `LOC-`. Sandbox IDs start with `SIM-`.
3. A valid reading inside the limit resolves the incident. Disabling the rule also resolves it and records the reason. A missing value resets a pending count but cannot show recovery. A gap of at least ten seconds between local readings resets all pending local counts.
4. The [incident view](../apps/web/src/features/operations/useReport.ts) requests the selected source's report over HTTP. The log explorer filters CloudPulse events by service, time, severity, text or incident ID. These events come from the application itself. The dashboard does not read system log files.
5. After an opening or resolution commits, [the notification module](../apps/api/app/notifications.py) saves a downloadable email preview addressed to `oncall@example.test`. By default, the preview stays on disk. A developer can opt into a local SMTP test inbox. A notification failure leaves the incident intact.

### What the timing cards measure

| Measure | Calculation for the selected source |
| --- | --- |
| Mean time to detect (MTTD) | Average of `detected_at − started_at` across all retained incidents. The start is the first reading in the triggering sequence. |
| Mean time to resolve (MTTR) | Average of `resolved_at − detected_at` across retained resolved incidents only. Acknowledgment does not stop this clock. |

A dash means there are no qualifying incidents. The averages use the source's retained records, independent of a table search or chart time range. A local incident can start between samples, so the first recorded breach is an estimate of when the issue began. Sandbox timings reflect the scenario clock and configured rules.

## How reports use history

[Analytics](analytics.md) reads retained host samples directly. SQL groups observations by UTC hour and Python combines those groups into daily and service totals. Weighting latency and error rate by measured requests gives a busy hour more influence than a quiet one. The dashboard receives the daily CSV and chart data in one response, so a sample arriving later cannot change the download.

[Cost Optimization](costs.md) has a separate input path. The browser keeps the selected CSV in memory on this page. It sends the file and filters to the loopback API for each report or export. The API checks available totals against individual service charges, applies the filters and uses decimal arithmetic to group the same charges into days and months. It saves no billing data. Neither report endpoint contributes to monitored API traffic.

The cost forecast averages four prior matching weekdays. The utilization forecast fits a line to eligible daily means. Both reserve later days for a check against observations before using the full available window for the next projection.

## What happens when something changes?

| Event | What to expect |
| --- | --- |
| Pause the local dashboard | The view freezes. The backend continues recording. Refresh reloads a snapshot and resume catches up with history. |
| Close the browser or switch to the demo fleet | In normal mode the sampler continues until you stop the API. Press Control+C in Terminal to stop both development servers. |
| Lose the WebSocket | The browser retries with increasing delays up to 15 seconds and requests history again. Old readings are marked stale after about 15 seconds. |
| See **API connected** | The [health probe](../apps/web/src/hooks/useHealth.ts) received a valid response from `/health`. It checks about every 30 seconds. Database availability and sample freshness have separate indicators. |
| Restart a normal installation | Host history, rules, incidents and the sandbox clock survive in the selected database. The process list, sessions, request traces and analysis caches start fresh. |
| Stop the demo with Control+C | The launcher discards the temporary database and email inbox. Downloaded reports remain on disk. |

## Privacy and scope

The process view displays short names, IDs, CPU use and resident memory for processes the current user can read and owns on supported POSIX systems. The list stays in memory. The collector excludes command lines and environment variables. A process using two full CPU cores can reach 200% while the host chart shows utilization across all cores. These figures describe resource use. They cannot establish whether software is safe.

The default launcher grants local administrator access after checking the peer, Host and browser origin. Other programs on the same computer can still read telemetry and change rules. Use a trusted computer. The deployment image requires [role tokens](access.md) and a private tunnel. The API checks HTTP and WebSocket authorization and verifies the session again before each live sample. Shared role keys provide no per-person audit trail. A deployment measures resources visible to its container. A Mac running the browser can send its own readings using the separate [device agent](devices.md).

With `--host 0.0.0.0`, the launcher serves the browser demo fleet. Vite forwards the health check and disables the proxy for telemetry, analysis, the assistant, incident controls and the failure simulator. FastAPI still records its own machine locally. Opening a remote preview gives the browser no access to performance data from your Mac.

## Interview walkthrough

Start with the [15-second outage](demo.md). Use the incident timeline to explain why acknowledgment and recovery have different timestamps. Then pick one design decision to explore.

| Question | Decision and trade-off |
| --- | --- |
| Why use both HTTP and a WebSocket? | The socket delivers fresh readings. HTTP supplies the initial window and fills gaps after reconnects. The browser merges by timestamp to handle overlap. |
| Why one API worker? | The worker owns the sampler, simulation clock, in-memory sessions and incident lock. Additional workers could duplicate collection and disagree on session state. Scaling would require separate collection and coordination across workers. |
| Why keep rules alongside machine learning? | Default rules caught more faulty readings on the [synthetic comparison](evaluation.md). The model can surface unusual combinations earlier. Neither detector proves a cause. |
| How does the assistant support a claim? | Follow its citation to a record, verified event or reviewed guide. Measurements support timing claims. A guide supports a hypothesis that still needs investigation. |
| What can a cost report prove? | A [billing export](costs.md) can establish a charge. Estimating savings also requires utilization and pricing assumptions. Only later bills can demonstrate realized savings. |
| How would you verify a deployment? | Match the health response to the approved Git revision and confirm the recorded event. Reversing the container image leaves database migrations in place. Keep a tested backup and check schema compatibility before rollback. |

See the [API reference](../apps/api/README.md), [database guide](database.md), [access model](access.md) and [roadmap](../ROADMAP.md).
