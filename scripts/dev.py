"""Start the local API and dashboard together. Stop both with Ctrl+C."""

import argparse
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


def check_port(service: str, host: str, port: int) -> None:
    """Catch an older running copy before setup, migrations or printing links."""
    with socket.socket() as sock:
        if not WINDOWS:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            sock.listen()
        except OSError as error:
            sys.exit(
                f"Cannot start the {service} on port {port} ({error.strerror}). "
                "If CloudPulse is already running, press Ctrl+C in its Terminal and retry, "
                "or choose different ports with --port and --api-port."
            )


def assistant_ready(port: int) -> bool:
    """Check the built-in example without accessing local incidents or a model."""
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/api/v1/assistant/example/incidents")
        response = connection.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(65536))
        if not isinstance(data, dict) or data.get("source") != "example":
            return False
        incidents = data.get("incidents")
        return isinstance(incidents, list) and any(
            isinstance(item, dict) and item.get("id") for item in incidents
        )
    except (HTTPException, OSError, ValueError):
        return False
    finally:
        connection.close()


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


def setup(npm: str) -> None:
    """Install only pinned project dependencies in the project directory."""
    if sys.version_info < (3, 12):  # noqa: UP036 - checked before creating the venv
        sys.exit("Python 3.12 or newer is required.")
    print("Installing dashboard dependencies…", flush=True)
    subprocess.run([npm, "ci"], cwd=WEB, check=True)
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
        "--open-assistant",
        action="store_true",
        help="Open AI Assistant in your browser after the example is available",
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
    if args.open_assistant and (args.host != "127.0.0.1" or os.getenv("CLOUDPULSE_PREVIEW") == "1"):
        parser.error("--open-assistant requires a local dashboard. Omit --host 0.0.0.0.")
    version = json.loads((WEB / "package.json").read_text(encoding="utf-8"))["version"]
    print(f"CloudPulse AI v{version} · {ROOT}", flush=True)
    check_port("dashboard", args.host, args.port)
    check_port("API", "127.0.0.1", args.api_port)
    os.environ["CLOUDPULSE_API_PORT"] = str(args.api_port)

    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not npm or not shutil.which("node"):
        sys.exit("Install Node.js 24 with npm, then reopen your terminal.")
    if args.setup:
        setup(npm)
    if not (WEB / "node_modules/vite/package.json").is_file():
        sys.exit("Frontend dependencies are missing. Run 'npm ci' in apps/web.")
    if (
        not PYTHON.is_file()
        or subprocess.run(
            [
                PYTHON,
                "-c",
                "import sys, fastapi, uvicorn, psutil, sqlalchemy, alembic, websockets\n"
                "from importlib.util import find_spec\n"
                "sys.exit(any(find_spec(m) is None for m in ('sklearn', 'numpy', 'pandas')))",
            ],
            cwd=API,
            stderr=subprocess.DEVNULL,
        ).returncode
    ):
        sys.exit("Run python3 scripts/dev.py --setup to install or update project dependencies.")

    if args.postgres:
        start_postgres()
        os.environ["CLOUDPULSE_DB"] = "postgres"
    if args.host == "0.0.0.0":
        os.environ["CLOUDPULSE_PREVIEW"] = "1"
    subprocess.run([PYTHON, "-m", "alembic", "upgrade", "head"], cwd=API, check=True)
    print("Starting CloudPulse AI · Stop with Ctrl+C", flush=True)
    print(
        "The API records local system metrics while running. Process lists stay in memory.",
        flush=True,
    )
    servers = {
        "FastAPI": (
            API,
            [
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
        deadline = time.monotonic() + 60
        opening = args.open_assistant
        while True:
            for name, process in processes.items():
                if (code := process.poll()) is not None:
                    print(
                        f"{name} exited with code {code}. Stopping the other server.",
                        file=sys.stderr,
                    )
                    return code
            if opening:
                if assistant_ready(args.api_port) and assistant_ready(args.port):
                    url = f"http://127.0.0.1:{args.port}/#assistant"
                    print(f"AI Assistant ready · {url}", flush=True)
                    opening = False
                    try:
                        opened = webbrowser.open_new_tab(url)
                    except (webbrowser.Error, OSError):
                        opened = False
                    if not opened:
                        print("Open the link above in your browser.", flush=True)
                elif time.monotonic() >= deadline:
                    print("AI Assistant did not respond within 60 seconds. Check the logs above.")
                    opening = False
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
