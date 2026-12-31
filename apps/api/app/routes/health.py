from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import __version__

router = APIRouter(tags=["Health"])


class Health(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    revision: str | None = None


@router.get("/health", summary="Check API liveness", response_model_exclude_none=True)
async def health(request: Request) -> Health:
    """Confirms the API can respond. No database or cloud connection is checked."""
    return Health(
        status="ok",
        service="cloudpulse-api",
        version=__version__,
        revision=request.app.state.revision,
    )
