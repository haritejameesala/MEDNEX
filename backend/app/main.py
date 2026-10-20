"""
FastAPI application entrypoint.

Application entrypoint. Versioned authentication, patient, hospital, doctor,
visit, document, chat, summary, timeline, imaging, retrieval, report, drug
interaction, and speech routes are mounted below.

What this file *does* do:
  - Configures logging for the whole process.
    - Creates the FastAPI app with a `lifespan` handler that initializes
    the SQL schema in PostgreSQL
    and optionally verifies Redis and Qdrant.
  - Ensures the local storage root directory exists.
  - Exposes a single `/health` endpoint for Docker healthchecks and manual
    verification (see README.md's "Commands to run the project").
"""

import logging
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi import FastAPI

from app.api.v1 import (
    auth_router,
    activity_router,
    consent_router,
    doctors_router,
    documents_router,
    hospitals_router,
    patients_router,
    prescriptions_router,
    chat_router,
    summary_router,
    timeline_router,
    visits_router,
    xray_router,
    rag_router,
    reports_router,
    drug_interactions_router,
    stt_router,
)
from app.config import settings
from app.config.cors import configure_cors
from app.config.logging_config import configure_logging
from app.core.database import check_database_connection, init_db
from app.core.qdrant import create_collection_if_not_exists
from app.core.qdrant_client import check_qdrant_connection
from app.core.redis_client import check_redis_connection, close_redis_connection
from app.services.demo_seed import seed_development_demo
from app.storage.local_storage import ensure_storage_root_exists

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifespan handler.

    Runs once on startup (before the app accepts requests) and once on
    shutdown. Startup here is intentionally verification-only — it does
    creates tables via `init_db()` in PostgreSQL. It does not fail
    hard on a down optional dependency, since
    during `docker compose up` the api container can start slightly
    before redis/qdrant finish their own startup. It logs clearly
    either way so the failure is visible immediately.
    """
    logger.info("Starting %s (env=%s)", settings.app_name, settings.app_env)

    ensure_storage_root_exists()

    await init_db()

    try:
        await seed_development_demo()
    except Exception:
        logger.exception("Development demo seed failed")

    try:
        create_collection_if_not_exists()
    except Exception:
        logger.exception("Qdrant collection initialization failed")

    if settings.dependency_checks_enabled:
        db_ok = await check_database_connection()
        redis_ok = await check_redis_connection()
        qdrant_ok = check_qdrant_connection()

        logger.info(
            "Dependency check complete",
            extra={
                "database_connected": db_ok,
                "redis_connected": redis_ok,
                "qdrant_connected": qdrant_ok,
            },
        )
        if not (db_ok and redis_ok and qdrant_ok):
            logger.warning(
                "One or more dependencies were unreachable at startup — "
                "check `docker compose ps` and container logs."
            )
    else:
        logger.info("Dependency checks disabled for local development startup")

    yield

    logger.info("Shutting down %s", settings.app_name)
    await close_redis_connection()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=settings.app_name,
        description=(
            "AI-Powered Personal Health Platform — backend API. "
            "MEDNEX API for personal health records and AI-assisted workflows."
        ),
        version="0.1.0",
        debug=settings.app_debug,
        lifespan=lifespan,
    )

    configure_cors(app)
    app.include_router(auth_router, prefix=settings.api_v1_prefix)
    app.include_router(activity_router, prefix=settings.api_v1_prefix)
    app.include_router(consent_router, prefix=settings.api_v1_prefix)
    app.include_router(patients_router, prefix=settings.api_v1_prefix)
    app.include_router(prescriptions_router, prefix=settings.api_v1_prefix)
    app.include_router(hospitals_router, prefix=settings.api_v1_prefix)
    app.include_router(doctors_router, prefix=settings.api_v1_prefix)
    app.include_router(visits_router, prefix=settings.api_v1_prefix)
    app.include_router(documents_router, prefix=settings.api_v1_prefix)
    app.include_router(chat_router, prefix=settings.api_v1_prefix)
    app.include_router(summary_router, prefix=settings.api_v1_prefix)
    app.include_router(timeline_router, prefix=settings.api_v1_prefix)
    app.include_router(xray_router, prefix=settings.api_v1_prefix)
    app.include_router(rag_router, prefix=settings.api_v1_prefix)
    app.include_router(reports_router, prefix=settings.api_v1_prefix)
    app.include_router(drug_interactions_router, prefix=settings.api_v1_prefix)
    app.include_router(stt_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["system"])
    async def health_check() -> dict:
        """
        Health check endpoint.

        Reports whether the API process is up and whether each infrastructure
        dependency is currently reachable. Used by:
          - Manual verification after `docker compose up` (see README.md)
          - Future container orchestration healthchecks, if deployed beyond
            docker-compose

        Note: this checks *current* connectivity on every call (cheap pings),
        not a cached startup-time result, so it stays accurate if a dependency
        goes down mid-run.
        """
        if settings.dependency_checks_enabled:
            db_ok = await check_database_connection()
            redis_ok = await check_redis_connection()
            qdrant_ok = check_qdrant_connection()
            all_ok = db_ok and redis_ok and qdrant_ok
        else:
            db_ok = redis_ok = qdrant_ok = True
            all_ok = True

        return {
            "status": "ok" if all_ok else "degraded",
            "app_name": settings.app_name,
            "app_env": settings.app_env,
            "database_engine": "sqlite" if settings.is_sqlite else "postgresql",
            "dependencies": {
                "database": "up" if db_ok else "down",
                "redis": "up" if redis_ok else "down",
                "qdrant": "up" if qdrant_ok else "down",
            },
        }

    @app.get("/", tags=["system"])
    async def root() -> dict:
        """Minimal root endpoint — confirms the API is reachable at all."""
        return {
            "message": f"{settings.app_name} API is running.",
            "phase": "Phase 0 — project foundation",
            "docs_url": "/docs",
        }

    return app


app = create_app()
