# CloudPulse AI

CloudPulse AI monitors one computer, detects sustained performance problems and explains incidents with citations. Explore a live host or replay an outage safely on a fictional service.

**Phase 5 · Read-only troubleshooting assistant**

The React dashboard and FastAPI backend run locally with SQLite. The incident engine evaluates configurable rules, Isolation Forest highlights unusual readings, and the assistant retrieves evidence for an incident report. PostgreSQL with pgvector and a local language model are optional. The default setup needs no Docker, cloud account or paid API key.

[Architecture and interview walkthrough](docs/architecture.md) · [API reference](apps/api/README.md) · [Assistant guide](docs/assistant.md) · [Model evaluation](docs/evaluation.md) · [Disk forecast](docs/forecast.md) · [Database guide](docs/database.md) · [Email previews](docs/notifications.md) · [Eight-phase roadmap](ROADMAP.md)

## Run it on your Mac

Use Node.js 24 with npm, Python 3.12 or 3.13 and Git. If CloudPulse is running, press **Ctrl+C** in its Terminal window first. Wait for the `%` prompt before pasting commands. You can also press **⌘T** to open a new Terminal tab.

**Updating your Phase 4 Git clone** keeps the same SQLite history and settings. The directory name can stay the same.

```sh
cd ~/Downloads/cloudpulse-ai-phase-4 && git pull --ff-only && python3 scripts/dev.py --open-assistant
```

**For a fresh install**, run these commands instead.

```sh
cd ~/Downloads &&
git clone https://github.com/JonathanKhami/CloudPulse-AI.git cloudpulse-ai-phase-5 &&
cd cloudpulse-ai-phase-5 &&
python3 scripts/dev.py --setup --open-assistant
```

