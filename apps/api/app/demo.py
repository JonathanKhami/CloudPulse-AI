"""Local, disposable incident lab. No connection to the user's monitoring database."""

import argparse
import os
import signal
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import sqlalchemy as sa
import uvicorn
from fastapi import FastAPI

from app import notifications
from app.main import create_app
from app.storage import migrate


@contextmanager
def session() -> Iterator[FastAPI]:
    # Run only in the dedicated demo process. Keep the normal server's settings intact.
    with TemporaryDirectory(prefix="cloudpulse-demo-") as folder:
        root = Path(folder)
        url = sa.URL.create("sqlite", database=str(root / "demo.sqlite3"))
        migrate(url)
        previous = notifications.OUTBOX
        smtp = os.environ.pop("CLOUDPULSE_SMTP_PORT", None)
        notifications.OUTBOX = root / "outbox"
        try:
            yield create_app(url, demo=True)
        finally:
            notifications.OUTBOX = previous
            if smtp is not None:
                os.environ["CLOUDPULSE_SMTP_PORT"] = smtp


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    os.environ["CLOUDPULSE_OBSERVABILITY"] = "1"
    # Uvicorn replays the launcher's SIGTERM after its own shutdown. Unwind the
    # directory context instead of exiting before temporary files are removed.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with session() as application:
        uvicorn.run(
            application,
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
        )


if __name__ == "__main__":
    main()
