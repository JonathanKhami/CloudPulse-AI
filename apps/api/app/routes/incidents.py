"""Local-only incident, threshold and isolated failure simulation controls."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app import incident_engine as engine
from app.incident_engine import Report, Rule, RunRequest, Source
from app.incident_service import Change, Conflict, IncidentService

logger = logging.getLogger(__name__)


async def no_query(request: Request) -> None:
    if request.query_params:
        raise HTTPException(422, "Incident controls accept no query parameters.")


async def no_body(request: Request) -> None:
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, "This operation does not take a request body.")


router = APIRouter(
    tags=["Incidents"],
    dependencies=[Depends(no_query)],
    responses={
        409: {"description": "Action conflicts with current incident or scenario status"},
        503: {"description": "Incident storage is unavailable"},
    },
)


async def apply(request: Request, source: Source, action: Change | None = None) -> Report:
    service: IncidentService = request.app.state.incidents
    try:
        return await service.apply(source, action)
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except (SQLAlchemyError, ValidationError, OSError) as exc:
        logger.warning("Incident storage unavailable (%s).", type(exc).__name__)
        raise HTTPException(503, "Incident storage is unavailable. Please retry.") from None


@router.get("/incidents/{source}", dependencies=[Depends(no_body)])
async def report(request: Request, source: Source) -> Report:
    """Read one source's rules, incident history, timings, event logs and sandbox state."""
    return await apply(request, source)


@router.put("/incidents/{source}/rules")
async def configure(request: Request, source: Source, rule: Rule) -> Report:
    """Replace one threshold rule for this source."""
    if (source == "local" and rule.metric == "availability") or (
        source == "sandbox" and rule.metric == "disk"
    ):
        raise HTTPException(422, "This metric is unavailable for the selected source.")
    return await apply(request, source, lambda s, now: engine.configure(s, source, rule, now))


@router.post("/incidents/{source}/{incident_id}/acknowledge", dependencies=[Depends(no_body)])
async def acknowledge(
    request: Request,
    source: Source,
    incident_id: Annotated[str, Path(pattern=r"^(LOC|SIM)-[0-9]{4,20}$")],
) -> Report:
    """Acknowledge one open incident. Recovery is determined by the alert engine."""
    return await apply(
        request, source, lambda s, now: engine.acknowledge(s, source, incident_id, now)
    )


@router.post("/sandbox/start")
async def start(request: Request, scenario: RunRequest) -> Report:
    """Start a timed, mathematical simulation against a predefined fictitious service."""
    return await apply(request, "sandbox", lambda s, now: engine.start(s, scenario, now))


@router.post("/sandbox/stop", dependencies=[Depends(no_body)])
async def stop(request: Request) -> Report:
    """End the active sandbox scenario immediately."""
    return await apply(request, "sandbox", engine.stop)
