"""Private deployment entry point. Serve the built dashboard and API on one origin."""

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.main import app

if not app.state.access.required:
    raise RuntimeError("The deployment server requires CLOUDPULSE_AUTH=required.")

WEB = Path(__file__).resolve().parents[2] / "web" / "dist"
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/")
@app.get("/index.html")
async def dashboard() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/pulse.svg")
async def icon() -> FileResponse:
    return FileResponse(WEB / "pulse.svg")
