"""Local-only, stateless billing reports. CSV contents never appear in validation errors."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError

from app import costs
from app.cost_import import MAX_BYTES, CostError, template
from app.routes.incidents import no_body, no_query

router = APIRouter(prefix="/costs", tags=["Cloud costs"], dependencies=[Depends(no_query)])
BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"schema": costs.Selection.model_json_schema()}},
    }
}
CSV = {200: {"content": {"text/csv": {"schema": {"type": "string"}}}}}


async def selection(request: Request) -> costs.Selection:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send a JSON request.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 3 * MAX_BYTES:
            raise HTTPException(413, "Request exceeds 3 MiB.")
        data.extend(chunk)
    try:
        query = costs.Selection.model_validate_json(data)
    except ValidationError:
        raise HTTPException(
            422, "Check the billing source, dates, service and CSV fields."
        ) from None
    if query.csv and len(query.csv.encode()) > MAX_BYTES:
        raise HTTPException(413, "Choose a UTF-8 CSV up to 1 MiB.")
    return query


def analyze(query: costs.Selection) -> costs.Report:
    try:
        return costs.report(query)
    except CostError as error:
        raise HTTPException(422, str(error)) from None


def download(content: str, name: str) -> Response:
    return Response(
        content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="cloudpulse-costs-{name}.csv"'},
    )


@router.post("/report", openapi_extra=BODY)
def report(query: Annotated[costs.Selection, Depends(selection)]) -> costs.Report:
    """Analyze only this example or CSV and the requested inclusive billing dates."""
    return analyze(query)


@router.post("/export", openapi_extra=BODY, response_class=Response, responses=CSV)
def export(query: Annotated[costs.Selection, Depends(selection)]) -> Response:
    """Download daily or monthly USD costs with a column for each filtered service."""
    result = analyze(query)
    return download(costs.export(result, query.period), f"{query.source}-{query.period}")


@router.get("/example.csv", dependencies=[Depends(no_body)], response_class=Response, responses=CSV)
def sample() -> Response:
    """Download the reproducible synthetic resource-day example in the import format."""
    return download(template(), "example")
