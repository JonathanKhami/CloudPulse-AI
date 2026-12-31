# How CloudPulse AI works in Phase 7

**Local host** measures the computer running FastAPI. Start it on your Mac to see your Mac's performance. **Simulated data** generates a separate fleet of 24 example servers in the browser. Both views use the same React charts. **Failure Simulator** is a third data path. FastAPI calculates synthetic readings for fictional services and uses the same alert logic that evaluates the local host.

## Start on a Mac

From the project folder in Terminal, run `python3 scripts/dev.py --setup`. Open [the dashboard](http://127.0.0.1:3000) and leave Terminal running. The [launcher](../scripts/dev.py) installs the dependencies, applies Alembic database migrations and starts Vite and one FastAPI worker. On subsequent runs, use `python3 scripts/dev.py`. Add `--postgres` to use PostgreSQL with Docker Compose. The default SQLite database works without Docker. Each database keeps its own history.

```mermaid
flowchart TB
  subgraph browser["Browser"]
    demo["24 simulated servers and example incidents"] --> ui["React dashboard and Recharts"]
    feed["Local host view"] --> ui
    health["API indicator"] --> ui
  end
  subgraph host["Computer running CloudPulse"]
    vite["Vite on port 3000"]
    routes["FastAPI on port 8100"]
    os["Operating system counters"] --> sampler["psutil collector and monitor"]
    sampler -->|"Host and API metrics"| db[("SQLite or PostgreSQL")]
    sampler -->|"Latest process list"| ram["Memory only"]
    db -->|"History"| routes
    db -->|"Committed readings and disk rule"| analysis["Anomaly scores and disk forecast"]
    analysis -->|"On request"| routes
    replay["Fixed labeled simulation"] -->|"Model and rule evaluation"| routes
    db -->|"Recorded metrics and incidents"| stats["UTC daily reports and forecast checks"]
    example["Simulated service history"] --> stats
    stats -->|"Snapshot and matching daily CSV"| routes
    billing["Sample bill or approved local CSV"] --> spend["Validate totals and aggregate USD charges in memory"]
    spend -->|"Cost reports, estimates and CSV"| routes
    db -->|"Approved incidents and events"| retrieve["Cosine retrieval in memory or pgvector"]
    guides["Reviewed runbooks"] --> retrieve
    retrieve -->|"Selected passages"| report["Validate findings and citations"]
    report -->|"Optional drafting"| llm["Local model API"]
    llm -->|"Sentence selections"| report
    report -->|"Incident brief"| routes
    ram -->|"Current snapshot"| routes
    sampler -->|"New reading after database commit"| routes
    routes -->|"HTTP responses and WebSocket messages"| vite
  end
  vite -->|"Local connections only"| feed
  vite -->|"Health response"| health
```

The arrows follow data toward the dashboard. The browser starts the requests. [Vite](../apps/web/vite.config.ts) forwards the local dashboard's HTTP and WebSocket requests to FastAPI on the same computer.

## How a private release reaches the dashboard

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

In the [AWS design](aws.md), GitHub Actions tests each change. A separate manual workflow reruns checks and waits for approval. It requests temporary credentials and publishes an immutable image tag. The release script checks that the service answers with the requested commit before recording the event. On failure it attempts to restart the previous container. Both versions must be compatible with the current database schema. Live provisioning and recovery still require an approved rehearsal.

An [enrolled device](devices.md) submits a small aggregate sample to a dedicated endpoint. The API associates that credential with exactly one device, timestamps the sample and keeps its history separate from the host sampler and sandbox. The dashboard polls these records. A device can misreport its measurements. The connection indicator only describes recent delivery.

[Request tracing](observability.md) attaches one trace ID to the HTTP response, OpenTelemetry server span and structured log entry. The dashboard shows the latest 100 spans in memory. A Prometheus scraper can count responses by method, route template and status across requests. Trace IDs stay out of Prometheus labels so the number of metric series stays bounded.

## Follow one real reading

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
| Close the browser or switch to the demo fleet | The sampler continues until you stop the API. Press Control+C in Terminal to stop both development servers. |
| Lose the WebSocket | The browser retries with increasing delays up to 15 seconds and requests history again. Old readings are marked stale after about 15 seconds. |
| See **API connected** | The [health probe](../apps/web/src/hooks/useHealth.ts) received a valid response from `/health`. It checks about every 30 seconds. Database availability and sample freshness have separate indicators. |
| Restart CloudPulse | Host history, rules, incidents and the sandbox clock survive in the selected database. The process list and analysis caches start fresh. |

## Privacy and scope

The process view displays short names, IDs, CPU use and resident memory for processes the current user can read and owns on supported POSIX systems. The list stays in memory. The collector excludes command lines and environment variables. A process using two full CPU cores can reach 200% while the host chart shows utilization across all cores. These figures describe resource use. They cannot establish whether software is safe.

The default launcher grants local administrator access after checking the peer, Host and browser origin. Other programs on the same computer can still read telemetry and change rules. Use a trusted computer. The deployment image requires [role tokens](access.md) and a private tunnel. The API checks both HTTP and WebSocket authorization. A deployment measures resources visible to its container. A Mac running the browser can send its own readings using the separate [device agent](devices.md).

With `--host 0.0.0.0`, the launcher serves the browser demo fleet. Vite forwards the health check and disables the proxy for telemetry, analysis, the assistant, incident controls and the failure simulator. FastAPI still records its own machine locally. Opening a remote preview gives the browser no access to performance data from your Mac.

## Interview walkthrough

1. Select **Local host**, open **Infrastructure** and note the last sample time and database. Wait for another reading. Explain why a WebSocket works well for new readings and an HTTP query helps recover after a disconnection.
2. Open **Processes**, sort by memory and select a row. Explain why the app keeps only a current snapshot of potentially sensitive process names while retaining aggregate metrics for trend analysis.
3. Switch to **Simulated data** and choose **Staging**. [The browser simulation](../apps/web/src/data/telemetry.ts) generates repeatable readings from server IDs and timestamps. It averages host CPU, memory and latency and sums network rates. A real multi-host deployment would need to account for differences in host capacity and request counts.
4. In the local app, open **Failure Simulator**. Choose **CPU spike**, `api-sandbox` and 15 seconds. With the default CPU rule, the first breach occurs at the start, detection at second 2 and expiry at second 15. Acknowledge the incident while it is active and follow its ID into the log explorer. Open the **Email** tab to see the opening and resolution previews. For this incident, time to detect is 2 seconds and time to resolve is 13 seconds. Other retained incidents can change the displayed means.
5. Explain why this version uses one FastAPI worker. Each worker would start its own sampler and scenario clock and maintain its own HTTP counters. The lock that protects incident updates in SQLite also belongs to a single worker. A future deployment could move collection into a dedicated service and let multiple API workers read shared data.
6. Compare false positives and missed faults in the [evaluation](evaluation.md). Explain why the app keeps rule-based alerts even when the anomaly model flags a reading earlier.
7. Follow a citation from **AI Assistant** back to a recorded event. Explain why the system can prove a breach and its timestamp while a plausible explanation still needs investigation. Describe what happens when model output falls outside the allowed sentences.
8. In **Cost Optimization**, compare the April Amazon EC2 daily and monthly downloads. Explain why a bill shows prices and quantities, while deciding whether a resource is underused also requires utilization history.
9. In **Analytics**, compare the backtest with measured CPU use. Describe why the forecast must be fitted without access to the days used to measure its error.

See the [roadmap](../ROADMAP.md), [API reference](../apps/api/README.md) and [database guide](database.md).

10. In **Deployments**, run a trace check and locate the ID in Terminal. Explain how a trace identifies one request while a counter shows how often the same problem happened.
11. In **Devices**, explain the difference between a role that reads several histories and a device credential that submits readings to just one. Describe what revocation does to earlier readings.
