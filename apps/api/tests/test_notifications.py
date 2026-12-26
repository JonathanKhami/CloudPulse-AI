"""Exercise local message storage, retrieval and an actual loopback SMTP exchange."""

import os
import smtplib
from datetime import UTC, datetime, timedelta
from email.parser import BytesParser
from email.policy import SMTP
from pathlib import Path
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import notifications as mail
from app.incident_engine import Incident

ORIGIN = "/api/v1/notifications"
START = datetime(2026, 1, 31, 12, 59, 58, 152435, tzinfo=UTC)


def event(index: int = 1, status: str = "open", local: bool = False) -> Incident:
    return Incident(
        started_at=START,
        id=f"{'LOC' if local else 'SIM'}-{index:04d}",
        status=status,
        metric="cpu",
        value=96.5,
        threshold=90,
        severity="warning",
        service="local" if local else "api-sandbox",
        detected_at=START + timedelta(seconds=index),
        resolved_at=START + timedelta(seconds=index + 5) if status == "resolved" else None,
    )


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(mail.router, prefix="/api/v1")
    with TestClient(app) as conn:
        yield conn


def test_transitions_create_separate_downloadable_previews(client: TestClient) -> None:
    assert client.get(f"{ORIGIN}/sandbox").json() == []
    mail.deliver("sandbox", event())
    mail.deliver("sandbox", event())
    mail.deliver("sandbox", event(status="acknowledged"))
    mail.deliver("sandbox", event(status="resolved"))
    mail.deliver("local", event(local=True))
    inbox = client.get(f"{ORIGIN}/sandbox").json()
    assert len(inbox) == 2
    resolved, opened = inbox
    assert "Resolved" in resolved["subject"]
    assert "Opened" in opened["subject"]
    assert resolved["time"] > opened["time"]
    assert datetime.fromisoformat(opened["time"]) == event().detected_at
    assert opened["recipient"] == "oncall@example.test"
    assert opened["incident_id"] == "SIM-0001"
    assert "96.5%" in opened["body"]
    assert "api-sandbox" in opened["body"]
    assert len(client.get(f"{ORIGIN}/local").json()) == 1
    assert client.get(f"{ORIGIN}/local/{opened['id']}").status_code == 404
    assert client.get(f"{ORIGIN}/other").status_code == 422
    response = client.get(f"{ORIGIN}/sandbox/{opened['id']}")
    assert response.headers["content-type"] == "message/rfc822"
    assert response.headers["content-disposition"].endswith('.eml"')
    message = BytesParser(policy=SMTP).parsebytes(response.content)
    assert message["Subject"] == opened["subject"]
    assert message["To"] == opened["recipient"]
    assert message.get_content().strip() == opened["body"]
    if os.name == "posix":
        assert mail.OUTBOX.stat().st_mode & 0o077 == 0
        for path in mail.OUTBOX.glob("*.eml"):
            assert path.stat().st_mode & 0o077 == 0


def test_archive_is_bounded_per_source(client: TestClient) -> None:
    mail.deliver("local", event(local=True))
    for i in range(1, mail.LIMIT + 4):
        mail.deliver("sandbox", event(i))
    assert len(list(mail.OUTBOX.glob("*.eml"))) == mail.LIMIT + 1
    inbox = client.get(f"{ORIGIN}/sandbox").json()
    assert len(inbox) == mail.LIMIT
    assert inbox[-1]["incident_id"] == "SIM-0004"
    assert inbox[0]["incident_id"] == "SIM-0033"


def test_rejects_foreign_files_and_links(client: TestClient, tmp_path: Path) -> None:
    mail.deliver("sandbox", event())
    secret = tmp_path / "private"
    secret.write_bytes(b"local private data")
    (mail.OUTBOX / "other.eml").write_bytes(b"other")
    assert client.get(f"{ORIGIN}/sandbox/other").status_code == 404
    assert client.get(f"{ORIGIN}/sandbox/..%2Fprivate").status_code == 404
    if os.name == "posix":
        key = "20261010T100000000000Z-SIM-0003-open"
        (mail.OUTBOX / f"{key}.eml").symlink_to(secret)
        assert client.get(f"{ORIGIN}/sandbox/{key}").status_code == 404
    assert len(client.get(f"{ORIGIN}/sandbox").json()) == 1


def test_archive_failure_is_nonfatal(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    monkeypatch.setattr(mail, "_save", Mock(side_effect=OSError("sensitive")))
    mail.deliver("sandbox", event())
    assert "Could not save notification" in caplog.text
    assert "sensitive" not in caplog.text


def test_smtp_opt_in_and_failed_connection_preserve_mail(
    monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    smtp = Mock(side_effect=ConnectionRefusedError)
    monkeypatch.setattr(smtplib, "SMTP", smtp)
    mail.deliver("sandbox", event(1))
    for index, port in enumerate(["0", "25", "65536", "invalid", "host:1025"], 2):
        monkeypatch.setenv("CLOUDPULSE_SMTP_PORT", port)
        mail.deliver("sandbox", event(index))
    smtp.assert_not_called()
    monkeypatch.setenv("CLOUDPULSE_SMTP_PORT", "1025")
    mail.deliver("sandbox", event(7))
    smtp.assert_called_once_with("127.0.0.1", 1025, local_hostname="localhost", timeout=2)
    assert len(mail.previews("sandbox")) == 7
    assert "Preview retained" in caplog.text


def test_loopback_smtp_captures_exact_email(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = []
    recipients = []

    class Capture(StreamRequestHandler):
        def handle(self) -> None:
            self.connection.settimeout(3)
            self.wfile.write(b"220 localhost ready\r\n")
            while line := self.rfile.readline():
                line = line.lower()
                if line.startswith(b"quit"):
                    self.wfile.write(b"221 bye\r\n")
                    return
                if line.startswith(b"rcpt to:"):
                    recipients.append(line.strip())
                if line.startswith(b"data"):
                    self.wfile.write(b"354 begin\r\n")
                    payload = bytearray()
                    while (part := self.rfile.readline()) and part != b".\r\n":
                        payload.extend(part)
                    captured.append(bytes(payload))
                self.wfile.write(b"250 OK\r\n")

    with TCPServer(("127.0.0.1", 0), Capture) as sink:
        sink.timeout = 3
        monkeypatch.setenv("CLOUDPULSE_SMTP_PORT", str(sink.server_address[1]))
        thread = Thread(target=sink.handle_request, daemon=True)
        thread.start()
        mail.deliver("sandbox", event())
        mail.deliver("sandbox", event())
        thread.join(timeout=4)
    assert recipients == [b"rcpt to:<oncall@example.test>"]
    assert captured == [next(mail.OUTBOX.glob("*.eml")).read_bytes()]
