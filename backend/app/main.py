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
from app.database.session import SessionLocal, database_dialect, database_healthy
from app.services.mailer import provider_status
from app.services.storage import StorageService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("app.main")


def _run_migrations() -> None:
    """Apply Alembic migrations at startup when the flag is enabled."""
    from alembic import command
    from alembic.config import Config as AlembicConfig

    from app.core.config import ROOT

    cfg = AlembicConfig(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    logger.info("Running database migrations (RUN_MIGRATIONS_ON_START=true)")
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_runtime()
    StorageService(settings.storage_root)  # ensure private storage directories exist
    if settings.RUN_MIGRATIONS_ON_START:
        _run_migrations()
    if settings.AUTO_CREATE_TABLES:
        create_tables()
    seed_roles()
    bootstrap_admin()
    email = provider_status()
    if not email["produces_real_delivery"]:
        logger.warning(
            "Email provider '%s' does not deliver real messages. Verification and reset links will not reach users "
            "until EMAIL_PROVIDER=resend and RESEND_API_KEY, EMAIL_FROM are set.",
            email["provider"],
        )
    logger.info("Database dialect: %s", database_dialect())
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
    if settings.RUN_RETENTION_ON_START:
        try:
            from app.services.retention import expire_old_media

            removed = expire_old_media()
            if removed:
                logger.info("Retention removed %s expired media items at startup", removed)
        except Exception:  # noqa: BLE001 - cleanup must not block startup
            logger.exception("Retention cleanup failed at startup")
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
    db_ok = database_healthy()
    return {
        "status": "ok" if db_ok else "degraded",
        "service": settings.APP_NAME,
        "database": "ok" if db_ok else "unavailable",
        "database_dialect": database_dialect(),
        "email_provider": provider_status()["provider"],
        "email_delivery_configured": provider_status()["produces_real_delivery"],
        "email_verification_required": bool(settings.REQUIRE_EMAIL_VERIFICATION),
        "audio_model": settings.AUDIO_MODEL_ARCH,
        "video_model": settings.VIDEO_MODEL_ARCH,
        "separation_policy": "Audio and video pipelines are independent. No combined fake score exists.",
    }
