"""Run a disposable single-worker API and a native Prometheus on loopback."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
API = HERE.parents[1] / "apps/api"


def serve() -> None:
    """Child process with a private working directory and fresh storage."""
    import uvicorn

    from app import notifications
    from app.main import create_app
    from app.storage import migrate

    if not Path.cwd().name.startswith("cloudpulse-prom-"):
        raise SystemExit("Expected a temporary working directory.")
    url = f"sqlite:///{Path.cwd() / 'test.sqlite3'}"
    notifications.OUTBOX = Path.cwd() / "outbox"
    migrate(url)
    uvicorn.run(
        create_app(url),
        host="127.0.0.1",
        port=8105,
        proxy_headers=False,
        access_log=False,
        log_level="warning",
    )


def ready(process: subprocess.Popen, port: int, path: str, log: Path) -> None:
    for _ in range(200):
        if process.poll() is not None:
            raise SystemExit(f"Could not start service on port {port}.\n{log.read_text()[-2000:]}")
        conn = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", path)
            if conn.getresponse().status == 200:
                return
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.15)
    raise SystemExit(f"Timed out waiting for service on port {port}.")


def stop(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run(required: bool) -> None:
    for port in (8105, 9090):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
                probe.listen()
            except OSError as exc:
                raise SystemExit(f"Need a free localhost port {port}: {exc.strerror}") from None
    with TemporaryDirectory(prefix="cloudpulse-prom-") as directory, ExitStack() as stack:
        temp = Path(directory)
        api_log = temp / "api.log"
        prom_log = temp / "prometheus.log"
        env = dict(os.environ, PYTHONPATH=str(API), CLOUDPULSE_OBSERVABILITY="1")
        env.pop("CLOUDPULSE_SMTP_PORT", None)
        env["CLOUDPULSE_AUTH"] = "required" if required else "local"
        config = HERE / "prometheus.yml"
        check = [sys.executable, str(HERE / "verify.py"), "--api-log", str(api_log)]
        if required:
            key = temp / "admin"
            key.write_text(secrets.token_hex(32))
            key.chmod(0o600)
            env.update(
                CLOUDPULSE_ADMIN_TOKEN=key.read_text(),
                CLOUDPULSE_VIEWER_TOKEN=secrets.token_hex(32),
            )
            check.extend(["--admin-token-file", str(key)])
            auth = "    authorization:\n      credentials_file: " + json.dumps(str(key))
            content = config.read_text().replace(
                "    static_configs:", auth + "\n    static_configs:"
            )
            config = temp / "prometheus.yml"
            config.write_text(content)

        api = subprocess.Popen(
            [sys.executable, str(HERE / "smoke.py"), "--serve"],
            cwd=temp,
            env=env,
            stdout=stack.enter_context(api_log.open("w")),
            stderr=subprocess.STDOUT,
        )
        stack.callback(stop, api)
        ready(api, 8105, "/health", api_log)
        prom = subprocess.Popen(
            [
                "prometheus",
                f"--config.file={config}",
                "--web.listen-address=127.0.0.1:9090",
                "--storage.tsdb.path=data",
            ],
            cwd=temp,
            stdout=stack.enter_context(prom_log.open("w")),
            stderr=subprocess.STDOUT,
        )
        stack.callback(stop, prom)
        ready(prom, 9090, "/-/ready", prom_log)
        raise SystemExit(subprocess.run(check, cwd=temp).returncode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--required", action="store_true", help="Use temporary admin credentials.")
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        try:
            run(args.required)
        except FileNotFoundError as exc:
            raise SystemExit(f"Missing file or program: {exc.filename}") from None
