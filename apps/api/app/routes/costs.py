"""Local-only, stateless billing reports. CSV contents never appear in validation errors."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app import costs
from app.cost_import import MAX_BYTES, CostError, template
from app.inputs import body_schema, no_body, no_query, read_json

router = APIRouter(prefix="/costs", tags=["Cloud costs"], dependencies=[Depends(no_query)])
CSV = {200: {"content": {"text/csv": {"schema": {"type": "string"}}}}}


async def selection(request: Request) -> costs.Selection:
    query = await read_json(
        request, costs.Selection, "Check the billing source, dates, service and CSV fields."
    )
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


@router.post("/report", max_body_size=3 * MAX_BYTES, openapi_extra=body_schema(costs.Selection))
def report(query: Annotated[costs.Selection, Depends(selection)]) -> costs.Report:
    """Analyze only this example or CSV and the requested inclusive billing dates."""
    return analyze(query)


@router.post(
    "/export",
    max_body_size=3 * MAX_BYTES,
    openapi_extra=body_schema(costs.Selection),
    response_class=Response,
    responses=CSV,
)
def export(query: Annotated[costs.Selection, Depends(selection)]) -> Response:
    """Download daily or monthly USD costs with a column for each filtered service."""
    result = analyze(query)
    return download(costs.export(result, query.period), f"{query.source}-{query.period}")


@router.get("/example.csv", dependencies=[Depends(no_body)], response_class=Response, responses=CSV)
def sample() -> Response:
    """Download the reproducible synthetic resource-day example in the import format."""
    return download(template(), "example")
