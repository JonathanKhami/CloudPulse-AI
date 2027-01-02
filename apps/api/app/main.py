import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app import __version__, access
from app.assistant import Assistant
from app.collector import Collector
from app.detection import AnalysisService
from app.incident_service import IncidentService
from app.inputs import invalid_input
from app.middleware import LocalTelemetry
from app.monitor import Monitor
from app.notifications import router as notification_router
from app.observability import install_observability
from app.routes import (
    analytics,
    anomalies,
    assistant,
    costs,
    devices,
    health,
    incidents,
    metrics,
    releases,
)
from app.storage import Store


def create_app(database_url: str | None = None, *, demo: bool = False) -> FastAPI:
    if demo and database_url is None:
        raise ValueError("A demo requires a separate database.")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store = await asyncio.to_thread(Store, database_url)
        try:
            service = IncidentService(store)
            application.state.incidents = service
            await service.restore()
            application.state.analysis = AnalysisService(store)
            application.state.assistant = Assistant(store)
            monitor = Monitor(await asyncio.to_thread(Collector), store, service.observe)
            application.state.monitor = monitor
            if not demo:
                await monitor.sample()
            async with asyncio.TaskGroup() as tasks:
                if not demo:
                    tasks.create_task(monitor.run())
                tasks.create_task(service.run())
                try:
                    yield
                finally:
                    monitor.stop()
                    service.stop()
        finally:
            await asyncio.to_thread(store.close)

    policy = access.Access()
    application = FastAPI(
        openapi_url=None if policy.required else "/openapi.json",
        title="CloudPulse AI",
        version=__version__,
        description=(
            "Temporary sandbox with synthetic incidents, cited reports and local request traces. "
            "Host monitoring and device enrollment are disabled."
            if demo
            else "Read observations from the machine running this API. "
            "Subscribe at /api/v1/metrics/stream over WebSocket for live JSON samples. "
            "Manage local alerts or run isolated synthetic failures in the sandbox. "
            "Review local anomaly scores or replay a separate labeled benchmark. "
            "Analyze local performance and preview AWS cost reports from approved CSV files. "
            "Synthetic readings are kept separate from host measurements."
        ),
        lifespan=lifespan,
    )
    application.add_exception_handler(RequestValidationError, invalid_input)
    application.state.access = policy
    application.state.revision = None if demo else releases.current_revision()
    application.add_middleware(LocalTelemetry)
    application.include_router(access.router)
    application.include_router(releases.router, prefix="/api/v1")
    application.include_router(health.router)
    if not demo:
        # No manual sampling, live stream, process list or device enrollment in a demo.
        application.include_router(metrics.router, prefix="/api/v1")
        application.include_router(devices.router, prefix="/api/v1")
    application.include_router(incidents.router, prefix="/api/v1")
    application.include_router(costs.router, prefix="/api/v1")
    application.include_router(analytics.router, prefix="/api/v1")
    application.include_router(assistant.router, prefix="/api/v1")
    application.include_router(anomalies.router, prefix="/api/v1")
    application.include_router(notification_router, prefix="/api/v1")
    install_observability(application)
    return application


app = create_app()
