"""Environment-based application configuration."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "Deepfake Verification Platform"
    ENVIRONMENT: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "dev-only-insecure-secret-change-me-please-0123456789"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    MEDIA_URL_TTL_SECONDS: int = 300
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "strict"
    # Trust X-Real-IP from the bundled nginx proxy. Keep false when the API is exposed directly.
    TRUST_PROXY_HEADERS: bool = False
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"

    DATABASE_URL: str = "sqlite:///./storage/app.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    # torch keeps the pretrained AASIST audio model. Set onnx on a host with
    # torch keeps the pretrained AASIST audio model. Set onnx on a host with
    # little memory: it runs the exported graphs and never loads PyTorch.
    # auto picks onnx when ONNX Runtime is installed.
    INFERENCE_RUNTIME: str = "torch"  # auto | onnx | torch
    TASK_BACKEND: str = "local"  # local | celery | sync
    AUTO_CREATE_TABLES: bool = True

    STORAGE_ROOT: str = "./storage"
    # "local" keeps files on the disk only. "s3" mirrors every media file and
    # evidence artifact to S3-compatible storage (Cloudflare R2). Files are
    # deleted after each analysis by default, so this is rarely needed.
    STORAGE_BACKEND: str = "local"  # local | s3
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET: str = ""
    S3_REGION: str = "auto"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    # Keep no media: delete the uploaded file and its evidence images as soon as
    # the analysis result is saved. The scores, findings and report stay.
    DELETE_FILES_AFTER_ANALYSIS: bool = True
    MODEL_ARTIFACT_ROOT: str = "./ml/artifacts"
    AUDIO_MODEL_ARCH: str = "aasist"
    VIDEO_MODEL_ARCH: str = "xception"
    VIDEO_SAMPLE_INTERVAL_SECONDS: float = 0.5
    VIDEO_MAX_FRAMES: int = 60

    MAX_UPLOAD_MB: int = 50
    MAX_AUDIO_DURATION_SECONDS: int = 300
    MAX_VIDEO_DURATION_SECONDS: int = 120
    AUDIO_MIN_DURATION_SECONDS: float = 0.8
    # Model inference imports PyTorch (~530 MiB) and peaks above 1 GiB on audio.
    # Refuse to start a job below this headroom so a small host fails cleanly
    # instead of the kernel killing the whole API process.
    MIN_ANALYSIS_MEMORY_MB: int = 1400
    # The torch-free ONNX path needs far less memory than the PyTorch path.
    MIN_ANALYSIS_MEMORY_MB_ONNX: int = 300

    @field_validator("INFERENCE_RUNTIME")
    @classmethod
    def _check_inference_runtime(cls, value: str) -> str:
        value = value.lower()
        if value not in ("auto", "onnx", "torch"):
            raise ValueError("INFERENCE_RUNTIME must be auto, onnx or torch")
        return value

    RATE_LIMIT_PER_MINUTE: int = 240
    AUTH_RATE_LIMIT_PER_MINUTE: int = 20
    MEDIA_RETENTION_DAYS: int = 30

    WS_MAX_QUEUE: int = 8
    WS_IDLE_TIMEOUT_SECONDS: int = 60
    WS_MAX_MESSAGES: int = 3600
    WS_MAX_MESSAGE_BYTES: int = 1_500_000
    REALTIME_VIDEO_MIN_FRAMES: int = 5
    REALTIME_VIDEO_MAX_HISTORY: int = 30
    # Live windows and frames add codec, lighting, room-noise and camera
    # differences that the file calibration corpus does not contain. A live
    # score within this margin of the model threshold stays INCONCLUSIVE, not
    # SUSPICIOUS. The audio value comes from scoring 120 real and 60 synthetic
    # telephone-band windows with the dev-v0.6.0 model: real speech had a median
    # of 0.27 and a 90th percentile of 0.50, and only 1 of 120 windows reached
    # the threshold. The video value stays wide because edited and real frames
    # still overlap. See docs/LIMITATIONS.md.
    REALTIME_AUDIO_MARGIN: float = 0.05
    REALTIME_VIDEO_MARGIN: float = 0.25

    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""

    # --- Account verification and password recovery ---
    REQUIRE_EMAIL_VERIFICATION: bool = True
    EMAIL_VERIFICATION_TTL_MINUTES: int = 60 * 24
    PASSWORD_RESET_TTL_MINUTES: int = 30
    # Public origin of the frontend. Action links are built from it.
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    # --- Transactional email ---
    # development: never sends, records NOT_DELIVERED. resend: Resend API.
    # disabled: records SKIPPED. smtp is reserved for a future adapter.
    EMAIL_PROVIDER: str = "development"
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = ""
    EMAIL_FROM_NAME: str = "Deepfake Verification Platform"
    EMAIL_TIMEOUT_SECONDS: float = 10.0
    EMAIL_MAX_ATTEMPTS: int = 3
    EMAIL_RETRY_BACKOFF_SECONDS: float = 0.5
    RESEND_API_URL: str = "https://api.resend.com/emails"

    # --- Database connection pool (PostgreSQL) ---
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT_SECONDS: int = 10
    RUN_MIGRATIONS_ON_START: bool = False
    # Run the retention cleanup once at startup. The free host has no cron, so
    # this keeps expired media and stored objects from piling up unnoticed.
    RUN_RETENTION_ON_START: bool = True

    @field_validator("EMAIL_PROVIDER")
    @classmethod
    def _check_email_provider(cls, value: str) -> str:
        value = value.strip().lower() or "disabled"
        if value not in ("development", "resend", "smtp", "disabled"):
            raise ValueError("EMAIL_PROVIDER must be development, resend, smtp or disabled")
        return value

    @field_validator("STORAGE_BACKEND")
    @classmethod
    def _check_storage_backend(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in ("local", "s3"):
            raise ValueError("STORAGE_BACKEND must be local or s3")
        return value

    @field_validator("TASK_BACKEND")
    @classmethod
    def _check_task_backend(cls, value: str) -> str:
        value = value.lower()
        if value not in ("local", "celery", "sync"):
            raise ValueError("TASK_BACKEND must be local, celery or sync")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def storage_root(self) -> Path:
        p = Path(self.STORAGE_ROOT)
        return p if p.is_absolute() else (ROOT / p).resolve()

    @property
    def model_artifact_root(self) -> Path:
        p = Path(self.MODEL_ARTIFACT_ROOT)
        return p if p.is_absolute() else (ROOT / p).resolve()

    @property
    def resolved_database_url(self) -> str:
        url = self.DATABASE_URL
        if url.startswith("sqlite:///./") or url.startswith("sqlite:///../"):
            rel = url.replace("sqlite:///", "", 1)
            absolute = (ROOT / rel).resolve()
            absolute.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{absolute.as_posix()}"
        return url

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() in ("production", "prod")

    @property
    def frontend_base_url(self) -> str:
        return self.FRONTEND_BASE_URL.rstrip("/")

    @property
    def email_configured(self) -> bool:
        if self.EMAIL_PROVIDER == "resend":
            return bool(self.RESEND_API_KEY and self.EMAIL_FROM)
        return self.EMAIL_PROVIDER in ("development", "smtp", "disabled")

    def validate_runtime(self) -> None:
        if self.is_production:
            if len(self.SECRET_KEY) < 32 or "insecure" in self.SECRET_KEY.lower() or "change" in self.SECRET_KEY.lower():
                raise RuntimeError("Production requires a strong SECRET_KEY set through the environment")
            if self.SECRET_KEY.startswith("replace-with"):
                raise RuntimeError("Production requires a real SECRET_KEY")
            if self.DATABASE_URL.startswith("sqlite"):
                raise RuntimeError("Production requires PostgreSQL, not SQLite")
            if self.STORAGE_BACKEND == "s3":
                missing = [
                    name
                    for name in ("S3_ENDPOINT_URL", "S3_BUCKET", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY")
                    if not getattr(self, name).strip()
                ]
                if missing:
                    raise RuntimeError("STORAGE_BACKEND=s3 requires: " + ", ".join(missing))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
