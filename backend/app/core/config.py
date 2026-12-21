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

    BOOTSTRAP_ADMIN_EMAIL: str = ""
    BOOTSTRAP_ADMIN_PASSWORD: str = ""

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

    def validate_runtime(self) -> None:
        if self.is_production:
            if len(self.SECRET_KEY) < 32 or "insecure" in self.SECRET_KEY.lower() or "change" in self.SECRET_KEY.lower():
                raise RuntimeError("Production requires a strong SECRET_KEY set through the environment")
            if self.SECRET_KEY.startswith("replace-with"):
                raise RuntimeError("Production requires a real SECRET_KEY")
            if self.DATABASE_URL.startswith("sqlite"):
                raise RuntimeError("Production requires PostgreSQL, not SQLite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
