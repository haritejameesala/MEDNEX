from app.config.settings import Settings, normalize_async_database_url, normalize_sync_database_url


def test_local_development_defaults_to_postgresql(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(app_env="development", _env_file=None)
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.sync_database_url.startswith("postgresql+psycopg://")
    assert settings.is_sqlite is False
    assert settings.redis_host == "localhost"
    assert settings.qdrant_host == "localhost"
    assert settings.dependency_checks_enabled is False
    assert settings.intake_use_cloud_llm is False


def test_intake_use_cloud_llm_env_override(monkeypatch):
    monkeypatch.setenv("INTAKE_USE_CLOUD_LLM", "true")
    settings = Settings(app_env="development", _env_file=None)
    assert settings.intake_use_cloud_llm is True


def test_postgresql_override_is_used_and_normalized():
    settings = Settings(app_env="development", database_url_override="postgresql://mednex:secret@localhost:5432/mednex", _env_file=None)
    assert settings.database_url == "postgresql+asyncpg://mednex:secret@localhost:5432/mednex"
    assert settings.sync_database_url == "postgresql+psycopg://mednex:secret@localhost:5432/mednex"
    assert settings.is_sqlite is False


def test_postgres_scheme_is_normalized():
    assert normalize_async_database_url("postgres://mednex:secret@localhost:5432/mednex").startswith("postgresql+asyncpg://")


def test_sqlite_override_remains_available_for_isolated_tests():
    settings = Settings(app_env="development", database_url_override="sqlite:///./test.db", _env_file=None)
    assert settings.database_url == "sqlite+aiosqlite:///./test.db"
    assert settings.sync_database_url == "sqlite:///./test.db"
    assert settings.is_sqlite is True


def test_sync_url_normalization():
    assert normalize_sync_database_url("postgresql+asyncpg://u:p@localhost/db") == "postgresql+psycopg://u:p@localhost/db"
