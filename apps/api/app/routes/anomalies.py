"""Analyze stored observations or inspect an independent synthetic benchmark."""

import logging
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.benchmark import Benchmark, evaluate
from app.detection import AnalysisService, LocalReport
from app.routes.incidents import no_body, no_query

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/anomalies",
    tags=["Anomaly detection"],
    dependencies=[Depends(no_query), Depends(no_body)],
)


@router.get("/local", responses={503: {"description": "Local history unavailable"}})
def local(request: Request) -> LocalReport:
    """Score later local readings against an earlier window and assess disk growth."""
    analysis: AnalysisService = request.app.state.analysis
    try:
        return analysis.report()
    except (SQLAlchemyError, ValidationError, OSError) as exc:
        logger.warning("Analysis unavailable (%s).", type(exc).__name__)
        raise HTTPException(503, "Local analysis is unavailable. Please retry.") from None


@router.get("/evaluation")
@lru_cache(maxsize=1)
def evaluation() -> Benchmark:
    """Compare Isolation Forest and default rules on a fixed, labeled synthetic trace."""
    return evaluate()
