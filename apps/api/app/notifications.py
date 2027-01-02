"""Render local email previews, optionally copied to a loopback SMTP test inbox."""

import logging
import os
import re
import smtplib
import stat
from datetime import UTC, datetime
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import TYPE_CHECKING, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.inputs import no_body, no_query

if TYPE_CHECKING:
    from app.incident_engine import Incident

router = APIRouter(tags=["Notifications"], dependencies=[Depends(no_body), Depends(no_query)])
logger = logging.getLogger(__name__)

type Source = Literal["local", "sandbox"]
OUTBOX = Path(__file__).resolve().parents[1] / ".data" / "outbox"
RECIPIENT = "oncall@example.test"
SENDER = "cloudpulse@example.test"
LIMIT = 30
_STAMP = "%Y%m%dT%H%M%S%fZ"
_PATTERNS = {
    source: re.compile(rf"[0-9]{{8}}T[0-9]{{12}}Z-{prefix}-[0-9]{{4,20}}-(open|resolved)")
    for source, prefix in (("local", "LOC"), ("sandbox", "SIM"))
}
_lock = Lock()


class Preview(BaseModel):
    id: str
    incident_id: str
    subject: str
    body: str
    time: datetime
    recipient: str


def _message(source: Source, incident: "Incident", when: datetime, key: str) -> EmailMessage:
    scope = "Sandbox simulation" if source == "sandbox" else "Local host"
    status = "Resolved" if incident.status == "resolved" else "Opened"
    metric = {
        "cpu": "CPU utilization",
        "memory": "Memory usage",
        "disk": "Disk usage",
        "latency": "API latency",
        "error_rate": "API error rate",
        "availability": "Service availability",
    }[incident.metric]
    unit = " ms" if incident.metric == "latency" else "%"
    condition = (
        "Service reported unavailable"
        if incident.metric == "availability"
        else f"{metric} reached {incident.value:g}{unit} (threshold {incident.threshold:g}{unit})"
    )
    email = EmailMessage(policy=SMTP)
    email["From"] = SENDER
    email["To"] = RECIPIENT
    email["Date"] = when
    email["Message-ID"] = f"<{key}@example.test>"
    email["Subject"] = f"[{scope}] {status} {incident.id} - {metric}"
    email.set_content(
        f"{scope} | {incident.severity.upper()} | {incident.service}\n\n"
        f"{incident.id} {status.lower()} at {when:%Y-%m-%d %H:%M:%S} UTC.\n"
        f"{condition} at detection.\n\n"
        "See the incident timeline in CloudPulse for related events."
    )
    return email


def _files(source: Source) -> list[Path]:
    if OUTBOX.is_symlink() or OUTBOX.parent.is_symlink():
        raise OSError("Invalid outbox directory")
    return sorted(
        (
            path
            for path in OUTBOX.glob("*.eml")
            if _PATTERNS[source].fullmatch(path.stem) and not path.is_symlink() and path.is_file()
        ),
        reverse=True,
    )


def _save(source: Source, key: str, message: EmailMessage) -> bool:
    # One API worker. Hold the lock only for publication and pruning, never for SMTP.
    with _lock:
        existing = _files(source)
        path = OUTBOX / f"{key}.eml"
        if path in existing:
            return False
        OUTBOX.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=OUTBOX, delete_on_close=False) as tmp:
            tmp.write(message.as_bytes())
            tmp.close()
            os.replace(tmp.name, path)
        for old in sorted([*existing, path], reverse=True)[LIMIT:]:
            old.unlink(missing_ok=True)
    return True


def deliver(source: Source, incident: "Incident") -> None:
    """Best effort after commit. Replaying an archived transition is a no-op."""
    if incident.status not in {"open", "resolved"}:
        return
    event = incident.detected_at if incident.status == "open" else incident.resolved_at
    if event is None or source not in _PATTERNS:
        return
    when = event.astimezone(UTC)
    key = f"{when.strftime(_STAMP)}-{incident.id}-{incident.status}"
    if not _PATTERNS[source].fullmatch(key):
        return
    try:
        message = _message(source, incident, when, key)
        if not _save(source, key, message):
            return
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Could not save notification (%s).", type(exc).__name__)
        return

    port = os.environ.get("CLOUDPULSE_SMTP_PORT")
    if not port:
        return
    if not re.fullmatch("[0-9]{4,5}", port) or not 1024 <= int(port) <= 65535:
        logger.warning("Ignoring invalid loopback SMTP port.")
        return
    try:
        with smtplib.SMTP("127.0.0.1", int(port), local_hostname="localhost", timeout=2) as smtp:
            smtp.send_message(message)
    except (OSError, ValueError) as exc:
        logger.warning("Local SMTP failed (%s). Preview retained.", type(exc).__name__)


def _read(path: Path) -> bytes:
    def opener(name: str, flags: int) -> int:
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    with open(path, "rb", opener=opener) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16_384:
            raise OSError("Invalid preview")
        return stream.read(16_384)


@router.get("/notifications/{source}")
def previews(source: Source) -> list[Preview]:
    """Latest 30 local email previews for one source, newest first."""
    try:
        files = _files(source)
    except OSError as exc:
        raise HTTPException(503, "Email archive unavailable.") from exc
    results = []
    for path in files[:LIMIT]:
        try:
            message = BytesParser(policy=SMTP).parsebytes(_read(path))
            if message.get_content_type() != "text/plain" or message["To"] != RECIPIENT:
                continue
            stamp, suffix = path.stem.split("-", 1)
            incident_id = suffix.rsplit("-", 1)[0]
            results.append(
                Preview(
                    id=path.stem,
                    incident_id=incident_id,
                    subject=message["Subject"],
                    body=message.get_content().strip(),
                    time=datetime.strptime(stamp, _STAMP).replace(tzinfo=UTC),
                    recipient=RECIPIENT,
                )
            )
        except (OSError, ValueError, TypeError, LookupError):
            # Rotation or a malformed local file should not hide unrelated mail.
            continue
    return results


@router.get("/notifications/{source}/{id}", response_class=Response)
def download(source: Source, id: str) -> Response:
    """Download one .eml message by its archive ID."""
    try:
        if _PATTERNS[source].fullmatch(id):
            for path in _files(source)[:LIMIT]:
                if path.stem == id:
                    return Response(
                        content=_read(path),
                        media_type="message/rfc822",
                        headers={"Content-Disposition": f'attachment; filename="{id}.eml"'},
                    )
    except OSError:
        pass
    raise HTTPException(404, "Email preview not found.")
