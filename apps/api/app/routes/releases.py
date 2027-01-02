"""Record successful activation of the running artifact. No deployment actions here."""

import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.inputs import CONTROL_LIMIT, no_body, no_query, require_json
from app.storage import metadata

SERVICE = "cloudpulse-api"
releases = sa.Table(
    "releases",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("service", sa.String(48), nullable=False),
    sa.Column("action", sa.String(10), nullable=False),
    sa.Column("revision", sa.String(40), nullable=False),
    sa.Column("time", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("action IN ('deploy','rollback')", name="valid_release_action"),
)
router = APIRouter(
    prefix="/releases",
    tags=["Deployments"],
    dependencies=[Depends(no_query)],
    responses={503: {"description": "Release storage unavailable"}},
)


def database(request: Request) -> Iterator[sa.Engine]:
    try:
        yield request.app.state.monitor.store.engine
    except (sa.exc.SQLAlchemyError, ValidationError):
        raise HTTPException(503, "Release storage unavailable.") from None


Database = Annotated[sa.Engine, Depends(database)]


def current_revision() -> str | None:
    value = os.getenv("CLOUDPULSE_REVISION", "")
    if value and not re.fullmatch("[0-9a-f]{40}", value):
        raise RuntimeError("CLOUDPULSE_REVISION must be a full lowercase Git SHA.")
    return value or None


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["deploy", "rollback"]
    revision: str = Field(pattern="^[a-f0-9]{40}$")


class Release(Activation):
    service: str
    time: datetime
    id: int


class History(BaseModel):
    service: str
    revision: str | None
    events: list[Release]


@router.get("", dependencies=[Depends(no_body)])
def history(request: Request, db: Database) -> History:
    with db.connect() as connection:
        rows = connection.execute(sa.select(releases).order_by(releases.c.id.desc()).limit(100))
        events = []
        for row in rows.mappings():
            # SQLite stores a naive timestamp. The writer always supplies UTC.
            data = dict(row)
            if data["time"].tzinfo is None:
                data["time"] = data["time"].replace(tzinfo=UTC)
            events.append(Release.model_validate(data))
    return History(service=SERVICE, revision=request.app.state.revision, events=events)


@router.post("", status_code=201, dependencies=[Depends(require_json)], max_body_size=CONTROL_LIMIT)
def record(request: Request, db: Database, activation: Activation) -> Release:
    if not request.app.state.revision or request.app.state.revision != activation.revision:
        raise HTTPException(409, "Only the running revision can be recorded.")
    now = datetime.now(UTC)
    values = dict(service=SERVICE, time=now, **activation.model_dump())
    with db.begin() as conn:
        key = conn.execute(releases.insert().values(**values)).inserted_primary_key[0]
        conn.execute(releases.delete().where(releases.c.id <= key - 100))
    return Release(id=key, **values)
