"""Two roles for a private single-worker installation. No browser-stored API tokens."""

import os
import re
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.requests import HTTPConnection
from starlette.types import Scope

from app.inputs import no_body, no_query

type Role = Literal["admin", "viewer"]
COOKIE = "cloudpulse_session"
TTL = 8 * 3600
PREFIX = "/api/v1/auth"
PUBLIC = {PREFIX + action for action in ("/session", "/login", "/logout")}
# Deny writes by default. These POST requests compute a report without modifying the host.
REPORTS = {
    "/api/v1/costs/report",
    "/api/v1/costs/export",
    *(f"/api/v1/assistant/{s}/report" for s in ("local", "sandbox", "example")),
}
INGEST = "/api/v1/devices/ingest"


def token(role: Role) -> str:
    value = os.environ.get(f"CLOUDPULSE_{role.upper()}_TOKEN", "")
    if not value:
        try:
            value = Path(f"/run/secrets/cloudpulse_{role}").read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError):
            pass
    if not re.fullmatch("[a-f0-9]{64}", value):
        raise RuntimeError(f"Configure a random 64-character hex {role} token.")
    return value


class Access:
    def __init__(self) -> None:
        mode = os.getenv("CLOUDPULSE_AUTH", "local")
        if mode not in ("local", "required"):
            raise RuntimeError("Use CLOUDPULSE_AUTH=local or required.")
        self.required = mode == "required"
        self.sessions: dict[str, tuple[Role, float]] = {}
        self.keys: dict[Role, str] = {}
        if self.required:
            self.keys = {"admin": token("admin"), "viewer": token("viewer")}
            if self.keys["admin"] == self.keys["viewer"]:
                raise RuntimeError("Admin and viewer tokens must be distinct.")

    def bearer(self, scope: Scope) -> Role | None:
        headers = HTTPConnection(scope).headers.getlist("authorization")
        if len(headers) != 1 or not headers[0].isascii():
            return None
        for role, key in self.keys.items():
            if secrets.compare_digest(headers[0], "Bearer " + key):
                return role
        return None

    def role(self, scope: Scope) -> Role | None:
        if not self.required:
            return "admin"
        conn = HTTPConnection(scope)
        if "authorization" in conn.headers:
            return self.bearer(scope)
        handle = conn.cookies.get(COOKIE, "")
        session = self.sessions.get(handle)
        if session and session[1] > time.monotonic():
            return session[0]
        self.sessions.pop(handle, None)
        return None

    def denial(self, scope: Scope) -> int | None:
        path = scope["path"]
        method = scope.get("method", "GET")
        if not self.required or path in PUBLIC or (method == "POST" and path == INGEST):
            return None
        # Scrapers intentionally use bearer credentials. A browser session is
        # scoped to /api/v1 and is never accepted as a Prometheus credential.
        role = self.bearer(scope) if path == "/metrics" else self.role(scope)
        if not role:
            return 401
        if role == "viewer":
            if path in ("/metrics", "/api/v1/observability/traces"):
                return 403
            if method not in ("GET", "HEAD") and not (method == "POST" and path in REPORTS):
                return 403
        return None

    def issue(self, role: Role) -> str:
        now = time.monotonic()
        self.sessions = {key: s for key, s in self.sessions.items() if s[1] > now}
        if len(self.sessions) >= 128:
            self.sessions.pop(next(iter(self.sessions)))
        handle = secrets.token_urlsafe(32)
        self.sessions[handle] = (role, now + TTL)
        return handle


router = APIRouter(
    prefix=PREFIX, tags=["Access"], dependencies=[Depends(no_body), Depends(no_query)]
)


@router.get("/session")
async def session(request: Request) -> dict:
    policy: Access = request.app.state.access
    return {"required": policy.required, "role": policy.role(request.scope)}


@router.post("/login")
async def login(request: Request, response: Response) -> dict:
    """Exchange a role key for a short-lived opaque handle on this private tunnel."""
    policy: Access = request.app.state.access
    role = policy.bearer(request.scope)
    if not role:
        raise HTTPException(401, "Invalid access token.")
    policy.sessions.pop(request.cookies.get(COOKIE, ""), None)
    response.set_cookie(
        COOKIE,
        policy.issue(role),
        httponly=True,
        samesite="strict",
        path="/api/v1",
        secure=request.url.scheme == "https",
        max_age=TTL,
    )
    return {"required": True, "role": role}


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response) -> None:
    request.app.state.access.sessions.pop(request.cookies.get(COOKIE, ""), None)
    response.delete_cookie(COOKIE, path="/api/v1", httponly=True, samesite="strict")
