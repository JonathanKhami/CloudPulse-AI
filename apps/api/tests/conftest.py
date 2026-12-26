"""Keep tests independent of the developer's local notifications and SMTP settings."""

from pathlib import Path

import pytest

from app import notifications


@pytest.fixture(autouse=True)
def isolated_outbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notifications, "OUTBOX", tmp_path / "outbox")
    monkeypatch.delenv("CLOUDPULSE_SMTP_PORT", raising=False)
