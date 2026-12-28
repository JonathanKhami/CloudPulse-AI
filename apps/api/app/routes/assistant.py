"""Local incident retrieval and evidence-bounded reports."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.assistant import Assistant, Brief, CaseList, Inquiry
from app.evidence import Scope
from app.routes.incidents import no_body, no_query

router = APIRouter(
    prefix="/assistant",
    tags=["Troubleshooting"],
    dependencies=[Depends(no_query)],
    responses={503: {"description": "Evidence storage is unavailable"}},
)


async def inquiry(request: Request) -> Inquiry:
    # Do not echo invalid questions, unexpected fields or secrets in validation errors.
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send a JSON request.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 2048:
            raise HTTPException(413, "Request exceeds 2 KiB.")
        data.extend(chunk)
    try:
        return Inquiry.model_validate_json(data)
    except ValidationError:
        raise HTTPException(422, "Use a valid incident ID and at most 320 characters.") from None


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
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": Inquiry.model_json_schema()}},
        }
    },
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
