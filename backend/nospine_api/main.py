from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import integrations, models, publishing
from .core import initialize_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_db()
    yield


app = FastAPI(
    title="NOSPINE Local API",
    description="Loopback-only API for local publishing data and direct-to-provider integrations.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:1420",
        "http://localhost:1420",
        "tauri://localhost",
        "http://tauri.localhost",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Nospine-Client"],
)


@app.middleware("http")
async def require_desktop_request(request: Request, call_next):
    if (
        request.url.path.startswith("/api/")
        and request.method != "OPTIONS"
        and request.headers.get("X-Nospine-Client") != "nospine-desktop"
    ):
        return JSONResponse(status_code=403, content={"detail": "Request must originate from NOSPINE Desktop"})
    return await call_next(request)


app.include_router(models.router)
app.include_router(integrations.router)
app.include_router(publishing.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "storage": "local"}
