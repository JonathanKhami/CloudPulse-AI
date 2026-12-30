"""UTC reports on the local API or a fixed, independent simulation."""

import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.exc import SQLAlchemyError

from app.analytics import InvalidSelection, Report, Source, report
from app.analytics_forecast import Resource
from app.routes.incidents import no_body

router = APIRouter(tags=["Analytics"], dependencies=[Depends(no_body)])


class ReportQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source = "example"
    service: Literal["all", "api-gateway", "worker", "storefront", "local"] = "all"
    start: date | None = None
    end: date | None = None
    metric: Resource = "cpu"

    @field_validator("start", "end", mode="before")
    @classmethod
    def iso_date(cls, value: object) -> object:
        if value is not None and (
            not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
        ):
            raise ValueError("Use YYYY-MM-DD.")
        return value


@router.get("/analytics", responses={503: {"description": "History unavailable"}})
def analytics(request: Request, query: Annotated[ReportQuery, Query()]) -> Report:
    """Read inclusive UTC calendar days, forecast utilization and return matching CSV text.

    With no parameters, the last 30 days of the example are selected. The local
    source covers the last seven calendar days, including the current partial day.
    """
    if any(len(request.query_params.getlist(key)) != 1 for key in request.query_params):
        raise HTTPException(422, "Supply each filter once.")
    try:
        return report(request.app.state.monitor.store, **query.model_dump())
    except InvalidSelection as exc:
        raise HTTPException(422, str(exc)) from None
    except (SQLAlchemyError, ValueError, OverflowError, OSError):
        raise HTTPException(503, "Could not read history. Check local storage.") from None
