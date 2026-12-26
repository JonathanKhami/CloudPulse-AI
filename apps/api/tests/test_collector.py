"""Exercise the sampler against controlled counters, without sleeping or generating load."""

from contextlib import nullcontext
from datetime import UTC
from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

from app import collector
from app.collector import Collector

OWNER = (501, 501, 501)


def nic(received=0, sent=0):
    return SimpleNamespace(bytes_recv=received, bytes_sent=sent)


def process():
    proc = Mock(spec=psutil.Process)
    proc.oneshot.return_value = nullcontext()
    proc.is_running.return_value = True
    proc.uids = Mock(return_value=OWNER)
    proc.status.return_value = psutil.STATUS_RUNNING
    proc.name.return_value = "Demo Worker"
    proc.create_time.return_value = 1.0
    proc.cpu_times.return_value = SimpleNamespace(user=10.0, system=2.0)
    proc.memory_info.return_value = SimpleNamespace(rss=3 * 1024**2)
    return proc


@pytest.fixture
def host(monkeypatch):
    data = SimpleNamespace(
        tick=0.0,
        cpu=SimpleNamespace(user=12, system=5, nice=3, idle=20),
        network={"en0": nic(), "en1": nic(), "lo0": nic(), "lo": nic()},
        memory=SimpleNamespace(total=1000, available=250, percent=75.0),
        disk=SimpleNamespace(total=4000, used=1900, percent=50.0),
        processes={},
    )
    monkeypatch.setattr(collector, "monotonic", lambda: data.tick)
    monkeypatch.setattr(collector, "os", SimpleNamespace(getuid=lambda: 501, geteuid=lambda: 501))
    monkeypatch.setattr(collector, "_ShortNameProcess", data.processes.__getitem__)
    monkeypatch.setattr(psutil, "POSIX", True)
    monkeypatch.setattr(psutil, "pids", lambda: list(data.processes))
    monkeypatch.setattr(psutil, "cpu_times", lambda: data.cpu)
    monkeypatch.setattr(psutil, "net_io_counters", Mock(return_value=data.network))
    monkeypatch.setattr(psutil, "virtual_memory", lambda: data.memory)
    monkeypatch.setattr(psutil, "disk_usage", Mock(return_value=data.disk))
    monkeypatch.setattr(psutil, "boot_time", lambda: 100.0)
    return data


def test_warmup_capacities_and_measured_rates(host):
    sampler = Collector()
    first, _ = sampler.collect(None, None, 0)
    assert first.time.tzinfo is UTC
    assert first.source == first.host == "local"
    assert first.cpu is first.inbound is first.outbound is None
    assert first.uptime_seconds == int(first.time.timestamp()) - 100
    assert (first.memory, first.memory_used_bytes, first.memory_total_bytes) == (75, 750, 1000)
    assert (first.disk, first.disk_used_bytes, first.disk_total_bytes) == (50, 1900, 4000)
    psutil.disk_usage.assert_called_once_with("/")
    psutil.net_io_counters.assert_called_once_with(pernic=True, nowrap=False)

    host.tick += 2.5
    host.cpu.user += 1
    host.cpu.idle += 3
    host.network.update(en0=nic(2_000_000, 625_000), en1=nic(500_000), lo0=nic(20), lo=nic(80))
    second, _ = sampler.collect(12.5, 5, 20)
    assert second.cpu == 25
    assert (second.inbound, second.outbound) == (8, 2)
    assert (second.latency, second.error_rate, second.requests) == (12.5, 5, 20)


def test_linux_guest_time_is_already_counted_and_io_wait_is_idle(host):
    sampler = Collector()
    sampler.collect(None, None, 0)
    host.cpu.user += 3
    host.cpu.guest = 2
    host.cpu.irq = 1
    host.cpu.iowait = 6
    assert sampler.collect(None, None, 0)[0].cpu == 40
    assert sampler.collect(None, None, 0)[0].cpu is None  # no ticks elapsed
    host.cpu.user = 0
    assert sampler.collect(None, None, 0)[0].cpu is None  # counter reset


