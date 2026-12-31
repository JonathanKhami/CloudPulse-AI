"""Exercise the built deployment image on an ephemeral loopback port, without AWS."""

import argparse
import json
import os
import re
import secrets
import subprocess
import time
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie


def check(condition: bool, explanation: str) -> None:
    if not condition:
        raise RuntimeError(explanation)


def exercise(port: int, revision: str, admin: str, viewer: str) -> None:
    def request(
        path: str,
        expected: int = 200,
        *,
        method: str = "GET",
        token: str = "",
        cookie: str = "",
        payload: dict | None = None,
    ) -> tuple[bytes, dict[str, str]]:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if cookie:
            headers["Cookie"] = cookie
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request(method, path, json.dumps(payload) if payload else None, headers)
            response = conn.getresponse()
            data = response.read()
            check(
                response.status == expected,
                f"{method} {path} returned {response.status}",
            )
            return data, {k.lower(): v for k, v in response.getheaders()}
        finally:
            conn.close()

    deadline = time.monotonic() + 90
    while True:
        try:
            health = json.loads(request("/health")[0])
            break
        except (OSError, HTTPException):
            if time.monotonic() >= deadline:
                raise TimeoutError("Deployment did not become ready") from None
            time.sleep(1)
    check(
        health["revision"] == revision and health["status"] == "ok",
        "Unexpected revision",
    )
    html, headers = request("/")
    check("frame-ancestors 'none'" in headers["content-security-policy"], "CSP missing")
    script = re.search(r'src="(/assets/[^"]+\.js)"', html.decode())
    if not script:
        raise RuntimeError("Missing dashboard entry point")
    request(script[1])
    request("/pulse.svg")
    request("/api/v1/metrics", 401)
    request("/metrics", 401)
    request("/docs", 404, token=admin)
    login, headers = request("/api/v1/auth/login", method="POST", token=viewer)
    check(json.loads(login)["role"] == "viewer", "Unexpected session role")
    session = SimpleCookie(headers["set-cookie"])["cloudpulse_session"]
    check(
        session["httponly"] and session["samesite"] == "strict",
        "Unsafe cookie settings",
    )
    cookie = session.OutputString(attrs=[])
    request("/api/v1/metrics", cookie=cookie)
    request("/api/v1/devices", cookie=cookie)
    request("/api/v1/devices", 403, method="POST", cookie=cookie, payload={"name": "demo"})
    request("/api/v1/auth/logout", 204, method="POST", cookie=cookie)
    request("/api/v1/metrics", 401, cookie=cookie)
    request(
        "/api/v1/releases",
        201,
        method="POST",
        token=admin,
        payload={"action": "deploy", "revision": revision},
    )
    history = json.loads(request("/api/v1/releases", token=admin)[0])
    check(history["events"][0]["revision"] == revision, "Release event missing")
    _, rejected = request("/api/v1/analytics?metric=invalid", 422, token=admin)
    traces = json.loads(request("/api/v1/observability/traces", token=admin)[0])
    check(
        any(
            row["trace_id"] == rejected["x-trace-id"] and row["status"] == 422
            for row in traces["traces"]
        ),
        "Trace missing",
    )
    metrics = request("/metrics", token=admin)[0]
    check(b"cloudpulse_http_requests_total" in metrics, "No metrics")
    print("Image passed health, assets, access, session, release, trace and metrics checks.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    args = parser.parse_args()
    revision = secrets.token_hex(20)
    admin, viewer = secrets.token_hex(32), secrets.token_hex(32)
    env = {
        **os.environ,
        "CLOUDPULSE_ADMIN_TOKEN": admin,
        "CLOUDPULSE_VIEWER_TOKEN": viewer,
    }
    container = subprocess.check_output(
        [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--publish",
            "127.0.0.1::8100",
            "--env",
            "CLOUDPULSE_ADMIN_TOKEN",
            "--env",
            "CLOUDPULSE_VIEWER_TOKEN",
            "--env",
            "CLOUDPULSE_REVISION=" + revision,
            args.image,
        ],
        text=True,
        env=env,
    ).strip()
    try:
        address = subprocess.check_output(["docker", "port", container, "8100/tcp"], text=True)
        check(address.startswith("127.0.0.1:"), "Unexpected port binding")
        exercise(int(address.strip().split(":")[1]), revision, admin, viewer)
    finally:
        subprocess.run(["docker", "stop", container], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
