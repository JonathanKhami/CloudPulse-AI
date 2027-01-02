# CloudPulse AI

[![CI](https://github.com/JonathanKhami/CloudPulse-AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/JonathanKhami/CloudPulse-AI/actions/workflows/ci.yml)

CloudPulse AI monitors computer performance, detects sustained failures and explains incidents with citations to the underlying readings, logs and runbooks. You can also compare alert rules with an Isolation Forest or analyze an AWS cost export.

**[Try the free demo](docs/demo.md)** · [Architecture and trade-offs](docs/architecture.md) · [Security review](docs/security.md) · [API reference](apps/api/README.md) · [Roadmap](ROADMAP.md)

![CloudPulse dashboard with a simulated fleet, performance charts, server health and recent incidents](docs/overview.png)

The dashboard uses React and TypeScript. FastAPI stores readings in SQLite by default. PostgreSQL with pgvector and a local language model are optional. The AWS infrastructure has been checked with mock plans. A live deployment and rollback still require an approved AWS account and budget.

## Run it on your Mac

Install Node.js 24 with npm, Python 3.12 or 3.13 and Git. The demo runs on your computer without AWS credentials, Docker or a paid AI key. If CloudPulse is running, press **Control+C** in its Terminal window and wait for the `%` prompt.

### Update an existing installation

Use your project folder on the first line. This example uses the original Mac download location.

```sh
cd ~/Downloads/CloudPulse-Assistant &&
git pull --ff-only &&
python3 scripts/dev.py --setup --demo --port 3005 --api-port 8105
```

### Install a fresh copy

```sh
cd ~/Downloads &&
git clone https://github.com/JonathanKhami/CloudPulse-AI.git &&
cd CloudPulse-AI &&
python3 scripts/dev.py --demo
```

### Run the walkthrough

The launcher installs missing dependencies on first use. Use `--setup` after an update. Keep Terminal open and wait for **Demo ready**. If a tab doesn't open, use the exact link next to that message. The demo chooses free ports when the requested ones are busy.

1. In **Failure Simulator**, click **Start simulation**. A fictional worker goes offline for 15 seconds. Watch the incident open and resolve.
2. Select **Ask assistant** to check the timeline against the cited logs.
3. In **Deployments**, click **Simulate failed release**, then **Roll back to v1**. This browser exercise never contacts AWS. **Run trace check** shows a real request to the local API.

Demo mode skips computer monitoring, device enrollment and email delivery. **Control+C** stops both servers and removes the temporary database and inbox on normal shutdown. Existing monitoring history stays separate. See the [demo guide](docs/demo.md) for the expected timings and model results.

### Switch to live monitoring

Stop the demo. In the same folder, start the regular app with tracing enabled.

```sh
python3 scripts/dev.py --port 3005 --api-port 8105 --observe --open-deployments
```

Wait for **Deployments ready** and use the printed link. The regular app measures the computer running FastAPI and saves readings locally. It can show CPU and memory use per process. It cannot tell you whether software is safe. Back up important history before applying database migrations. See [transferring an existing database](docs/database.md#transfer-an-earlier-sqlite-database) when changing folders.

For ordinary starts, use `python3 scripts/dev.py`. Add `--open-devices`, `--open-deployments`, `--open-costs` or `--open-assistant` to open a page. Links below assume ports 3000 and 8100. Replace them with your dashboard and API ports if you changed them.

Linux needs Python venv support. In Windows PowerShell, use `py -3.13` in place of `python3`. The read-only process list requires macOS or Linux.

## Trace a request and connect a device

The following steps use the regular app.

1. On **Deployments**, check for **Development build** and **Request tracing · Enabled**. Include `--observe` when starting the launcher to turn on tracing. **No releases recorded** is normal on a Mac. Local starts do not create deployment events.
2. Click **Run trace check**. The API rejects a deliberately invalid analytics filter with HTTP 422. Find the matching trace ID in Terminal and open the 422 row for its duration. The [Prometheus exercise](docs/observability.md) also verifies that the request counter increases.
3. Open **Devices**. Select **Add device** and follow the [agent guide](docs/devices.md) to report your own Mac or another authorized computer. Each has a unique revocable key. A connected device reports performance, not a security assessment.
4. Test [viewer and administrator access](docs/access.md) or run the local container check. The optional [AWS guide](docs/aws.md) covers the private tunnel, estimated cost, release approval, health verification, rollback and teardown. Launching the Mac app never provisions resources.

## Review a sample AWS bill

Open [Cost Optimization](http://127.0.0.1:3000/#costs). The default bill is a simulation covering January through April 2026.

1. Switch between **Daily** and **Monthly**. The same charges total **$9,648.28** in both views. Select **Amazon EC2** and choose **Last 30 days**. The April total is $1,178.53. Use **Export CSV** to check the filtered rows.
2. Reset the filters. Select **Underused** and inspect `worker-stage-02`. Its CPU and memory readings are low enough for a review. The $317.24 estimate assumes a 30% lower rate over the selected 120 days. CloudPulse cannot verify that a smaller instance would meet peak demand.
3. Open **7-day forecast**. The chart compares predictions from earlier weeks with seven later days of recorded spend. The sample forecast for May 1–7 totals $584.47.
4. To try an import, select **Import CSV**, download the sample and choose it as the input file. Your browser sends the CSV to the API on this computer. Leaving the page clears the upload. See [supported CSV formats](docs/costs.md#bring-an-authorized-export) for authorized Cost Explorer reports and the additional fields needed to evaluate resource utilization.

![CloudPulse Cost Optimization with a simulated AWS bill, chart by service and resource usage](docs/costs.png)

## Explore service reliability

Open [Analytics](http://127.0.0.1:3000/#analytics) and choose **Example**. The initial 30-day report combines three simulated services. Filter by service or date and switch the chart between CPU, memory, disk, response time and error rate. Select **Download CSV** to export the daily measurements shown for the selected scope.

Choose **Local host** to see your computer's stored measurements and CloudPulse API traffic. Request success counts responses with an HTTP status below 400. It cannot measure uptime during gaps in collection. A utilization forecast needs six completed days with observations in at least 18 distinct hours each. The [analytics guide](docs/analytics.md) explains the error checks and missing data.

![Analytics report for three simulated services with a utilization forecast and daily incidents](docs/analytics.png)

## Investigate a service outage

Open [AI Assistant](http://127.0.0.1:3000/#assistant). The **Example** shows a simulated outage on `worker-sandbox` and works immediately.

1. Click **How long did it last?** The first failed check came at 09:00:00 UTC. The alert opened two seconds later and closed after 13 more seconds. That gives 15 seconds from the first breach to closure.
2. Open citation **2**. Check that the log says two consecutive readings triggered the alert. Compare this observation with the possible causes, which come from the troubleshooting guide. A log confirming a failed check cannot identify the root cause by itself.
3. Ask **What should I check?** Download the Markdown report to keep its timeline and sources. For your own cases, open a saved incident in **Incidents** or **Failure Simulator** and select **Ask assistant**.
4. To try **Draft with local AI**, follow the [optional Ollama setup](docs/assistant.md#optional-local-ai-drafting-on-a-mac). The model selects a summary, a possible explanation and a check from approved sentences. CloudPulse validates each choice and attaches the original citations. If the model is unavailable or returns an invalid draft, the evidence report remains available.

![CloudPulse AI Assistant showing the resolved sandbox outage, timeline and four verified sources](docs/assistant.png)

The screenshot shows the evidence report for a completed sandbox run. This report works without a language model.

The assistant can explain stored incidents. It cannot change alerts, execute shell commands or restart services. Free-form questions stay out of model prompts. See the [assistant guide](docs/assistant.md) for the limits of retrieval and how the app handles missing logs.

## Compare anomaly detection with alert rules

Open [Anomaly Detection](http://127.0.0.1:3000/#anomalies) and select **Evaluation**. You can try this immediately. The replay runs in memory with synthetic readings. It never opens a real incident.

![Labeled evaluation with detector comparison, anomaly scores and the measurements behind a critical reading](docs/anomalies.png)

1. **Read the chart.** Purple intervals mark injected failures. Amber dots show readings the model flagged. The highest score occurs during overlapping memory pressure and upstream errors. Compare the error rate at that point with the training median.
2. **Investigate a miss.** Change **All readings** to **Model misses**. Step through the matching readings with the arrows. At 09:06:55 UTC, memory is still above 90%. The default rules have an open alert, while the model calls that reading normal.
3. **Check a false alarm.** Choose **False alarms** and inspect the scheduled batch. A reading can be unusual and still represent healthy activity.
4. **Try your own data.** Switch to **Local model** under **Local host**. A new installation needs 60 complete readings and a later sample, about five minutes. The model uses varying CPU, memory and disk measurements plus API latency and error rate when available. A score measures how unusual a reading looks. It cannot tell whether a program is safe.
5. **Check disk growth.** The [forecast](docs/forecast.md) uses the disk threshold under **Incidents → Alert rules**. It needs at least 24 hours of readings and checks a trend against later measurements before projecting a date. A noisy or flat trend can leave the date unavailable.

The benchmark used 720 earlier readings for training and 240 later readings for testing. Of the 50 faulty readings, the default rules detected 34 with three false alarms. Isolation Forest detected 27 with eight false alarms. The rules achieved **78.16% F1** versus **63.53%** for the model. These results describe one synthetic workload. The [evaluation guide](docs/evaluation.md) includes the command to reproduce them, the labels, precision, recall and a breakdown of errors.

## Try a 15-second outage

Open **Failure Simulator** from the sidebar. This page is available from either dashboard source on your computer. Only the three fictional sandbox services can run a scenario. CloudPulse calculates synthetic readings. The simulator never stresses the host, calls a target server or stops a real process.

1. Pick **Service outage**, select **worker-sandbox** and set the duration to **15 seconds**. Click **Start simulation**.
2. Watch the monitor. The first reading reports the service down. The next reading two seconds later meets the default rule for a sustained outage and opens one critical incident.
3. Click the incident under **History**. Select **Acknowledge** to record that you saw it. **Related logs** opens the events linked to its ID. Clear the ID filter to see the earlier readings and all run events.
4. At 15 seconds the simulator restores the baseline and closes the incident. With the default rule, this scenario takes two seconds to detect and 13 seconds from detection to resolution. Check the individual timeline. The summary cards average all retained cases for this source.
5. Under **Email**, open the two local previews and optionally download the messages as `.eml` files. No external email is sent. See the [controlled SMTP test](docs/notifications.md#optional-local-smtp-test) for the optional loopback setup.

![CloudPulse Failure Simulator with service controls and sandbox incident history](docs/simulator.png)

For a second experiment, choose **CPU spike**. Set the threshold to 100% using **Edit rule**. The simulated CPU peaks at 99%, so this run should produce no CPU incident. Restore the 90% default to compare the results.

## Monitor your computer

In the regular app, choose **Local host** and open **Incidents** to review your actual computer's alerts. These rules are independent of sandbox rules. The source menu remembers your choice within the tab.

| Control | What to try |
| --- | --- |
| History | Search by incident ID or service. Filter open, acknowledged or resolved incidents. |
| Alert rules | Set the threshold, number of consecutive readings, severity and enabled state. Disabling a rule closes its active incident. |
| Logs | Filter CloudPulse events by service, time and level. Search the message or follow an incident ID. |
| Email | Read local opening and resolution messages. New alerts can also be reached from the bell. |

A single breach starts a count. Repeated qualifying readings open one incident. An observed recovery resolves it. Missing readings interrupt a pending count and leave an existing incident open. The system tracks the first observed breach, detection, acknowledgment and resolution separately.

## Explore the dashboard

1. Look for **Local host** in the top bar. The collector measures the computer running FastAPI. When launched on a Mac, the host button reads **This Mac**. Click it to see disk space, memory, uptime, the last reading and the active database.
2. Open **Processes**. Click **Memory** to sort, search by name or process ID, then select a row to inspect a snapshot. Some names may be shortened by the operating system. One busy CPU core counts as 100% for a process. The CPU chart shows utilization across the computer.
3. Open **Live Metrics** and expand a chart. Use a 15-minute view for recent activity. The API response time and error rate measure HTTP requests to CloudPulse itself. A dash means the measurement was unavailable. A quiet interval with no requests has no error rate.
4. Click **Live** to freeze the current view. Resume to load missed measurements. The refresh button reads the latest stored history. The collector keeps running even if you pause, close the browser or switch data sources.
5. Open the source menu and choose **Simulated data**. Change environments, filter the infrastructure table and follow a sample incident to its server. Click the menu again to return to **Local host**. Your choice lasts for this browser tab.

The screenshot at the top shows the simulated fleet. The browser generates all its readings and incidents. The API connection indicator checks a running service. The separate Failure Simulator uses the local API and its own sandbox history.

## Where the data goes

In the regular app, the FastAPI service reads local operating system counters every five seconds with psutil. SQLAlchemy writes host and API metrics to the selected database. React loads existing samples over HTTP and adds new ones from a WebSocket. The frontend flags stale data and reconnects after a dropped stream. Recharts displays the most recent measurements available for the chosen window.

- **SQLite** is the default. History lives in `apps/api/.data/metrics.sqlite3`. Each new sample removes records more than seven days older than the newest observation. Larger time windows use at most 360 representative stored points per history query, so brief peaks can be missed.
- **PostgreSQL** is available with Docker Desktop. Stop the app, start Docker Desktop and run `python3 scripts/dev.py --postgres` after setup. Use that flag each time you want this database. It has a separate history. From the project root, `docker compose stop db` stops the database while keeping its data.
- **Incident records** persist in the selected database. Each source retains up to 100 incidents and 500 events. The latest 30 email previews per source stay in the local `apps/api/.data/outbox` directory. The email archive is shared across databases within the same installation.
- **Process snapshots** stay in memory. The service reads accessible processes owned by its user, including short names, IDs, CPU usage and resident memory. It excludes arguments, environment variables and file contents. It cannot stop processes or decide whether an app is safe.
- **Local access** relies on loopback and same-origin checks. Other programs on the same machine can access the API. Use a trusted computer and keep these development servers private. Keep the generated `.env`, databases and screenshots with real process names out of source control.

## Verify your installation

With the regular app running, open [API health](http://127.0.0.1:8100/health), [metrics history](http://127.0.0.1:8100/api/v1/metrics?host=local&window=15m) or the [interactive API docs](http://127.0.0.1:8100/docs). The health response reports whether FastAPI is running. Check the timestamps in history to confirm collection. Restart with the same database and confirm earlier readings remain.

Run the automated checks from the project root in a second Terminal after setup.

```sh
python3 -m unittest discover -s scripts
(cd apps/api && .venv/bin/python -m pytest && .venv/bin/ruff check . ../../scripts && .venv/bin/ruff format --check . ../../scripts)
(cd apps/web && npm test && npm run lint && npm run build)
(cd apps/web && npx playwright install chromium && npm run test:e2e && npm run test:demo)
```

The default API tests use temporary SQLite files. See the [database guide](docs/database.md) to exercise PostgreSQL too. Browser tests start Vite on port 3200 and a disposable FastAPI service on port 8210 with a temporary SQLite database and inbox. They use real incident routes for the timed outage and controlled responses for connection failures. The separate demo test uses ports 3210 and 8220 to launch the actual demo and check the incident, cited report, release rehearsal and local trace. The tests keep the normal installation and its credentials separate.

## Troubleshooting

- **No new tab** — look for **Demo ready** in Terminal and open the exact URL it prints. A normal launch without an opening option prints **Dashboard ready** and waits for you to open it. Check the folder and version at startup if a previous tab still shows a planned feature.
- **Port already in use** — stop the previous launcher or run `python3 scripts/dev.py --port 3100 --api-port 8110` and open [http://127.0.0.1:3100](http://127.0.0.1:3100). The API links above then use port 8110.
- **Local metrics unavailable** — check Terminal for startup errors. Run `python3 scripts/dev.py --setup` again if dependencies changed. The dashboard can still show the simulated fleet.
- **Only simulated data is available** — stop the demo and run without `--demo`. Open the local URL on the computer that runs the launcher. A shared preview cannot read your Mac. The old standalone HTML demo has no live collector.
- **Missing measurements** — CPU and network rates need two readings. Some OS counters or processes may be inaccessible. Permission changes and administrator access are unnecessary for normal use.

## Project layout

| Location | Responsibility |
| --- | --- |
| `scripts/dev.py` | Setup, migrations, local servers and shutdown |
| `apps/api/app` | Collector, alert engine, anomaly detector, evaluation, disk forecast, cited incident reports, billing analysis, service analytics and API routes |
| `apps/api/migrations` | Versioned database schema |
| `apps/web/src/features` | React and TypeScript views for local readings, the demo fleet, simulator, model evaluation, assistant and reports |
| `apps/web/src/data` and `hooks` | Runtime validation, timeline merging, live subscriptions and demo generation |
| `apps/api/tests`, `apps/web/tests` | API, database and browser checks |
| `scripts/device.py`, `scripts/check_image.py` | Device reporting and deployment image verification |
| `infra`, `.github/workflows` | Prometheus verification, Terraform, release recovery and GitHub Actions |

See the [roadmap](ROADMAP.md) for acceptance criteria and remaining live checks.
