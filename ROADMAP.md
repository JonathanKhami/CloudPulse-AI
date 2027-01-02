# CloudPulse AI roadmap

**Version 0.8.0** includes Phases 1–6, the local and automated parts of Phase 7 and the Phase 8 [security review](docs/security.md), [test suite](.github/workflows/ci.yml) and [portfolio walkthrough](docs/demo.md). Live AWS deployment and rollback remain open. The free release rehearsal runs entirely in the browser.

Each section lists the checks that show a phase is complete. Keep simulated and observed data distinguishable throughout the project. Report measurements only when someone can reproduce them.

## Phase 1 · Project foundation and dashboard

- Follow the README to install and run the Vite frontend and FastAPI service from the monorepo. The demo works locally without paid keys or cloud resources.
- Open Overview on desktop and mobile. Verify that the sidebar collapses, navigation works, and future features identify their planned phase.
- Watch clearly labeled simulated samples update in the browser. Change the time range, inspect tooltips on CPU, memory, network and response time charts, and check that filters affect the intended data.
- Inspect the server health cards, recent incidents and infrastructure status table. Verify that the controls work and empty results have a clear recovery path.
- Confirm that `GET /health` returns HTTP 200. Inspect the FastAPI documentation for `/api/v1/metrics` and verify that the browser demo runs independently of this route.
- Check the PostgreSQL Docker Compose configuration, run the automated tests, build the frontend and visually inspect the dashboard in a browser.

## Phase 2 · Backend, database and real-time monitoring

- Sample the machine running FastAPI every five seconds. Show CPU, memory, root disk usage, network rates and uptime alongside API health, latency and error rate. Mark missing readings as unavailable.
- Show a read-only process list for the current user with short names, process IDs, CPU and resident memory. Keep only the latest snapshot in memory. Exclude command lines, file paths, account names and environment variables.
- Apply Alembic migrations to SQLite by default or local PostgreSQL by choice. Verify that SQLAlchemy preserves host metrics across restarts and removes samples older than seven days relative to the newest observation.
- Request a fresh local sample and query history through the versioned REST API. Test rate limits, invalid inputs, host filters and time boundaries.
- Restrict telemetry to local clients. Test that HTTP and WebSocket requests from other browser origins are rejected.
- Stream new readings over a WebSocket. Check stale data, disconnects and recovery. Switch between local and demo views and verify that simulated samples never enter storage.

## Phase 3 · Failure simulator and incident management

Use the [15-second walkthrough](README.md#try-a-15-second-outage) to repeat the detection and resolution test. The API uses separate rule sets for real host observations and sandbox readings. The email integration uses a local archive and an optional loopback SMTP receiver.

- Trigger CPU spikes, memory pressure, latency, API errors and outages from the dashboard in an isolated demo environment. Verify automatic expiry and test that external and production targets are unreachable.
- Make alert thresholds configurable. Verify that a sustained breach opens one incident with severity, status and resolution history, without duplicate alerts.
- Add a log explorer. Filter by service, time and severity to find the records associated with a simulated incident.
- Test email or Slack notifications with a controlled destination. Use a timed scenario to verify mean time to detect and mean time to resolve against recorded event timestamps.

## Phase 4 · Machine learning anomaly detection

Follow the [dashboard walkthrough](README.md#compare-anomaly-detection-with-alert-rules), reproduce the [labeled evaluation](docs/evaluation.md) and review the [forecast checks](docs/forecast.md).

- Prepare infrastructure samples with pandas and NumPy. Train a scikit-learn Isolation Forest and document the features, data source and training window.
- Score incoming observations and display severity with the anomaly score. Demonstrate how an unusual observation relates to the underlying readings.
- Evaluate the model and Phase 3 threshold rules on the same held-out, labeled time window. Report precision, recall and F1 with reproducible code, labeling assumptions and examples of missed or false alerts.
- Forecast when disk usage may reach a configured threshold. Check predictions against later observations and withhold estimates when the trend is too uncertain.

## Phase 5 · AI troubleshooting assistant and retrieval-augmented generation (RAG)

Use the [worked example](docs/assistant.md#try-a-known-incident) to verify citations. The assistant supports an optional local language model and in-memory retrieval on SQLite. Run the [PostgreSQL tests](docs/database.md) to exercise pgvector.

- Index approved logs, incident history and documentation with pgvector. Verify that a known incident retrieves the relevant passages.
- Use a backend LLM API to draft an incident report with a timeline, impact, likely root causes and troubleshooting steps. Distinguish observations from hypotheses and link each finding to supporting evidence.
- Test missing evidence, misleading instructions embedded in logs and API failures. The assistant should flag uncertainty, protect secrets and have no ability to modify infrastructure.

## Phase 6 · Cloud cost optimization and analytics

Reproduce the [cost example](docs/costs.md) and [analytics report](docs/analytics.md). Cost Explorer CSV imports run locally. The example fixtures are synthetic. No live AWS connection is required.

- Import authorized AWS spending data, reconcile daily and monthly views with the source, and identify underused resources using utilization history.
- Estimate potential savings and forecast spending and resource utilization from historical trends. Show assumptions and compare forecasts with actual results over a later period.
- Generate historical performance, service reliability and incident frequency reports. Confirm that exported CSV rows match the selected filters and date range.

## Phase 7 · AWS deployment, Terraform and CI/CD

The [access checks](docs/access.md), [device guide](docs/devices.md), [Prometheus exercise](docs/observability.md) and [AWS runbook](docs/aws.md) cover local verification. Terraform tests use mock resources. The release script is tested with simulated host commands. Neither provisions AWS.

**Pending live verification** requires an approved account and cost review, a reviewed real Terraform plan, production environment protection, a successful release through GitHub Actions, verification of health and timeline events, and a rollback on a disposable stack followed by cleanup.

- Require authentication and role-based access before exposing monitoring beyond localhost. Verify that unauthorized clients cannot read metrics or use restricted actions.
- Monitor multiple authorized devices. Confirm that each device has a distinct identity, history and connection status.
- Build Docker images and define the AWS environment with Terraform. Review the plan and expected costs before provisioning. Document how to remove the resources.
- Use GitHub Actions to test changes, block deployment when checks fail and deploy an approved build to AWS. Verify health checks and rehearse rollback.
- Add deployment and rollback events to the monitoring timeline. Check that each event links to the correct service, revision and timestamp.
- Follow a test request through structured logs and OpenTelemetry traces. Verify that Prometheus collects service metrics and that a controlled failure is visible.

An optional public service status page requires a separate decision before publishing anything. Review which service summaries are safe to share and keep internal telemetry private.

## Phase 8 · Security review, testing, documentation and portfolio polish

- Review authorization, input validation, credentials, dependencies, assistant access and simulator isolation. Add regression tests for discovered issues and document remaining risks.
- Run unit, integration and end-to-end tests from a clean checkout. Verify keyboard navigation, responsive layouts and recovery from unavailable services.
- Update the README, architecture diagram, API reference and demo walkthrough. Include screenshots, reproducible evaluation results, engineering trade-offs and known limitations. Check that portfolio materials contain no secrets or private data.
