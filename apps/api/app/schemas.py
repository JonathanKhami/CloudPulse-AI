"""Validated wire types shared by the collector, storage, REST and WebSocket."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

Percent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Measurement = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0)]
Host = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,128}$")]


class Sample(BaseModel):
    """A missing measurement is null. CPU, memory, disk and error rate are percentages."""

    model_config = ConfigDict(extra="forbid")
    time: AwareDatetime
    source: Literal["local"] = "local"
    host: Host = "local"
    cpu: Percent | None = None
    memory: Percent | None = None
    memory_used_bytes: Count | None = None
    memory_total_bytes: Count | None = None
    disk: Percent | None = None
    disk_used_bytes: Count | None = None
    disk_total_bytes: Count | None = None
    inbound: Measurement | None = Field(default=None, description="Received Mbps")
    outbound: Measurement | None = Field(default=None, description="Sent Mbps")
    uptime_seconds: Count | None = None
    latency: Measurement | None = Field(default=None, description="Mean API response time in ms")
    error_rate: Percent | None = Field(default=None, description="API responses with status >= 400")
    requests: Count = 0

    @field_validator("time")
    @classmethod
    def normalize_timestamp(cls, timestamp: datetime) -> datetime:
        return timestamp.astimezone(UTC)


class ProcessReading(BaseModel):
    """Short process names only. One logical CPU at full utilization equals 100%."""

    model_config = ConfigDict(extra="forbid")
    pid: Count
    name: str
    cpu: Measurement | None = None
    memory_mib: Measurement | None = None


class ProcessList(BaseModel):
    time: AwareDatetime
    processes: list[ProcessReading]


class History(BaseModel):
    samples: list[Sample]
    backend: Literal["sqlite", "postgresql"]
    interval_seconds: int
    platform: str
