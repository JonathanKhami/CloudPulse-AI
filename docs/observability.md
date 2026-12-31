# Follow an API request through CloudPulse

The check sends one deliberately invalid request, `GET /api/v1/analytics?metric=invalid`. HTTP 422 means FastAPI rejected the filter as expected. The check correlates the response with an OpenTelemetry server span and a JSON log entry, then asks a running Prometheus server whether its error counter increased. This example leaves the dashboard's host error rate unchanged.

## Run the isolated check on your Mac

Complete the [local setup](../README.md#run-it-on-your-mac) once. Stop any services using ports 8105 and 9090. The check needs the native [Prometheus binary](https://prometheus.io/download/) on your `PATH`. On macOS you can install it with `brew install prometheus`. Leave the Homebrew service stopped.

From the repository root, run the two checks in sequence.

```sh
apps/api/.venv/bin/python infra/observability/smoke.py
apps/api/.venv/bin/python infra/observability/smoke.py --required
```

The first command tests local access. The second generates temporary admin and viewer keys and uses the admin key for both the scrape and the API requests. Both commands bind FastAPI and Prometheus to `127.0.0.1`. Each starts with a new SQLite database, an isolated outbox, a log and a Prometheus data directory. The API samples the machine running it. The script stops both processes and removes their temporary files on exit.

The [verification script](../infra/observability/verify.py) waits for the target to report `up = 1` and reads the initial counter. It requires an HTTP 422 with an `X-Trace-Id`, finds the same ID in the local trace list, and checks the method, route and status. After the next scrape, it verifies that the counter increased and matches the span fields against an `http.request` record in the API log. A missing match causes a nonzero exit.

### Results from the local integration check

CloudPulse API 0.7.0 and native Prometheus 2.53.3 on Linux produced the following results. Both responses matched their OpenTelemetry spans and structured log entries. Each run used a fresh Prometheus data directory. The identifiers change on every run.

| Mode | HTTP | Trace ID | Span ID | Scraped 422 counter |
| --- | --- | --- | --- | --- |
| Local | 422 | `e2c5e62d423cdd9a2b37b9812b4c4a3f` | `f03f5f3b74fbc1b3` | 0 → 1 |
| Required | 422 | `9b4d1a1f8fe08329b17512e83b9dd2df` | `8c0af85a6709fbc2` | 0 → 1 |

The API tests also cover disabled tracing, rejected requests, private values, an unhandled HTTP 500, span eviction and restarts. Run them without a Prometheus installation.

```sh
cd apps/api
.venv/bin/python -m pytest -q tests/test_observability.py
```

## Inspect a running API

- `GET /metrics` exposes the request count and duration histogram for one API worker. These metrics are available even when tracing is off. The dashboard uses `/api/v1/metrics` for machine readings.
- Set `CLOUDPULSE_OBSERVABILITY=1` before starting the API to enable local OpenTelemetry spans, JSON request logs on stdout and the `X-Trace-Id` response header. For example, run `CLOUDPULSE_OBSERVABILITY=1 python3 scripts/dev.py --api-port 8105`.
- `GET /api/v1/observability/traces` returns the latest 100 completed spans, newest first. When tracing is off it returns `{"enabled":false,"traces":[]}`. Neither telemetry reader records its own requests.
- Spans and counters reset on restart. The service starts new trace IDs and keeps traces in memory. Its request logs include the IDs, UTC time, method, route template, status, duration, service and version. They omit raw paths, query parameters, headers, bodies, IPs and exception messages. Control access and retention separately for captured stdout and Prometheus storage.

The [sample configuration](../infra/observability/prometheus.yml) scrapes port 8105 every five seconds. For manual inspection, start Prometheus in a second Terminal from the repository root. The data directory printed by this command is yours to remove after stopping Prometheus.

```sh
store="$(mktemp -d)"
echo "$store"
prometheus --config.file=infra/observability/prometheus.yml \
  --web.listen-address=127.0.0.1:9090 --storage.tsdb.path="$store"
```

In another Terminal, run `python3 infra/observability/verify.py` to check the span and the counter. Add `--api-log /path/to/api.log` to check a file containing raw API stdout. To inspect the series manually, open [Prometheus](http://127.0.0.1:9090) and run this query.

```promql
cloudpulse_http_requests_total{job="cloudpulse",method="GET",route="/api/v1/analytics",status="422"}
```

## Protect the readers

Local mode requires a loopback client and a permitted host and origin. In `CLOUDPULSE_AUTH=required` mode, anonymous requests to either reader return 401 and viewers receive 403. Use an admin bearer token for the scraper. Keep both services on loopback or behind the [private tunnel](aws.md), with the Prometheus listener restricted to loopback. The deployment does not provision a Prometheus server. Tracing requires an explicit opt-in at API startup.

For an authenticated scrape, make a private copy of the sample configuration. Set the target to the actual loopback port and add this block under the `cloudpulse` job at the same indentation as `metrics_path`.

```yaml
    authorization:
      type: Bearer
      credentials_file: /absolute/private/path/cloudpulse_admin
```

The token grants full administrator access. Only use a trusted scraper. Keep the token file outside Git and restrict its permissions to the service account. When using the verifier, supply `--admin-token-file /absolute/private/path/cloudpulse_admin` and select the same target with `--api-port`. The verifier sends the credential only to the loopback API. It queries Prometheus without credentials.
