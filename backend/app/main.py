"""RoktoLoop API. Run: uvicorn app.main:app --reload (from backend/)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from roktoloop_core.contributions import ContributionError

from .config import settings
from .db import SessionLocal, init_db
from .routers import admin, auth, donors, notifications, public, requests
from .services.alerting import run_due
from .services.notify import dispatch_pending

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("roktoloop")

STATUS_FOR = {
    "REQUEST_NOT_FOUND": 404, "CONTRIB_NOT_FOUND": 404, "DONOR_NOT_FOUND": 404,
    "CONTRIB_FORBIDDEN": 403,
    "CONTRIB_UNITS_NOT_INTEGER": 422, "CONTRIB_UNITS_TOO_LOW": 422, "CONTRIB_UNITS_ABOVE_DONOR_MAX": 422,
    "INVALID_BLOOD_GROUP": 422, "INVALID_UNITS": 422, "UNKNOWN_HOSPITAL": 422, "DEADLINE_TOO_SOON": 422,
    "DEADLINE_TOO_FAR": 422, "INVALID_URGENCY": 422, "INVALID_PHONE": 422,
}


async def worker_loop(stop: asyncio.Event) -> None:
    """Single in-process worker: QDPA waves, hold/request expiry, notification dispatch."""
    while not stop.is_set():
        try:
            await asyncio.to_thread(run_due, SessionLocal)
            await asyncio.to_thread(_dispatch)
        except Exception:
            log.exception("worker tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.worker_interval)
        except asyncio.TimeoutError:
            pass


def _dispatch() -> None:
    db = SessionLocal()
    try:
        dispatch_pending(db)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    stop = asyncio.Event()
    task = asyncio.create_task(worker_loop(stop)) if settings.worker_enabled else None
    yield
    stop.set()
    if task:
        await task


app = FastAPI(title="RoktoLoop API", version="0.1.0", lifespan=lifespan,
              # Interactive API docs are for development only; hidden in production.
              docs_url=None if settings.is_prod else "/api/docs",
              redoc_url=None, openapi_url=None if settings.is_prod else "/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["content-type", "x-requested-with"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(self)")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.exception_handler(ContributionError)
async def domain_error(_: Request, e: ContributionError):
    return JSONResponse(status_code=STATUS_FOR.get(e.code, 409), content={"detail": {"code": e.code, **e.data}})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, e: RequestValidationError):
    fields = [{"field": ".".join(str(x) for x in err["loc"][1:]), "type": err["type"]} for err in e.errors()]
    return JSONResponse(status_code=422, content={"detail": {"code": "VALIDATION_ERROR", "fields": fields}})


@app.exception_handler(Exception)
async def unhandled(_: Request, e: Exception):
    log.exception("unhandled error")
    return JSONResponse(status_code=500, content={"detail": {"code": "SERVER_ERROR"}})  # no internals leaked


for r in (public.router, auth.router, donors.router, requests.router, notifications.router, admin.router):
    app.include_router(r)

# Production: serve the built React app from the same origin (one free web service).
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": {"code": "NOT_FOUND"}})
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
