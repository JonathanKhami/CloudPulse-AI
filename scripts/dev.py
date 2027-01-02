"""Start the local API and dashboard together. Stop both with Ctrl+C."""

import argparse
import errno
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps" / "api"
WEB = ROOT / "apps" / "web"
WINDOWS = os.name == "nt"
PYTHON = API / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
PAGES = {
    "assistant": "AI Assistant",
    "costs": "Cost Optimization",
    "devices": "Devices",
    "deployments": "Deployments",
}


def check_port(
    service: str, host: str, port: int, *, fallback: bool = False, avoid: int = 0
) -> int:
    """Catch an older running copy before setup, migrations or printing links."""
    with socket.socket() as sock:
        if not WINDOWS:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            sock.listen()
            return sock.getsockname()[1]
        except OSError as error:
            if fallback and error.errno == errno.EADDRINUSE:
                alternative = check_port(service, host, 0)
                if alternative == avoid:
                    # Never let a fallback claim the second service's requested port.
                    alternative = check_port(service, host, 0)
                if alternative != avoid:
                    print(f"Port {port} is busy. Using {alternative} for the demo {service}.")
                    return alternative
            sys.exit(
                f"Cannot start the {service} on port {port} ({error.strerror}). "
                "If CloudPulse is already running, press Ctrl+C in its Terminal and retry, "
                "or choose different ports with --port and --api-port."
            )


def local_json(port: int, path: str, *, body: bytes | None = None) -> dict:
    """Probe loopback directly, ignoring system proxies and redirects."""
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        if body is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            return {}
        data = json.loads(response.read(65536))
        return data if isinstance(data, dict) else {}
    except (HTTPException, OSError, ValueError):
        return {}
    finally:
        connection.close()


def wait_for_api(process: subprocess.Popen, port: int, version: str) -> None:
    """Avoid exposing a dashboard URL while Python is still importing libraries."""
    print(f"Waiting for the local API on port {port}. First startup can take a minute…", flush=True)
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if (code := process.poll()) is not None:
            sys.exit(f"FastAPI exited with code {code} during startup. Check the logs above.")
        health = local_json(port, "/health")
        if health.get("status") == "ok" and health.get("service") == "cloudpulse-api":
            if health.get("version") != version:
                sys.exit(f"The local API version does not match the dashboard (v{version}).")
            print("API ready. Starting the dashboard…", flush=True)
            return
        time.sleep(0.25)
    sys.exit(
        f"The local API on port {port} was not ready after 120 seconds. "
        "Check the logs above and retry with --setup."
    )


def page_ready(port: int, page: str) -> bool:
    """Verify Vite can serve the chosen example without touching user data."""
    if (
        page in ("devices", "deployments", "simulator", "overview")
        or os.getenv("CLOUDPULSE_AUTH") == "required"
    ):
        session = local_json(port, "/api/v1/auth/session")
        return session.get("required") is True or session.get("role") == "admin"
    if page == "costs":
        data = local_json(port, "/api/v1/costs/report", body=b'{"source":"example"}')
        return data.get("source") == "example" and bool(data.get("daily"))
    data = local_json(port, "/api/v1/assistant/example/incidents")
    incidents = data.get("incidents")
    return (
        data.get("source") == "example"
        and isinstance(incidents, list)
        and any(isinstance(item, dict) and item.get("id") for item in incidents)
    )


def stop(process: subprocess.Popen) -> None:
    # npm starts a shell and Vite. Stopping just npm can leave port 3000 occupied.
    if WINDOWS:
        if process.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                check=False,
            )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if WINDOWS:
            process.kill()
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def setup(npm: str, *, reinstall_web: bool = True) -> None:
    """Install only pinned project dependencies in the project directory."""
    if sys.version_info < (3, 12):  # noqa: UP036 - checked before creating the venv
        sys.exit("Python 3.12 or newer is required.")
    # npm ci replaces node_modules. Don't disturb a working dashboard to add Python packages.
    if reinstall_web or not (WEB / "node_modules/vite/package.json").is_file():
        print("Installing dashboard dependencies…", flush=True)
        subprocess.run([npm, "ci"], cwd=WEB, check=True)
    print("Installing API dependencies…", flush=True)
    if not PYTHON.is_file():
        subprocess.run([sys.executable, "-m", "venv", ".venv"], cwd=API, check=True)
    subprocess.run(
        [PYTHON, "-m", "pip", "install", "-r", "requirements-dev.txt"],
        cwd=API,
        check=True,
    )


