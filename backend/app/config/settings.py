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


class Settings(BaseSettings):
    """
    Typed application configuration.

    Values are populated from environment variables (which docker-compose
    injects from `.env`), falling back to the defaults below for local,
    non-containerized development.
    """

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -------------------------------------------------------------------
    # App
    # -------------------------------------------------------------------
    app_name: str = Field(default="HealthOS")
    app_env: Literal["development", "staging", "production"] = Field(
        default="development"
    )
    app_debug: bool = Field(default=True)
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO")
    log_format: Literal["console", "json"] = Field(default="console")

    # -------------------------------------------------------------------
    # PostgreSQL
    # -------------------------------------------------------------------
    postgres_user: str = Field(default="healthos")
    postgres_password: str = Field(default="healthos_dev_password")
    postgres_db: str = Field(default="healthos")
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432)

    # Allows a full override via DATABASE_URL if ever needed (e.g. a managed
    # Postgres instance in production with a connection string that doesn't
    # decompose cleanly into the fields above).
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

    @computed_field  # type: ignore[misc]
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy connection string (asyncpg driver)."""
        if self.database_url_override:
            normalized = self.database_url_override.strip()
            if normalized.startswith("postgresql://"):
                return normalized.replace("postgresql://", "postgresql+asyncpg://", 1)
            return normalized
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @computed_field  # type: ignore[misc]
    @property
    def sync_database_url(self) -> str:
        """Sync connection string — used only by Alembic migrations."""
        if self.database_url_override:
            normalized = self.database_url_override.strip()
            if normalized.startswith("postgresql://"):
                return normalized.replace("postgresql://", "postgresql+psycopg2://", 1)
            if normalized.startswith("postgresql+asyncpg://"):
                return normalized.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
            return normalized
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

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
    qdrant_host: str = Field(default="localhost")
    qdrant_port: int = Field(default=6333)
    qdrant_collection_name: str = Field(default="healthos_documents")
    dependency_checks_enabled: bool = Field(default=False)

    # -------------------------------------------------------------------
    # Celery
    # -------------------------------------------------------------------
    celery_broker_url: str = Field(default="redis://redis:6379/0")
    celery_result_backend: str = Field(default="redis://redis:6379/1")

    # -------------------------------------------------------------------
    # Local file storage (MVP — see app/storage/local_storage.py)
    # -------------------------------------------------------------------
    local_storage_root: str = Field(default="/app/storage_data")
    local_storage_base_url: str = Field(default="/static/uploads")

    # -------------------------------------------------------------------
    # CORS
    # -------------------------------------------------------------------
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:8501,http://127.0.0.1:3000,http://127.0.0.1:8501"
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
        default="llama-3.3-70b-versatile",
        alias="GROQ_MODEL",
    )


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
