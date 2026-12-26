import asyncio
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from app import monitor
from app.collector import Collector
from app.monitor import Monitor, Traffic
from app.schemas import Sample
from app.storage import Store


def test_http_aggregates_weight_each_completed_request_equally() -> None:
    counters = Traffic()
    assert counters.summarize() == (None, None, 0)
    for code, elapsed_ms in [(200, 1), (304, 4), (400, 5), (503, 10)]:
        counters.record(code, elapsed_ms)
    assert counters.summarize() == (5, 50, 4)


def test_manual_cooldown_is_global_and_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Mock()
    clock.monotonic.side_effect = [7.0, 7.5, 12.0]
    monkeypatch.setattr(monitor, "time", clock)
    sampler = Monitor(Mock(spec=Collector), Mock(spec=Store))
    assert sampler.reserve_manual() == 0
    assert sampler.reserve_manual() == 4.5
    assert sampler.reserve_manual() == 0


def test_background_sampler_retries_and_only_publishes_after_saving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(monitor, "INTERVAL", 0.01)
    collector = Mock(spec=Collector)
    store = Mock(spec=Store)
    failed = Sample(time=datetime.now(UTC), cpu=40)
    committed = Sample(time=datetime.now(UTC), cpu=50)
    collector.collect.side_effect = [OSError(), (failed, []), (committed, [])]
    store.save.side_effect = [OSError(), None]
    sampler = Monitor(collector, store)

    async def run():
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(sampler.run())
            try:
                async with asyncio.timeout(2):
                    assert await sampler.next_sample(None) is committed
            finally:
                sampler.stop()

    asyncio.run(run())
    assert store.save.call_count == 2
    assert sampler.latest is committed
