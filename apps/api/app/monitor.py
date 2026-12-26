"""One sampler per API instance. Only committed observations are published."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.collector import Collector
from app.schemas import ProcessList, Sample
from app.storage import Store

INTERVAL = 5
MAX_AGE = 3 * INTERVAL
logger = logging.getLogger(__name__)


@dataclass
class Traffic:
    """Only the event loop updates these counters, never the collector thread."""

    requests: int = 0
    errors: int = 0
    elapsed_ms: float = 0

    def record(self, status: int, elapsed_ms: float) -> None:
        self.requests += 1
        self.errors += status >= 400
        self.elapsed_ms += elapsed_ms

    def summarize(self) -> tuple[float | None, float | None, int]:
        if not self.requests:
            return None, None, 0
        return self.elapsed_ms / self.requests, 100 * self.errors / self.requests, self.requests


class Monitor:
    def __init__(
        self,
        collector: Collector,
        store: Store,
        on_sample: Callable[[Sample], Awaitable[None]] | None = None,
    ):
        self._on_sample = on_sample
        self.collector = collector
        self.store = store
        self.traffic = Traffic()
        self.latest: Sample | None = None
        self.processes: ProcessList | None = None
        self._lock = asyncio.Lock()
        self._updated = asyncio.Condition()
        self._stop = asyncio.Event()
        self._next_manual = 0.0

    @property
    def fresh(self) -> bool:
        if self.latest is None:
            return False
        age = (datetime.now(UTC) - self.latest.time).total_seconds()
        return 0 <= age < MAX_AGE

    def reserve_manual(self) -> float:
        """Reserve a slot before awaiting I/O to keep simultaneous POSTs from queuing."""
        now = time.monotonic()
        if now < self._next_manual:
            return self._next_manual - now
        self._next_manual = now + INTERVAL
        return 0

    async def sample(self) -> Sample | None:
        async with self._lock:
            traffic, self.traffic = self.traffic, Traffic()
            try:
                sample, readings = await asyncio.to_thread(
                    self.collector.collect, *traffic.summarize()
                )
                processes = ProcessList(time=sample.time, processes=readings)
                await asyncio.to_thread(self.store.save, sample)
            except Exception as exc:
                # SQL errors and validation messages may contain private values.
                logger.warning(
                    "Sample unavailable (%s). Retrying on next tick.", type(exc).__name__
                )
                return None
            async with self._updated:
                self.latest = sample
                self.processes = processes
                self._updated.notify_all()
            if self._on_sample is not None:
                try:
                    await self._on_sample(sample)
                except Exception as exc:
                    # Alerting has a separate transaction. A failed alert must
                    # never invalidate a committed measurement or kill sampling.
                    logger.warning("Alert evaluation unavailable (%s).", type(exc).__name__)
            return sample

    async def next_sample(self, previous: Sample | None) -> Sample:
        """Slow subscribers skip intermediate samples instead of accumulating a backlog."""
        async with self._updated, asyncio.timeout(MAX_AGE):
            await self._updated.wait_for(lambda: self.fresh and self.latest is not previous)
            assert self.latest is not None
            return self.latest

    async def run(self) -> None:
        """Keep a steady cadence. Skip missed ticks instead of catching up in bursts."""
        tick = time.monotonic()
        while not self._stop.is_set():
            tick += INTERVAL
            if tick <= time.monotonic():
                tick = time.monotonic() + INTERVAL
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=tick - time.monotonic())
            except TimeoutError:
                await self.sample()

    def stop(self) -> None:
        self._stop.set()
