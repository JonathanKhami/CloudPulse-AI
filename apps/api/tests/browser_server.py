"""Disposable API used by Playwright. Never write to the developer's databases."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from app import notifications
from app.main import create_app
from app.storage import migrate


def main() -> None:
    os.environ.pop("CLOUDPULSE_SMTP_PORT", None)
    os.environ["CLOUDPULSE_OBSERVABILITY"] = "1"
    with TemporaryDirectory(prefix="cloudpulse-e2e-") as folder:
        directory = Path(folder)
        url = f"sqlite:///{(directory / 'metrics.sqlite3').as_posix()}"
        notifications.OUTBOX = directory / "outbox"
        migrate(url)
        uvicorn.run(
            create_app(url),
            host="127.0.0.1",
            port=8210,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
        )


if __name__ == "__main__":
    main()