def start_postgres() -> None:
    if not shutil.which("docker"):
        sys.exit("Start Docker Desktop first, or omit --postgres to use local SQLite.")
    # Never replace the password of an existing volume.
    env_file = ROOT / ".env"
    if not env_file.exists() and not os.environ.get("POSTGRES_PASSWORD"):
        fd = os.open(env_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(f"POSTGRES_PASSWORD={secrets.token_hex(32)}\n")
    subprocess.run(["docker", "compose", "up", "-d", "--wait", "db"], cwd=ROOT, check=True)


def dependencies_ready() -> bool:
    if not (WEB / "node_modules/vite/package.json").is_file() or not PYTHON.is_file():
        return False
    return (
        subprocess.run(
            [
                PYTHON,
                "-c",
                "from importlib.util import find_spec\n"
                "deps = ('fastapi', 'uvicorn', 'psutil', 'sqlalchemy', 'alembic', 'websockets', "
                "'sklearn', 'numpy', 'pandas', 'opentelemetry.sdk', 'prometheus_client')\n"
                "raise SystemExit(any(find_spec(m) is None for m in deps))",
            ],
            cwd=API,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def show_page(port: int, page: str) -> None:
    url = f"http://127.0.0.1:{port}/#{page}"
    title = {"simulator": "Demo", "overview": "Dashboard", **PAGES}[page]
    print(f"{title} ready · {url}", flush=True)
    print("Keep this window open. Press Ctrl+C to stop CloudPulse.", flush=True)
    if page == "overview":
        return
    if page == "simulator":
        print("Click Start simulation to try the 15-second sandbox outage.", flush=True)
    try:
        opened = webbrowser.open_new_tab(url)
    except (webbrowser.Error, OSError):
        opened = False
    if not opened:
        print("Open the link above in your browser.", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host",
        choices=("127.0.0.1", "0.0.0.0"),
        default="127.0.0.1",
        help="Vite host only",
    )
    parser.add_argument("--setup", action="store_true", help="Install dependencies before starting")
    parser.add_argument(
        "--observe", action="store_true", help="Enable request traces and JSON logging"
    )
    opening = parser.add_mutually_exclusive_group()
    opening.add_argument(
        "--demo",
        dest="page",
        action="store_const",
        const="simulator",
        help="Open the temporary local sandbox. Install missing dependencies on first use.",
    )
    for page, title in PAGES.items():
        opening.add_argument(
            f"--open-{page}",
            dest="page",
            action="store_const",
            const=page,
            help=f"Open {title} in your browser after the example is available",
        )
    parser.add_argument(
        "--postgres",
        action="store_true",
        help="Start and use local PostgreSQL via Compose",
    )
    parser.add_argument("--port", type=int, default=3000, help="Dashboard port")
    parser.add_argument("--api-port", type=int, default=8100, help="Local API port")
    args = parser.parse_args()
    if (
        not all(1 <= port <= 65535 for port in (args.port, args.api_port))
        or args.port == args.api_port
    ):
        parser.error("Select two different port numbers between 1 and 65535.")
    demo = args.page == "simulator"
    preview = args.host != "127.0.0.1" or os.getenv("CLOUDPULSE_PREVIEW") == "1"
    if demo and (preview or args.postgres):
        parser.error("--demo uses loopback and temporary SQLite. Omit --host and --postgres.")
    if args.page and preview:
        parser.error(f"--open-{args.page} requires a local dashboard. Omit --host 0.0.0.0.")
    version = json.loads((WEB / "package.json").read_text(encoding="utf-8"))["version"]
    print(f"CloudPulse AI v{version} · {ROOT}", flush=True)
    if args.observe:
        os.environ["CLOUDPULSE_OBSERVABILITY"] = "1"
    args.port = check_port("dashboard", args.host, args.port, fallback=demo, avoid=args.api_port)
    args.api_port = check_port("API", "127.0.0.1", args.api_port, fallback=demo, avoid=args.port)
    os.environ["CLOUDPULSE_API_PORT"] = str(args.api_port)

    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not npm or not shutil.which("node"):
        sys.exit("Install Node.js 24 with npm, then reopen your terminal.")
    ready = not args.setup and dependencies_ready()
    if args.setup or (demo and not ready):
        setup(npm, reinstall_web=args.setup)
        ready = dependencies_ready()
    if not ready:
        sys.exit("Run python3 scripts/dev.py --setup to install or update project dependencies.")

    if args.postgres:
        start_postgres()
        os.environ["CLOUDPULSE_DB"] = "postgres"
    if args.host == "0.0.0.0":
        os.environ["CLOUDPULSE_PREVIEW"] = "1"
    if demo:
        os.environ["CLOUDPULSE_DEMO"] = "1"
        os.environ.pop("CLOUDPULSE_REVISION", None)
        print("Temporary demo · No host sampling. Demo history clears when you stop.", flush=True)
    else:
        os.environ.pop("CLOUDPULSE_DEMO", None)
        subprocess.run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=API, check=True)
        print("The API records local system metrics. Process lists stay in memory.", flush=True)
    print("Starting CloudPulse AI · Stop with Ctrl+C", flush=True)
    servers = {
        "FastAPI": (
            API,
            [PYTHON, "-m", "app.demo", "--port", str(args.api_port)]
            if demo
            else [
                PYTHON,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(args.api_port),
                "--log-level",
                "warning",
                "--no-proxy-headers",
                "--no-access-log",
            ],
        ),
        "Vite": (
            WEB,
            [npm, "run", "dev", "--", "--host", args.host, "--port", str(args.port)],
        ),
    }
    processes = {}
    # Isolate each server tree so the launcher owns shutdown on Ctrl+C or SIGTERM.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        for name, (directory, command) in servers.items():
            processes[name] = subprocess.Popen(
                command,
                cwd=directory,
                start_new_session=not WINDOWS,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0,
            )
            if name == "FastAPI":
                wait_for_api(processes[name], args.api_port, version)
        deadline = time.monotonic() + 60
        pending = args.page or (None if preview else "overview")
        while True:
            for name, process in processes.items():
                if (code := process.poll()) is not None:
                    print(
                        f"{name} exited with code {code}. Stopping the other server.",
                        file=sys.stderr,
                    )
                    return code
            if pending:
                if page_ready(args.port, pending):
                    show_page(args.port, pending)
                    pending = None
                elif time.monotonic() >= deadline:
                    print(
                        f"Dashboard did not respond on port {args.port} in 60 seconds. "
                        "Check the logs above.",
                        flush=True,
                    )
                    pending = None
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nStopping CloudPulse AI…")
        return 0
    except OSError as error:
        print(f"Failed to start {name}: {error}", file=sys.stderr)
        return 1
    finally:
        for process in reversed(processes.values()):
            stop(process)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(f"Setup failed ({error.returncode}). See the command output above.")
