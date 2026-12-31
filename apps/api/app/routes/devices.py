"""Fleet readers and administrators use the dashboard. Only enrolled agents publish."""

import re
from collections.abc import Iterator
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ValidationError

from app import devices as fleet
from app.routes.incidents import no_body, no_query

router = APIRouter(prefix="/devices", tags=["Devices"])
DeviceID = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


def database(request: Request) -> Iterator[sa.Engine]:
    try:
        yield request.app.state.monitor.store.engine
    except (sa.exc.SQLAlchemyError, ValidationError):
        raise HTTPException(503, "Device storage unavailable.") from None


Database = Annotated[sa.Engine, Depends(database)]


def body(model: type[BaseModel]) -> dict:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": model.model_json_schema()}},
        }
    }


async def parse[T: BaseModel](request: Request, model: type[T], message: str) -> T:
    """Bound the entire payload and never echo unapproved fields or secrets."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send a JSON request.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 1024:
            raise HTTPException(413, "Request exceeds 1 KiB.")
        data.extend(chunk)
    try:
        return model.model_validate_json(data)
    except ValidationError:
        raise HTTPException(422, message) from None


async def enrollment(request: Request) -> fleet.Enrollment:
    return await parse(
        request,
        fleet.Enrollment,
        "Choose a name of 1–48 characters beginning with a letter or digit. "
        "Use only ASCII letters, digits, spaces, dots, underscores and hyphens.",
    )


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "A valid device token is required.", headers={"WWW-Authenticate": "Bearer"}
    )


async def credentials(request: Request) -> str:
    values = request.headers.getlist("authorization")
    if len(values) == 1 and (
        match := re.fullmatch(r"(?i:Bearer) (cpd_[A-Za-z0-9_-]{43})", values[0])
    ):
        return match[1]
    raise unauthorized()


async def measurements(request: Request) -> fleet.Measurements:
    return await parse(
        request,
        fleet.Measurements,
        "Send only numeric cpu, memory and disk percentages between 0 and 100.",
    )


@router.get("", dependencies=[Depends(no_query), Depends(no_body)])
def devices(db: Database) -> fleet.Registry:
    """List enrollment state and the most recent retained sample per device."""
    return fleet.registry(db)


@router.post(
    "", dependencies=[Depends(no_query)], status_code=201, openapi_extra=body(fleet.Enrollment)
)
def enroll(
    db: Database, registration: Annotated[fleet.Enrollment, Depends(enrollment)]
) -> fleet.Issued:
    """Register one device and issue a write-only token available only in this response."""
    try:
        return fleet.enroll(db, registration)
    except fleet.NameTaken:
        raise HTTPException(409, "That device name is already registered.") from None


@router.post("/ingest", dependencies=[Depends(no_query)], openapi_extra=body(fleet.Measurements))
def ingest(
    db: Database,
    token: Annotated[str, Depends(credentials)],
    values: Annotated[fleet.Measurements, Depends(measurements)],
) -> fleet.Reading:
    """Append a server-timestamped observation using Authorization: Bearer <device token>."""
    try:
        result = fleet.ingest(db, token, values)
    except fleet.Throttled:
        raise HTTPException(
            429,
            "Wait before sending another reading.",
            headers={"Retry-After": str(fleet.MIN_INTERVAL)},
        ) from None
    if result is None:
        raise unauthorized()
    return result


@router.post("/{device_id}/revoke", dependencies=[Depends(no_query), Depends(no_body)])
def revoke(db: Database, device_id: DeviceID) -> fleet.Device:
    """Permanently invalidate a credential while retaining the device's history."""
    result = fleet.revoke(db, device_id)
    if result is None:
        raise HTTPException(404, "Unknown device.")
    return result


@router.get("/{device_id}/history", dependencies=[Depends(no_body)])
def history(
    request: Request, db: Database, device_id: DeviceID, window: fleet.Window = "1h"
) -> fleet.History:
    """Return up to 360 observed points in time order for this device only."""
    if set(request.query_params) - {"window"} or len(request.query_params.getlist("window")) > 1:
        raise HTTPException(422, "Provide only one window.")
    result = fleet.history(db, device_id, window)
    if result is None:
        raise HTTPException(404, "Unknown device.")
    return result
