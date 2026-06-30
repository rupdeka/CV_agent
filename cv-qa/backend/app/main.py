from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import router as api_router
from . import sync as sync_mod


app = FastAPI(title="CV Q&A", version="0.1.0")
app.include_router(api_router, prefix="/api")


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

if FRONTEND_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIR / "assets")), name="assets")


@app.on_event("startup")
def _startup() -> None:
    # Start watching the configured cloud-synced folder (Google Drive local path).
    sync_mod.start_watcher()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))