def test_host_without_posix_uids_or_nice_times_still_reports_cpu(host, monkeypatch):
    monkeypatch.setattr(psutil, "POSIX", False)
    monkeypatch.setattr(psutil, "pids", Mock(side_effect=AssertionError))
    monkeypatch.setattr(collector, "os", SimpleNamespace())
    host.cpu = SimpleNamespace(user=2, system=4, idle=5)
    sampler = Collector()
    sampler.collect(None, None, 0)
    host.tick += 5
    host.cpu.system += 1
    host.cpu.idle += 4
    sample, processes = sampler.collect(None, None, 0)
    assert sample.cpu == 20
    assert not processes


def test_adapter_changes_and_resets_start_new_baselines(host):
    sampler = Collector()

    def rates():
        host.tick += 1
        sample, _ = sampler.collect(None, None, 0)
        return sample.inbound, sample.outbound

    rates()
    host.network["utun0"] = nic(1_000_000)
    assert rates() == (None, None)
    assert rates() == (0, 0)  # real idle interval
    host.network.update(utun0=nic(0), en0=nic(2_000_000))
    assert rates() == (None, None)  # aggregate increased but utun0 reset
    host.network["en0"] = nic(2_125_000)
    assert rates() == (1, 0)
    host.network.clear()
    assert rates() == (None, None)


def test_missing_os_counters_leave_gaps_without_losing_api_data(host, monkeypatch):
    sampler = Collector()
    sampler.collect(None, None, 0)
    host.memory.total = 0
    with monkeypatch.context() as unavailable:
        unavailable.setattr(psutil, "cpu_times", Mock(side_effect=OSError))
        unavailable.setattr(psutil, "boot_time", Mock(side_effect=RuntimeError))
        unavailable.setattr(psutil, "disk_usage", Mock(side_effect=PermissionError))
        unavailable.setattr(psutil, "net_io_counters", Mock(side_effect=NotImplementedError))
        unavailable.setattr(psutil, "pids", Mock(side_effect=psutil.AccessDenied))
        partial, rows = sampler.collect(10, 0, 1)
        assert partial.cpu is partial.inbound is partial.disk is partial.memory is None
        assert partial.uptime_seconds is None
        assert partial.latency == 10 and not rows
    host.tick += 1
    recovered, _ = sampler.collect(None, None, 0)
    assert recovered.disk == 50
    assert recovered.cpu is recovered.inbound is None


def test_process_one_core_scale_and_pid_reuse(host):
    sampler = Collector()
    proc = host.processes[123] = process()
    _, rows = sampler.collect(None, None, 0)
    assert rows[0].model_dump() == dict(pid=123, name="Demo Worker", memory_mib=3, cpu=None)
    host.tick += 2
    proc.cpu_times.return_value.user += 3
    assert sampler.collect(None, None, 0)[1][0].cpu == 150
    host.tick += 2
    proc.create_time.return_value += 1
    assert sampler.collect(None, None, 0)[1][0].cpu is None
    host.processes.clear()
    assert sampler.collect(None, None, 0)[1] == []
    assert not sampler._process_times


def test_process_access_checks_and_partial_readings(host):
    procs = host.processes
    procs.update({pid: process() for pid in range(1, 8)})
    procs[1].uids.return_value = (501, 0, 0)
    procs[2].uids.side_effect = psutil.AccessDenied
    procs[3].status.return_value = psutil.STATUS_ZOMBIE
    procs[4].name.side_effect = psutil.NoSuchProcess(4)
    procs[5].is_running.return_value = False
    procs[6].uids.side_effect = [OWNER, (502, 502, 502)]
    procs[7].memory_info.side_effect = psutil.AccessDenied
    _, rows = Collector().collect(None, None, 0)
    assert [row.pid for row in rows] == [7]
    assert rows[0].memory_mib is None
    procs[1].name.assert_not_called()
    procs[2].name.assert_not_called()


@pytest.mark.skipif(not psutil.POSIX, reason="psutil expands truncated names on POSIX only")
def test_short_name_never_expands_to_arguments(monkeypatch):
    # Exercise psutil's fallback for names truncated by the kernel on POSIX.
    proc = collector._ShortNameProcess()
    short = "abcdefghijklmno"
    monkeypatch.setattr(proc, "_proc", SimpleNamespace(name=lambda: short))
    monkeypatch.setattr(psutil.Process, "cmdline", Mock(side_effect=AssertionError))
    assert proc.name() == short
    for value in ["/private/path", "flag --arg", "KEY=value", "bad\udcff", "bad\nname"]:
        assert collector._display_name(value) == "Unnamed process"
