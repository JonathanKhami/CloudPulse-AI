"""Enforce local access and measure HTTP traffic outside sandbox and analysis routes.

Exclude troubleshooting, analysis and sandbox traffic so
a rejected scenario or an experimental burst cannot inflate local API errors.
"""

import re
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.monitor import Monitor

EXCLUDED_PATH = re.compile(
    r"/api/v1/(?:assistant|analytics|costs|anomalies|sandbox|"
    r"incidents/sandbox|notifications/sandbox)(?:/|$)"
)
LOOPBACK_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?")


def local_request(scope: Scope) -> bool:
    client = scope.get("client")
    if not client or client[0] not in ("127.0.0.1", "::1"):
        return False
    headers = Headers(scope=scope)
    hosts = headers.getlist("host")
    if len(hosts) != 1 or not LOOPBACK_HOST.fullmatch(hosts[0].lower()):
        return False
    # Console clients may omit Origin. Browsers must stay on this exact origin,
    # including the port, even when connecting over WebSocket through Vite.
    origins = headers.getlist("origin")
    scheme = "https" if scope["scheme"] in ("https", "wss") else "http"
    if origins and origins != [f"{scheme}://{hosts[0]}"]:
        return False
    return headers.get("sec-fetch-site") in (None, "same-origin", "none")


class LocalTelemetry:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        if scope["path"] != "/health" and not local_request(scope):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                error = JSONResponse({"detail": "Local same-origin access only."}, status_code=403)
                await error(scope, receive, send)
            return

        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)

        monitor: Monitor = scope["app"].state.monitor
        started = time.perf_counter()
        status = 500

        async def observe(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, observe)
        finally:
            if not EXCLUDED_PATH.match(scope["path"]):
                monitor.traffic.record(status, 1000 * (time.perf_counter() - started))
