"""
Logging configuration.

Configures Python's standard `logging` module once, at application startup,
so every module in the app (and every later phase's OCR/extraction/RAG
workers) gets consistent, structured log output without reconfiguring
logging itself.

Two formats are supported, chosen via `settings.log_format`:
  - "console": human-readable, good for local development
  - "json": one JSON object per line, good for log aggregation in
    staging/production (e.g. shipped to a log collector)

Usage elsewhere in the app:
    import logging
    logger = logging.getLogger(__name__)
    logger.info("Something happened", extra={"document_id": doc_id})
"""

import json
import logging
import logging.config
import sys
from datetime import datetime, timezone
from typing import Any

from app.config.settings import settings


class JSONFormatter(logging.Formatter):
    """Renders each log record as a single line of JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Include any exception info, if present.
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        # Include structured extras passed via `logger.info(..., extra={...})`,
        # skipping the standard LogRecord attributes.
        standard_attrs = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__)
        for key, value in record.__dict__.items():
            if key not in standard_attrs and key not in payload:
                payload[key] = value

        return json.dumps(payload, default=str)


def configure_logging() -> None:
    """
    Apply logging configuration for the whole process.

    Called once from `app.main` on startup (and from the Celery worker
    entrypoint once tasks exist, in Phase 2), so both the API process and
    background workers log consistently.
    """
    formatter_name = "json" if settings.log_format == "json" else "console"

    logging_config: dict[str, Any] = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "console": {
                "format": (
                    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
                ),
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
            "json": {
                "()": JSONFormatter,
            },
        },
        "handlers": {
            "default": {
                "class": "logging.StreamHandler",
                "formatter": formatter_name,
                "stream": sys.stdout,
            },
        },
        "root": {
            "level": settings.log_level,
            "handlers": ["default"],
        },
        "loggers": {
            # Quiet down noisy third-party loggers; keep the app's own
            # loggers at the configured level.
            "uvicorn.access": {"level": "WARNING", "propagate": True},
            "sqlalchemy.engine": {
                "level": "WARNING" if not settings.app_debug else "INFO",
                "propagate": True,
            },
        },
    }

    logging.config.dictConfig(logging_config)

    logger = logging.getLogger(__name__)
    logger.info(
        "Logging configured",
        extra={"log_level": settings.log_level, "log_format": settings.log_format},
    )
