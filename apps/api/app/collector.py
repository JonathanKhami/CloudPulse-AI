"""Read one local snapshot per call. The caller owns the sampling interval."""

import os
from collections.abc import Callable
from datetime import UTC, datetime
from time import monotonic

import psutil

from app.schemas import ProcessReading, Sample

# A protected process, disappearing interface or unavailable OS counter should
# leave a gap for that reading, without discarding the rest of the snapshot.
_READ_ERRORS = (psutil.Error, OSError, RuntimeError, ValueError, OverflowError)
type _CpuTimes = tuple[float, float]
type _Network = dict[str, tuple[int, int]]
type _ProcessKey = tuple[int, float]


def _read[T](read: Callable[[], T]) -> T | None:
    try:
        return read()
    except _READ_ERRORS:
        return None


def _cpu_times() -> _CpuTimes:
    # psutil.cpu_percent(None) keeps thread-local state. Our samples may run on
    # different worker threads, so keep the two cumulative totals ourselves.
    times = psutil.cpu_times()
    # Linux guest times are already included in user/nice, and iowait is idle.
    busy = times.user + times.system
    busy += sum(getattr(times, field, 0) for field in ("nice", "irq", "softirq", "steal"))
    return busy, times.idle + getattr(times, "iowait", 0)


def _cpu_percent(old: _CpuTimes | None, new: _CpuTimes | None) -> float | None:
    if old is None or new is None:
        return None
    busy, idle = new[0] - old[0], new[1] - old[1]
    if busy < 0 or idle < 0 or busy + idle == 0:
        return None
    return round(100 * busy / (busy + idle), 2)


def _network_counters() -> _Network:
    # Avoid global wrap compensation so we can recognize actual counter resets.
    counters = psutil.net_io_counters(pernic=True, nowrap=False) or {}
    return {
        name: (stats.bytes_recv, stats.bytes_sent)
        for name, stats in counters.items()
        if name not in {"lo", "lo0"}
    }


def _network_rates(
    old: _Network | None, new: _Network | None, seconds: float
) -> tuple[float | None, float | None]:
    # Summing before checking each interface would hide resets and count the
    # entire lifetime traffic of a newly connected adapter as one spike.
    if not old or not new or new.keys() != old.keys() or seconds <= 0:
        return None, None
    received = sent = 0
    for name, (rx, tx) in new.items():
        prev_rx, prev_tx = old[name]
        if rx < prev_rx or tx < prev_tx:
            return None, None
        received += rx - prev_rx
        sent += tx - prev_tx
    factor = 8 / (seconds * 1_000_000)
    return round(received * factor, 6), round(sent * factor, 6)


class _ShortNameProcess(psutil.Process):
    def cmdline(self) -> list[str]:
        # psutil.name() on POSIX normally reads argv to expand a truncated
        # kernel name. Keep the short name and never fetch process arguments.
        return []


def _display_name(name: str) -> str:
    # A process can set its own name, including control bytes and paths.
    if not name.strip() or not name.isprintable() or any(c in name for c in ("/", "\\", " -", "=")):
        return "Unnamed process"
    return name.strip()


class Collector:
    """One instance per sequential sampler. Only the previous counters are retained."""

    def __init__(self) -> None:
        self._last_tick: float | None = None
        self._cpu: _CpuTimes | None = None
        self._network: _Network | None = None
        self._process_times: dict[_ProcessKey, float] = {}

    def collect(
        self, latency: float | None, error_rate: float | None, requests: int
    ) -> tuple[Sample, list[ProcessReading]]:
        timestamp = datetime.now(UTC)
        tick = monotonic()
        seconds = tick - self._last_tick if self._last_tick is not None else 0.0
        cpu = _read(_cpu_times)
        network = _read(_network_counters)
        inbound, outbound = _network_rates(self._network, network, seconds)
        usage = _cpu_percent(self._cpu, cpu)
        self._last_tick, self._cpu, self._network = tick, cpu, network

        memory = _read(psutil.virtual_memory)
        disk = _read(lambda: psutil.disk_usage("/"))
        if memory and (memory.total <= 0 or not 0 <= memory.available <= memory.total):
            memory = None
        if disk and (disk.total <= 0 or not 0 <= disk.used <= disk.total):
            disk = None
        boot = _read(psutil.boot_time)
        uptime = timestamp.timestamp() - boot if boot is not None else None

        sample = Sample(
            time=timestamp,
            cpu=usage,
            memory=memory.percent if memory else None,
            # Available includes reclaimable caches, unlike "free" memory.
            memory_used_bytes=memory.total - memory.available if memory else None,
            memory_total_bytes=memory.total if memory else None,
            disk=disk.percent if disk else None,
            disk_used_bytes=disk.used if disk else None,
            disk_total_bytes=disk.total if disk else None,
            inbound=inbound,
            outbound=outbound,
            uptime_seconds=int(uptime) if uptime is not None and uptime >= 0 else None,
            latency=latency,
            error_rate=error_rate,
            requests=requests,
        )
        return sample, self._processes(seconds)

    def _processes(self, seconds: float) -> list[ProcessReading]:
        previous, self._process_times = self._process_times, {}
        if not psutil.POSIX or os.getuid() != os.geteuid():
            return []
        owner = (os.getuid(),) * 3  # real, effective and saved IDs must all match
        rows = []
        for pid in _read(psutil.pids) or []:
            try:
                process = _ShortNameProcess(pid)
                with process.oneshot():
                    if process.uids() != owner or process.status() == psutil.STATUS_ZOMBIE:
                        continue
                    key = pid, process.create_time()
                    name = _display_name(process.name())
                    times = _read(process.cpu_times)
                    memory = _read(process.memory_info)
                # Recheck after leaving the cache in case the PID changed hands.
                if not process.is_running() or process.uids() != owner:
                    continue
            except _READ_ERRORS:
                continue

            cpu = None
            if times is not None:
                used = times.user + times.system
                self._process_times[key] = used
                before = previous.get(key)
                if before is not None and seconds > 0 and used >= before:
                    # One logical core at saturation is 100%. Parallel work may exceed it.
                    cpu = round(100 * (used - before) / seconds, 2)
            rows.append(
                ProcessReading(
                    pid=pid,
                    name=name,
                    cpu=cpu,
                    memory_mib=round(memory.rss / 1024**2, 3) if memory else None,
                )
            )
        return rows
