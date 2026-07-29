from app.config.settings import Settings


def test_local_development_defaults_skip_dependency_checks():
    settings = Settings(app_env="development")

    assert settings.postgres_host == "localhost"
    assert settings.redis_host == "localhost"
    assert settings.qdrant_host == "localhost"
    assert settings.dependency_checks_enabled is False
    assert settings.postgres_db == "healthos"


def test_plain_postgresql_override_is_normalized_for_asyncpg():
    settings = Settings(
        app_env="development",
        database_url_override="postgresql://healthos:healthos_dev_password@localhost:5432/healthos",
    )

    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.sync_database_url.startswith("postgresql+psycopg2://")
