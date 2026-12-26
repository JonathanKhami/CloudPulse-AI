from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app import __version__

router = APIRouter(tags=["Health"])


class Health(BaseModel):
    status: Literal["ok"]
    service: str
    version: str


@router.get("/health", summary="Check API liveness")
async def health() -> Health:
    """Confirms the API can respond. No database or cloud connection is checked."""
    return Health(status="ok", service="cloudpulse-api", version=__version__)
