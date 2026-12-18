"""FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import admin, analysis, auth, evidence, media, models, realtime, reports, verification
from app.core.config import settings
from app.database.init_db import bootstrap_admin, create_tables, seed_roles
from app.database.session import SessionLocal
from app.services.model_registry_service import sync_model_versions
from app.services.storage import StorageService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_runtime()
    StorageService(settings.storage_root)  # ensure private storage directories exist
    if settings.AUTO_CREATE_TABLES:
        create_tables()
    seed_roles()
    bootstrap_admin()
    try:
        db = SessionLocal()
        try:
            sync_model_versions(db)
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        logger.exception("Model registry sync failed; analysis endpoints may report missing models")
    if settings.TASK_BACKEND == "sync":
        logger.warning("TASK_BACKEND=sync: queued analysis jobs require a manual worker call (test mode).")
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description=(
        "Independent audio and video deepfake detection, identity verification and communication security assessment. "
        "Audio and video findings are never merged into one score."
    ),
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
    response.headers.setdefault("Cache-Control", "no-store")
    if settings.is_production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_request: Request, exc: StarletteHTTPException):
    headers = getattr(exc, "headers", None)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=headers)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server error: %s", exc.__class__.__name__)
    return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content={"detail": "Internal server error"})


PREFIX = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=PREFIX)
app.include_router(media.router, prefix=PREFIX)
app.include_router(evidence.router, prefix=PREFIX)
app.include_router(analysis.router, prefix=PREFIX)
app.include_router(verification.router, prefix=PREFIX)
app.include_router(reports.router, prefix=PREFIX)
app.include_router(models.router, prefix=PREFIX)
app.include_router(admin.router, prefix=PREFIX)
app.include_router(realtime.router, prefix=PREFIX)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": settings.APP_NAME}


@app.get(PREFIX + "/health", tags=["system"])
def api_health():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "audio_model": settings.AUDIO_MODEL_ARCH,
        "video_model": settings.VIDEO_MODEL_ARCH,
        "separation_policy": "Audio and video pipelines are independent. No combined fake score exists.",
    }
