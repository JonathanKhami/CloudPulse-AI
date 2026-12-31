"""Send aggregate CPU, memory and root disk utilization for this enrolled computer."""

import argparse
import getpass
import json
import os
import re
import sys
import time
import warnings
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import SplitResult, urlsplit

import psutil

INTERVAL = 10
PATH = "/api/v1/devices/ingest"


def destination(value: str) -> SplitResult:
    """Require a bare HTTPS origin. Plain HTTP is limited to local development or a tunnel."""
    try:
        url = urlsplit(value)
        host = url.hostname
        port = url.port
    except ValueError:
        raise argparse.ArgumentTypeError("Invalid dashboard address.") from None
    if (
        not host
        or port == 0
        or url.username is not None
        or url.path not in ("", "/")
        or "?" in value
        or "#" in value
        or "\\" in value
        or any(c.isspace() or not c.isprintable() for c in value)
        or not value.isascii()
        or not (
            url.scheme == "https"
            or (url.scheme == "http" and host in ("127.0.0.1", "::1", "localhost"))
        )
    ):
        raise argparse.ArgumentTypeError(
            "Use the HTTPS dashboard origin, or HTTP on loopback. Omit paths and credentials."
        )
    return url


def credential() -> str:
    token = os.environ.pop("CLOUDPULSE_DEVICE_TOKEN", None)
    if token is None:
        if not sys.stdin.isatty():
            sys.exit("Set CLOUDPULSE_DEVICE_TOKEN or run interactively in a terminal.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                token = getpass.getpass("Paste the device token (hidden): ")
            except (getpass.GetPassWarning, EOFError):
                sys.exit("A hidden token prompt is unavailable.")
    if not re.fullmatch(r"cpd_[A-Za-z0-9_-]{43}", token):
        sys.exit("Expected a device token from CloudPulse.")
    return token


def publish(url: SplitResult, token: str) -> int:
    values = {
        "cpu": psutil.cpu_percent(interval=1),
        "memory": psutil.virtual_memory().percent,
        "disk": psutil.disk_usage("/").percent,
    }
    # Use the platform trust store via HTTPSConnection. No proxy or redirect handling.
    kind = HTTPSConnection if url.scheme == "https" else HTTPConnection
    assert url.hostname is not None
    host = "127.0.0.1" if url.scheme == "http" and url.hostname == "localhost" else url.hostname
    connection = kind(host, url.port, timeout=8)
    try:
        connection.request(
            "POST",
            PATH,
            json.dumps(values, allow_nan=False).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        return connection.getresponse().status
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, type=destination, help="Trusted dashboard origin")
    parser.add_argument("--once", action="store_true", help="Publish a single reading and stop")
    args = parser.parse_args()
    token = credential()
    if not args.once:
        print("Sending CPU, memory and disk percentages every 10 seconds. Stop with Ctrl+C.")
    connected = False
    while True:
        tick = time.monotonic()
        try:
            status = publish(args.url, token)
        except (psutil.Error, HTTPException, OSError, ValueError):
            status = None
        if status == 200:
            if not connected:
                print("Device reading accepted.", flush=True)
            if args.once:
                return
            connected = True
        elif status in (401, 403):
            sys.exit("Device authorization rejected. Check the destination and enrollment.")
        elif status and 300 <= status < 500 and status != 429:
            sys.exit(f"Unexpected HTTP {status}. Check the destination and application version.")
        elif args.once:
            sys.exit("Could not send this reading. Check the connection and retry in ten seconds.")
        else:
            connected = False
            print("Reading unavailable or rejected. Retrying on the next interval.", flush=True)
        time.sleep(max(0, INTERVAL - (time.monotonic() - tick)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDevice agent stopped.")
