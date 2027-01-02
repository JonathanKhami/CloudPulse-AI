"""Local incident retrieval and evidence-bounded reports."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.assistant import Assistant, Brief, CaseList, Inquiry
from app.evidence import Scope
from app.inputs import body_schema, no_body, no_query, read_json

router = APIRouter(
    prefix="/assistant",
    tags=["Troubleshooting"],
    dependencies=[Depends(no_query)],
    responses={503: {"description": "Evidence storage is unavailable"}},
)


async def inquiry(request: Request) -> Inquiry:
    return await read_json(request, Inquiry, "Use a valid incident ID and at most 320 characters.")


@router.get("/{scope}/incidents", dependencies=[Depends(no_body)])
def cases(request: Request, scope: Scope) -> CaseList:
    """List only approved incidents in the selected source without advancing its clock."""
    service: Assistant = request.app.state.assistant
    try:
        return service.cases(scope)
    except (SQLAlchemyError, ValidationError, OSError):
        raise HTTPException(503, "Incident history is unavailable.") from None


@router.post(
    "/{scope}/report",
    responses={404: {"description": "No approved incident with this ID in this source"}},
    max_body_size=2048,
    openapi_extra=body_schema(Inquiry),
)
def report(request: Request, scope: Scope, query: Annotated[Inquiry, Depends(inquiry)]) -> Brief:
    """Build a cited report from one snapshot. A local language model is opt-in."""
    service: Assistant = request.app.state.assistant
    try:
        result = service.report(scope, query)
    except (SQLAlchemyError, ValidationError, OSError):
        raise HTTPException(503, "Evidence is unavailable. Please retry.") from None
    if result is None:
        raise HTTPException(404, "No matching incident in this source. Refresh the list.")
    return result
