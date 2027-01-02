import asyncio
import logging
import math
import platform
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError

from app.inputs import no_body, no_query, unique_filters
from app.monitor import INTERVAL, Monitor
from app.schemas import History, Host, ProcessList, Sample
from app.storage import RETENTION

router = APIRouter(tags=["Metrics"])
logger = logging.getLogger(__name__)
WINDOWS = {
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "24h": timedelta(days=1),
    "7d": timedelta(days=7),
}
OS = platform.system()


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: Host = "local"
    window: Literal["15m", "1h", "6h", "24h", "7d"] = "1h"
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None

    def bounds(self) -> tuple[datetime, datetime]:
        try:
            end = (self.end or datetime.now(UTC)).astimezone(UTC)
            start = self.start.astimezone(UTC) if self.start else end - WINDOWS[self.window]
        except OverflowError as exc:
            raise HTTPException(422, "Invalid date boundary.") from exc
        if not timedelta(0) < end - start <= RETENTION:
            raise HTTPException(422, "Choose an increasing interval of at most seven days.")
        return start, end


@router.get(
    "/metrics",
    dependencies=[Depends(no_body), Depends(unique_filters)],
    responses={503: {"description": "Storage unavailable"}},
)
async def history(request: Request, query: Annotated[HistoryQuery, Query()]) -> History:
    """Read up to 360 stored observations in time order. Bounds are inclusive.

    Use timestamps with UTC offsets. End defaults to now, start defaults to end minus window.
    """
    monitor: Monitor = request.app.state.monitor
    start, end = query.bounds()
    try:
        samples = await asyncio.to_thread(monitor.store.history, query.host, start, end)
    except (SQLAlchemyError, ValueError) as exc:
        logger.warning("History unavailable (%s).", type(exc).__name__)
        raise HTTPException(503, "History is unavailable. Check the database.") from None
    return History(
        samples=samples,
        backend=monitor.store.backend,
        interval_seconds=INTERVAL,
        platform="macOS" if OS == "Darwin" else OS,
    )


@router.post(
    "/metrics",
    status_code=201,
    responses={
        422: {"description": "Request body or query supplied"},
        429: {"description": "Manual sample already requested in this interval"},
        503: {"description": "Sampling unavailable"},
    },
)
async def sample_now(request: Request) -> Sample:
    """Capture and store one local observation. Send no query or body. Once per five seconds."""
    if request.query_params:
        raise HTTPException(422, "Sampling accepts no parameters.")
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(422, "Sampling accepts no input data.")
    monitor: Monitor = request.app.state.monitor
    wait = monitor.reserve_manual()
    if wait > 0:
        raise HTTPException(
            429, "Please wait to resample.", headers={"Retry-After": str(math.ceil(wait))}
        )
    sample = await monitor.sample()
    if sample is None:
        raise HTTPException(503, "Unable to collect and persist a sample.")
    return sample


@router.get(
    "/processes",
    dependencies=[Depends(no_body), Depends(no_query)],
    responses={503: {"description": "No recent process snapshot"}},
)
async def processes(request: Request) -> ProcessList:
    """Read the latest in-memory process snapshot. Process names and PIDs are never persisted."""
    monitor: Monitor = request.app.state.monitor
    if not monitor.fresh or monitor.processes is None:
        raise HTTPException(503, "No fresh process snapshot is available.")
    return monitor.processes


async def send_samples(socket: WebSocket, monitor: Monitor) -> None:
    previous = None
    try:
        while True:
            previous = await monitor.next_sample(previous)
            if socket.app.state.access.role(socket.scope) is None:
                await socket.close(code=1008, reason="Sign in again.")
                return
            async with asyncio.timeout(INTERVAL):
                await socket.send_text(previous.model_dump_json())
    except WebSocketDisconnect:
        return
    except TimeoutError:
        await socket.close(code=1013, reason="Live updates unavailable. Reconnect shortly.")


@router.websocket("/metrics/stream")
async def updates(socket: WebSocket) -> None:
    """One-way, latest-only JSON feed. Also watch for disconnects between ticks."""
    if socket.query_params:
        await socket.close(code=1008, reason="The stream accepts no query parameters.")
        return
    monitor: Monitor = socket.app.state.monitor
    await socket.accept()
    if not monitor.fresh:
        await socket.close(code=1013, reason="Waiting for a fresh sample.")
        return
    async with asyncio.TaskGroup() as tasks:
        sender = tasks.create_task(send_samples(socket, monitor))
        receiver = tasks.create_task(socket.receive())
        done, pending = await asyncio.wait([sender, receiver], return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    if receiver in done and sender not in done and receiver.result()["type"] == "websocket.receive":
        await socket.close(code=1008, reason="Read-only stream.")
