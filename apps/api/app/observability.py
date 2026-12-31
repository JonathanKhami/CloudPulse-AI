"""Per-worker request metrics and opt-in, bounded local OpenTelemetry traces."""

import json
import os
import time
from collections import deque
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, datetime
from threading import Lock

from fastapi import FastAPI, Response
from fastapi.routing import APIRoute, iter_route_contexts
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import SpanKind, StatusCode, format_span_id, format_trace_id
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__

METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}
TRACES = "/api/v1/observability/traces"
SERVICE = "cloudpulse-api"


class RequestTrace(BaseModel):
    trace_id: str
    span_id: str
    time: datetime
    method: str
    route: str
    status: int
    duration_ms: float


class TraceList(BaseModel):
    enabled: bool
    traces: list[RequestTrace]


class LocalExporter(SpanExporter):
    """Export only explicitly selected fields, even if the SDK adds metadata."""

    def __init__(self) -> None:
        self._traces = deque[RequestTrace](maxlen=100)
        self._lock = Lock()

    def snapshot(self) -> list[RequestTrace]:
        with self._lock:
            return list(self._traces)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            if not span.context or not span.attributes or not span.end_time or not span.start_time:
                continue
            record = RequestTrace(
                trace_id=format_trace_id(span.context.trace_id),
                span_id=format_span_id(span.context.span_id),
                time=datetime.fromtimestamp(span.start_time / 1e9, UTC),
                method=span.attributes["http.request.method"],
                route=span.attributes["http.route"],
                status=span.attributes["http.response.status_code"],
                duration_ms=round((span.end_time - span.start_time) / 1e6, 3),
            )
            with self._lock:
                self._traces.appendleft(record)
            print(
                json.dumps(
                    {
                        "event": "http.request",
                        "service": SERVICE,
                        "version": __version__,
                        **record.model_dump(mode="json"),
                    },
                    separators=(",", ":"),
                ),
                flush=True,
            )
        return SpanExportResult.SUCCESS


class ObserveRequests:
    def __init__(
        self,
        app: ASGIApp,
        registry: CollectorRegistry,
        exporter: LocalExporter | None,
        routes: dict[int, str],
    ) -> None:
        self.app = app
        self.routes = routes
        self.requests = Counter(
            "cloudpulse_http_requests",
            "HTTP requests by method, registered route template and response status.",
            ("method", "route", "status"),
            registry=registry,
        )
        self.duration = Histogram(
            "cloudpulse_http_request_duration_seconds",
            "HTTP handler duration in seconds, including response transmission.",
            ("method", "route"),
            registry=registry,
        )
        self.tracer = None
        if exporter:
            # No global provider, resource discovery, OTLP transport or background thread.
            provider = TracerProvider(
                resource=Resource({"service.name": SERVICE, "service.version": __version__}),
                sampler=ALWAYS_ON,
                shutdown_on_exit=False,
            )
            provider.add_span_processor(SimpleSpanProcessor(exporter))
            self.tracer = provider.get_tracer(SERVICE, __version__)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in {"/metrics", TRACES}:
            return await self.app(scope, receive, send)

        method = scope["method"] if scope["method"] in METHODS else "_OTHER"
        started = time.perf_counter()
        status = 500
        context = (
            self.tracer.start_as_current_span(
                method,
                context=Context(),  # Never trust an inbound trace ID, baggage or sampling decision.
                kind=SpanKind.SERVER,
                record_exception=False,
                set_status_on_exception=False,
            )
            if self.tracer
            else nullcontext()
        )
        with context as span:

            async def observe(message: Message) -> None:
                nonlocal status
                if message["type"] == "http.response.start":
                    status = message["status"]
                    if span and span.is_recording():
                        trace_id = format_trace_id(span.get_span_context().trace_id)
                        MutableHeaders(scope=message)["X-Trace-Id"] = trace_id
                await send(message)

            try:
                await self.app(scope, receive, observe)
            finally:
                elapsed = time.perf_counter() - started
                # Unknown paths and pre-routing access denials share one bounded label.
                route = self.routes.get(id(scope.get("route")), "unmatched")
                self.requests.labels(method, route, str(status)).inc()
                self.duration.labels(method, route).observe(elapsed)
                if span:
                    span.update_name(f"{method} {route}")
                    span.set_attributes(
                        {
                            "http.request.method": method,
                            "http.route": route,
                            "http.response.status_code": status,
                        }
                    )
                    if status >= 500:
                        span.set_status(StatusCode.ERROR)


def install_observability(application: FastAPI) -> None:
    """Call once after registering the API routes. Access control applies to both readers."""
    # Avoid the process, runtime and other collectors in the global Prometheus registry.
    registry = CollectorRegistry()
    exporter = LocalExporter() if os.getenv("CLOUDPULSE_OBSERVABILITY") == "1" else None

    @application.get("/metrics", tags=["Observability"], response_class=Response)
    def metrics() -> Response:
        """Prometheus exposition for this worker, excluding the scrape itself."""
        return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @application.get(TRACES, tags=["Observability"])
    def traces() -> TraceList:
        """Return up to 100 recent HTTP server spans, newest first."""
        return TraceList(
            enabled=exporter is not None, traces=exporter.snapshot() if exporter else []
        )

    routes = {
        id(item.original_route): item.path_format
        for item in iter_route_contexts(application.routes)
        if isinstance(item.original_route, APIRoute) and item.path_format
    }
    application.add_middleware(ObserveRequests, registry=registry, exporter=exporter, routes=routes)
