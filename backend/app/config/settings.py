"""
Application settings.

Loads and validates every environment variable the app needs, once, at
import time. Every other module reads configuration through the `settings`
singleton defined at the bottom of this file — nothing else should call
`os.environ` or `os.getenv` directly.

Uses pydantic-settings (Pydantic v2) so values are type-checked and fail
fast (at startup, not at first use) if something required is missing or
malformed.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DATABASE_URL = "postgresql+asyncpg://mednex:mednex_dev_password@localhost:5432/mednex"


def normalize_async_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs for SQLAlchemy's async driver."""
    value = url.strip()
    if value.startswith("postgres://"):
        return "postgresql+asyncpg://" + value[len("postgres://"):]
    if value.startswith("postgresql://"):
        return "postgresql+asyncpg://" + value[len("postgresql://"):]
    if value.startswith("postgresql+psycopg://"):
        return "postgresql+asyncpg://" + value[len("postgresql+psycopg://"):]
    if value.startswith("sqlite:///"):
        return "sqlite+aiosqlite:///" + value[len("sqlite:///"):]
    return value


def normalize_sync_database_url(url: str) -> str:
    """Normalize URLs for synchronous tooling such as migrations."""
    value = url.strip()
    if value.startswith("postgresql+asyncpg://"):
        return "postgresql+psycopg://" + value[len("postgresql+asyncpg://"):]
    if value.startswith("postgres://"):
        return "postgresql+psycopg://" + value[len("postgres://"):]
    if value.startswith("postgresql://"):
        return "postgresql+psycopg://" + value[len("postgresql://"):]
    if value.startswith("sqlite+aiosqlite:///"):
        return "sqlite:///" + value[len("sqlite+aiosqlite:///"):]
    return value


class Settings(BaseSettings):
    """
    Typed application configuration.

    Values are populated from environment variables (which docker-compose
    injects from `.env`), falling back to the defaults below for local,
    non-containerized development.
    """

    model_config = SettingsConfigDict(
        env_file=_PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )

    # -------------------------------------------------------------------
    # App
    # -------------------------------------------------------------------
    app_name: str = Field(default="MEDNEX")
    app_env: Literal["development", "staging", "production"] = Field(
        default="development"
    )
    app_debug: bool = Field(default=True)
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO")
    log_format: Literal["console", "json"] = Field(default="console")

    # -------------------------------------------------------------------
    # Database — PostgreSQL by default; DATABASE_URL can override it.
    # SQLite remains supported for isolated tests only.
    # -------------------------------------------------------------------
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

    @computed_field  # type: ignore[misc]
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL, PostgreSQL by default."""
        return normalize_async_database_url(self.database_url_override or _DEFAULT_DATABASE_URL)

    @computed_field  # type: ignore[misc]
    @property
    def sync_database_url(self) -> str:
        """Synchronous SQLAlchemy URL for migration tools."""
        return normalize_sync_database_url(self.database_url_override or _DEFAULT_DATABASE_URL)

    @computed_field  # type: ignore[misc]
    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    # -------------------------------------------------------------------
    # Redis
    # -------------------------------------------------------------------
    redis_host: str = Field(default="localhost")
    redis_port: int = Field(default=6379)
    redis_db: int = Field(default=0)
    redis_url_override: str | None = Field(default=None, alias="REDIS_URL")

    @computed_field  # type: ignore[misc]
    @property
    def redis_url(self) -> str:
        if self.redis_url_override:
            return self.redis_url_override
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    # -------------------------------------------------------------------
    # Qdrant
    # -------------------------------------------------------------------
    qdrant_host: str = Field(default="localhost", alias="QDRANT_HOST")
    qdrant_port: int = Field(default=6333, alias="QDRANT_PORT")
    qdrant_collection_name: str = Field(default="mednex_documents", alias="QDRANT_COLLECTION")
    dependency_checks_enabled: bool = Field(default=False)

    # -------------------------------------------------------------------
    # Celery
    # -------------------------------------------------------------------
    celery_broker_url: str = Field(default="redis://redis:6379/0")
    celery_result_backend: str = Field(default="redis://redis:6379/1")

    # -------------------------------------------------------------------
    # Local file storage (MVP — see app/storage/local_storage.py)
    # -------------------------------------------------------------------
    local_storage_root: str = Field(default=str(_PROJECT_ROOT / "storage_data"))
    local_storage_base_url: str = Field(default="/static/uploads")

    # -------------------------------------------------------------------
    # CORS
    # -------------------------------------------------------------------
    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000"
    )
    cors_allow_credentials: bool = Field(default=True)
    cors_allow_methods: list[str] = Field(default=["*"])
    cors_allow_headers: list[str] = Field(default=["*"])

    # -------------------------------------------------------------------
    # Security placeholders
    # (defined now so the settings shape is stable; consumed starting
    # Phase 1's auth module — no auth logic exists yet in Phase 0)
    # -------------------------------------------------------------------
    secret_key: str = Field(default="change_this_to_a_random_64_char_secret")
    access_token_expire_minutes: int = Field(default=1440)
    algorithm: str = Field(default="HS256")
    # -------------------------------------------------------------------
    # Groq
    # -------------------------------------------------------------------
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(
        default="openai/gpt-oss-20b",
        alias="GROQ_MODEL",
    )
    # Visit intake (OCR / voice extract) stays on-device by default.
    # Chat, RAG, and reports may still use GROQ_API_KEY independently.
    intake_use_cloud_llm: bool = Field(default=False, alias="INTAKE_USE_CLOUD_LLM")
    # -------------------------------------------------------------------
    # Local STT (faster-whisper). Keys owned by the STT agent; keep if present.
    # -------------------------------------------------------------------
    stt_enabled: bool = Field(default=True, alias="STT_ENABLED")
    stt_model: str = Field(default="base.en", alias="STT_MODEL")
    stt_device: str = Field(default="cpu", alias="STT_DEVICE")
    stt_compute_type: str = Field(default="int8", alias="STT_COMPUTE_TYPE")
    stt_fallback_model: str = Field(default="tiny.en", alias="STT_FALLBACK_MODEL")


@lru_cache
def get_settings() -> Settings:
    """
    Cached settings accessor.

    `lru_cache` ensures the environment is parsed and validated exactly
    once per process, and every caller gets the same instance.
    """
    return Settings()


# Module-level singleton — the conventional import used throughout the app:
#   from app.config import settings
settings = get_settings()
