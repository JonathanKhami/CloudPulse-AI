"""Serialize alert transitions in the single API worker and persist before notifying."""

import asyncio
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from app import incident_engine as engine
from app.incident_engine import Incident, Report, Source, State
from app.notifications import deliver
from app.schemas import Sample
from app.storage import Store

logger = logging.getLogger(__name__)
type Change = Callable[[State, datetime], None]
type Event = tuple[Source, Incident]


class Conflict(Exception):
    """The operation is valid but the requested transition is no longer possible."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def transitions(state: State, before: dict[str, str]) -> list[Event]:
    events: list[Event] = []
    for source in ("local", "sandbox"):
        for incident in reversed(getattr(state, source).incidents):
            previous = before.get(incident.id)
            if previous is None:
                # On restart, a full scenario may elapse in one clock advance.
                opened = incident.model_copy(
                    update={"status": "open", "acknowledged_at": None, "resolved_at": None}
                )
                events.append((source, opened))
            if incident.status == "resolved" and previous != "resolved":
                events.append((source, incident))
    return events


class IncidentService:
    def __init__(self, store: Store):
        self.store = store
        self._lock = threading.Lock()
        self._active = threading.Event()
        self._stop = asyncio.Event()

    def _commit(self, source: Source, action: Change | None) -> tuple[Report, list[Event]]:
        def change(raw: str | None) -> tuple[str, tuple[Report, list[Event], bool]]:
            state = State.model_validate_json(raw) if raw is not None else engine.new_state()
            before = {
                item.id: item.status
                for partition in (state.local, state.sandbox)
                for item in partition.incidents
            }
            now = utc_now()
            if state.sandbox.run is not None:
                engine.tick(state, now)
            if action is not None:
                try:
                    action(state, now)
                except ValueError as exc:
                    raise Conflict(str(exc)) from exc
            report = engine.view(state, source, now)
            return state.model_dump_json(), (
                report,
                transitions(state, before),
                state.sandbox.run is not None,
            )

        # The lock and database work live in the same worker thread so cancellation
        # of a waiting HTTP client cannot release the lock partway through a write.
        with self._lock:
            report, events, active = self.store.update_incidents(change)
            if active:
                self._active.set()
            else:
                self._active.clear()
            return report, events

    async def apply(self, source: Source, action: Change | None = None) -> Report:
        report, events = await asyncio.to_thread(self._commit, source, action)
        for origin, incident in events:
            try:
                await asyncio.to_thread(deliver, origin, incident)
            except Exception as exc:
                # Notification transport is best effort and cannot undo the commit.
                logger.warning("Incident notification failed (%s).", type(exc).__name__)
        return report

    async def observe(self, sample: Sample) -> None:
        await self.apply("local", lambda state, _: engine.observe(state, sample))

    async def restore(self) -> None:
        """Advance a saved run before startup or retry a failed clock step."""
        try:
            await self.apply("sandbox")
        except Exception as exc:
            self._active.set()
            logger.warning("Incident clock unavailable (%s).", type(exc).__name__)

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=1)
            except TimeoutError:
                if self._active.is_set():
                    await self.restore()

    def stop(self) -> None:
        self._stop.set()
