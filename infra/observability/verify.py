"""Verify a local trace and a real Prometheus scrape, without sending host telemetry."""

import argparse
import json
import re
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode

ROUTE = "/api/v1/analytics"
SERIES = (
    'cloudpulse_http_requests_total{job="cloudpulse",method="GET",'
    'route="/api/v1/analytics",status="422"}'
)


def request(
    port: int, path: str, status: int = 200, *, token: str | None = None
) -> tuple[dict, str | None]:
    connection = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        headers = {"Authorization": "Bearer " + token} if token else {}
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != status:
            raise SystemExit(f"Port {port} returned HTTP {response.status}. Expected {status}.")
        return json.loads(response.read(128 * 1024)), response.getheader("X-Trace-Id")
    finally:
        connection.close()


def sample(port: int, expression: str) -> float:
    path = "/api/v1/query?" + urlencode({"query": expression})
    result, _ = request(port, path)
    if result.get("status") != "success":
        raise SystemExit("Prometheus query failed.")
    matches = result["data"]["result"]
    return sum(float(row["value"][1]) for row in matches)


def logged(path: Path, trace: dict) -> bool:
    # A launcher may mix non-JSON startup messages in with structured request logs.
    with path.open("rb") as log:
        for line in log:
            if trace["trace_id"].encode() not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if (
                isinstance(event, dict)
                and event.get("event") == "http.request"
                and event.get("service") == "cloudpulse-api"
                and trace.items() <= event.items()
            ):
                return True
    return False


def verify(api_port: int, prometheus_port: int, api_log: Path | None, token: str | None) -> None:
    # The target must be up before taking a baseline. Do not mistake an old 422 for success.
    up = f'up{{job="cloudpulse",instance="127.0.0.1:{api_port}"}}'
    series = SERIES.replace("{", f'{{instance="127.0.0.1:{api_port}",')
    deadline = time.monotonic() + 20
    while sample(prometheus_port, up) != 1:
        if time.monotonic() >= deadline:
            raise SystemExit("Prometheus target is down. Check the API port and scrape settings.")
        time.sleep(1)
    before = sample(prometheus_port, series)
    _, trace_id = request(api_port, ROUTE + "?metric=invalid", 422, token=token)
    if not trace_id:
        raise SystemExit("Start the local API with CLOUDPULSE_OBSERVABILITY=1 and retry.")
    trace = None
    for _attempt in range(10):
        report, _ = request(api_port, "/api/v1/observability/traces", token=token)
        trace = next((r for r in report["traces"] if r["trace_id"] == trace_id), None)
        if trace:
            break
        time.sleep(0.1)
    if not trace or trace["route"] != ROUTE or trace["method"] != "GET" or trace["status"] != 422:
        raise SystemExit("The request has no matching local OpenTelemetry span.")
    print(f"HTTP 422 · trace {trace_id} · span {trace['span_id']}")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        after = sample(prometheus_port, series)
        if after > before:
            print(f"Prometheus saw the HTTP 422 counter increase from {before:g} to {after:g}.")
            if api_log:
                if not logged(api_log, trace):
                    raise SystemExit("No matching http.request JSON event in the API log.")
                print("The structured API log matches the local span.")
            return
        time.sleep(1)
    raise SystemExit("The counter did not advance. Check the Prometheus target.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=int, default=8105)
    parser.add_argument("--prometheus-port", type=int, default=9090)
    parser.add_argument("--api-log", type=Path, help="Match the span against raw API stdout.")
    parser.add_argument("--admin-token-file", type=Path, help="For CLOUDPULSE_AUTH=required.")
    args = parser.parse_args()
    if not all(1 <= port <= 65535 for port in [args.api_port, args.prometheus_port]):
        parser.error("Choose ports between 1 and 65535.")
    try:
        token = None
        if args.admin_token_file:
            token = args.admin_token_file.read_text(encoding="ascii").strip()
            if not re.fullmatch("[a-f0-9]{64}", token):
                parser.error("Expected a 64-character lowercase hex admin token.")
        verify(args.api_port, args.prometheus_port, args.api_log, token)
    except (HTTPException, OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(
            f"Check local API and Prometheus connections ({type(exc).__name__})."
        ) from None
