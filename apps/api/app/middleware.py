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
    r"/api/v1/(?:devices|auth|releases|observability|assistant|analytics|costs|anomalies|sandbox|"
    r"incidents/sandbox|notifications/sandbox)(?:/|$)"
)
LOOPBACK_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?")


def local_request(scope: Scope, *, private_tunnel: bool = False) -> bool:
    client = scope.get("client")
    if not client or (not private_tunnel and client[0] not in ("127.0.0.1", "::1")):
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
    return headers.getlist("sec-fetch-site") in ([], ["same-origin"], ["none"])


class LocalTelemetry:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        policy = scope["app"].state.access
        path = scope["path"]
        static = path in ("/", "/index.html", "/pulse.svg") or path.startswith("/assets/")
        public = path == "/health" or (static and scope.get("method") == "GET")
        denied = None
        if not public:
            if not local_request(scope, private_tunnel=policy.required):
                denied = 403
            else:
                denied = policy.denial(scope)
        if denied:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                reason = "Authentication required." if denied == 401 else "Access denied."
                error = JSONResponse(
                    {"detail": reason}, status_code=denied, headers={"Cache-Control": "no-store"}
                )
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
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                if policy.required:
                    headers["X-Content-Type-Options"] = "nosniff"
                    headers["Referrer-Policy"] = "no-referrer"
                    headers["Content-Security-Policy"] = (
                        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                        "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                        "object-src 'none'; form-action 'self'"
                    )
            await send(message)

        try:
            await self.app(scope, receive, observe)
        finally:
            if not static and path != "/metrics" and not EXCLUDED_PATH.match(path):
                monitor.traffic.record(status, 1000 * (time.perf_counter() - started))