Setup installs the pinned packages, creates a Python virtual environment and applies database migrations. Keep Terminal open. With `--open-assistant`, the launcher checks that the example is available through the dashboard and opens [AI Assistant](http://127.0.0.1:3000/#assistant). Without that flag, open [Overview](http://127.0.0.1:3000) yourself. Allow five seconds for the first CPU reading.

A fresh copy starts with an empty history. Your previous folder stays intact. To bring over an existing SQLite database, follow the [optional transfer instructions](docs/database.md#transfer-an-earlier-sqlite-database) **before** the first launch. For a checkout in another folder, run the update commands there. Use `--setup` to install missing dependencies.

Press **Ctrl+C** in Terminal to stop both services. Next time, run the following from the project directory.

```sh
python3 scripts/dev.py
```

The same commands work from the project root on Linux with Python venv support. In Windows PowerShell use `py -3.13` in place of `python3`. The read-only process list requires macOS or Linux.

### If AI Assistant still says “Planned for Phase 5”

That screen belongs to the older dashboard. An old tab or a server running from a previous download can keep showing it. The assistant example works without Ollama.

To try a separate copy without changing the previous folder or its history, open a new Terminal tab and run the following once. The new copy has its own empty history.

```sh
cd ~/Downloads &&
git clone --branch main https://github.com/JonathanKhami/CloudPulse-AI.git CloudPulse-Assistant &&
cd CloudPulse-Assistant &&
python3 scripts/dev.py --setup --port 3005 --api-port 8105 --open-assistant
```

Wait for **AI Assistant ready** in Terminal. Open [the assistant on port 3005](http://127.0.0.1:3005/#assistant) if the browser didn't open automatically. Look for **Example → Service outage** and **Timeline**. To restart this copy later, run `cd ~/Downloads/CloudPulse-Assistant && python3 scripts/dev.py --port 3005 --api-port 8105 --open-assistant`.

## Investigate a service outage

Open [AI Assistant](http://127.0.0.1:3000/#assistant). The **Example** shows a simulated outage on `worker-sandbox` and works immediately.

1. Click **How long did it last?** The first failed check came at 09:00:00 UTC. The alert opened two seconds later and closed after 13 more seconds. That gives 15 seconds from the first breach to closure.
2. Open citation **2**. Check that the log says two consecutive readings triggered the alert. Compare this observation with the possible causes, which come from the troubleshooting guide. A log confirming a failed check cannot identify the root cause by itself.
3. Ask **What should I check?** Download the Markdown report to keep its timeline and sources. For your own cases, open a saved incident in **Incidents** or **Failure Simulator** and select **Ask assistant**.
4. To try **Draft with local AI**, follow the [optional Ollama setup](docs/assistant.md#optional-local-ai-drafting-on-a-mac). The model selects a summary, a possible explanation and a check from approved sentences. CloudPulse validates each choice and attaches the original citations. If the model is unavailable or returns an invalid draft, the evidence report remains available.

![CloudPulse AI Assistant showing a cited report for a simulated outage and its five sources](docs/assistant.png)

The screenshot shows an optional local AI draft tested with SmolLM2 135M through llama.cpp and PostgreSQL with pgvector. The default evidence report works without a model.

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

Choose **Local host** and open **Incidents** to review your actual computer's alerts. These rules are independent of sandbox rules. The source menu remembers your choice within the tab.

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

![Simulated data view with server health, charts, example incidents and infrastructure](docs/overview.png)

The screenshot shows the simulated fleet. The browser generates all its readings and incidents. The API connection indicator checks a running service. The separate Failure Simulator uses the local API and its own sandbox history.

## Where the data goes

The FastAPI service reads local operating system counters every five seconds with psutil. SQLAlchemy writes host and API metrics to the selected database. React loads existing samples over HTTP and adds new ones from a WebSocket. The frontend flags stale data and reconnects after a dropped stream. Recharts displays the most recent measurements available for the chosen window.

- **SQLite** is the default. History lives in `apps/api/.data/metrics.sqlite3`. Each new sample removes records more than seven days older than the newest observation. Larger time windows use at most 360 representative stored points per history query, so brief peaks can be missed.
- **PostgreSQL** is available with Docker Desktop. Stop the app, start Docker Desktop and run `python3 scripts/dev.py --postgres` after setup. Use that flag each time you want this database. It has a separate history. From the project root, `docker compose stop db` stops the database while keeping its data.
- **Incident records** persist in the selected database. Each source retains up to 100 incidents and 500 events. The latest 30 email previews per source stay in the local `apps/api/.data/outbox` directory. The email archive is shared across databases within the same installation.
- **Process snapshots** stay in memory. The service reads accessible processes owned by its user, including short names, IDs, CPU usage and resident memory. It excludes arguments, environment variables and file contents. It cannot stop processes or decide whether an app is safe.
- **Local access** relies on loopback and same-origin checks. Other programs on the same machine can access the API. Use a trusted computer and keep these development servers private. Keep the generated `.env`, databases and screenshots with real process names out of source control.

## Verify your installation

With the app running, open [API health](http://127.0.0.1:8100/health), [metrics history](http://127.0.0.1:8100/api/v1/metrics?host=local&window=15m) or the [interactive API docs](http://127.0.0.1:8100/docs). The health response reports whether FastAPI is running. Check the timestamps in history to confirm collection. Restart with the same database and confirm earlier readings remain.

Run the automated checks from the project root in a second Terminal after setup.

```sh
(cd apps/api && .venv/bin/python -m pytest && .venv/bin/ruff check . ../../scripts && .venv/bin/ruff format --check . ../../scripts)
(cd apps/web && npm test && npm run lint && npm run build)
(cd apps/web && npx playwright install chromium && npm run test:e2e)
```

The default API tests use temporary SQLite files. See the [database guide](docs/database.md) to exercise PostgreSQL too. Browser tests start Vite on port 3200 and a disposable FastAPI service on port 8210 with a temporary SQLite database and inbox. They use real incident routes for the timed outage and controlled responses for connection failures. The normal installation and its credentials remain separate.

## Troubleshooting

- **Port already in use** — stop the previous launcher or run `python3 scripts/dev.py --port 3100 --api-port 8110` and open [http://127.0.0.1:3100](http://127.0.0.1:3100). The API links above then use port 8110.
- **Local metrics unavailable** — check Terminal for startup errors. Run `python3 scripts/dev.py --setup` again if dependencies changed. The dashboard can still show the simulated fleet.
- **Only simulated data is available** — open the local URL on the same computer that runs the launcher. A shared preview cannot read your Mac. The old standalone HTML demo has no live collector.
- **Missing measurements** — CPU and network rates need two readings. Some OS counters or processes may be inaccessible. Permission changes and administrator access are unnecessary for normal use.

## Project layout

| Location | Responsibility |
| --- | --- |
| `scripts/dev.py` | Setup, migrations, local servers and shutdown |
| `apps/api/app` | Collector, alert engine, anomaly detector, evaluation, disk forecast, cited incident reports and API routes |
| `apps/api/migrations` | Versioned database schema |
| `apps/web/src/features` | React and TypeScript views for local readings, the demo fleet, simulator, model evaluation and assistant |
| `apps/web/src/data` and `hooks` | Runtime validation, timeline merging, live subscriptions and demo generation |
| `apps/api/tests`, `apps/web/tests` | API, database and browser checks |

Phase 6 will cover cloud costs, reliability analytics and CSV exports. See the [roadmap](ROADMAP.md) for acceptance criteria.
