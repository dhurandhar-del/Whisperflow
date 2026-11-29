"""MediMantra v2 API: a modular monolith behind a same-origin ingress.

Run: uvicorn medimantra.main:app --port 8000
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .access.routes import router as access_router
from .config import settings
from .db import close_pools
from .errors import APIError, api_error_handler
from .health.routes import router as health_router
from .help.routes import router as help_router
from .help.twilio_webhook import router as twilio_router
from .identity import emulator
from .identity.routes import router as identity_router
from .memory.routes import router as notes_router
from .schedules.routes import router as schedules_router
from .visits.routes import clinician as clinician_router
from .visits.routes import router as visits_router
from .vitals.routes import router as vitals_router
from .voice.routes import router as voice_router
from .webhooks import router as webhooks_router

log = logging.getLogger("medimantra.api")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
ID_RE = re.compile(r"[0-9a-fA-F-]{32,36}|/invite/[^/]+")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    yield
    close_pools()


app = FastAPI(title="MediMantra v2 API", version="2.0.0", lifespan=lifespan,
              docs_url="/v2/docs" if settings().env != "production" else None, openapi_url="/v2/openapi.json")


@app.middleware("http")
async def ingress(request: Request, call_next):
    rid = request.headers.get("x-request-id")
    rid = rid if rid and len(rid) <= 64 and rid.replace("-", "").isalnum() else uuid.uuid4().hex
    request.state.request_id = rid
    start = time.perf_counter()
    path = request.url.path
    # Mutations must come from our own origin (CSRF defence on top of SameSite).
    if request.method not in SAFE_METHODS and path.startswith("/v2/") and not path.startswith("/v2/webhooks/"):
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        if origin and origin.rstrip("/") != settings().public_origin.rstrip("/"):
            return _deny(rid, "bad_origin")
        if not origin and site not in (None, "same-origin", "none"):
            return _deny(rid, "bad_origin")
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > settings().max_image_bytes + 65536:
        return JSONResponse({"error": {"code": "request_too_large", "retryable": False, "request_id": rid}}, status_code=413)
    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if path.startswith("/v2/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    # Redacted access log: method, route template, status, latency. No bodies, no IDs.
    log.info("%s %s %s %.0fms rid=%s", request.method, ID_RE.sub("{id}", path), response.status_code,
             (time.perf_counter() - start) * 1000, rid)
    return response


def _deny(rid: str, code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "retryable": False, "request_id": rid}}, status_code=403,
                        headers={"Cache-Control": "no-store"})


app.add_exception_handler(APIError, api_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = sorted({".".join(str(p) for p in e["loc"][1:]) for e in exc.errors()})
    return JSONResponse(
        {"error": {"code": "invalid_request", "retryable": False, "request_id": request.state.request_id,
                   "detail": {"fields": fields}}},
        status_code=422, headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(Exception)
async def unexpected(request: Request, exc: Exception):
    log.exception("unhandled %s rid=%s", type(exc).__name__, getattr(request.state, "request_id", "?"))
    return JSONResponse({"error": {"code": "internal_error", "retryable": True,
                                   "request_id": getattr(request.state, "request_id", None)}},
                        status_code=500, headers={"Cache-Control": "no-store"})


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/readyz")
def readyz():
    from .db import actor_tx, retrieval_tx
    from .ratelimit import client

    checks = {}
    try:
        with actor_tx(None) as cur:
            cur.execute("select 1")
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "down"
    try:
        client().ping()
        checks["redis"] = "ok"
    except Exception:
        checks["redis"] = "down"
    try:
        with retrieval_tx() as cur:
            v = cur.execute("select version_id from guide_pointer").fetchone()
        checks["guides"] = "ok" if v else "unpublished"
    except Exception:
        checks["guides"] = "down"
    status = 200 if checks["database"] == "ok" else 503
    return JSONResponse({"checks": checks}, status_code=status)


for r in (identity_router, schedules_router, notes_router, vitals_router, health_router, access_router, visits_router,
          clinician_router, help_router, twilio_router, voice_router, webhooks_router):
    app.include_router(r)

if settings().idp_emulator and settings().env != "production":
    app.include_router(emulator.router)
