"""Development-only demo user for the web client sign-in flow.

Created on API startup when ``app_env=development``. Never runs in staging
or production. Password is a well-known local demo secret (see frontend/README.md),
not read from a committed ``.env``.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.database import db_session_context
from app.models import Patient, User
from app.utils.security import get_password_hash

logger = logging.getLogger(__name__)

# Local web demo only. Do not reuse in production.
DEMO_EMAIL = "demo@MEDNEX.local"
DEMO_PASSWORD = "DemoPass123!"
DEMO_FULL_NAME = "Demo Clinician"
DEMO_ROLE = "doctor"
DEMO_PATIENT_NAME = "Demo Patient"


async def seed_development_demo() -> None:
    """Insert the demo clinician and a selectable patient if they are missing."""
    if settings.app_env != "development":
        return

    async with db_session_context() as db:
        user = await db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(
                email=DEMO_EMAIL,
                password_hash=get_password_hash(DEMO_PASSWORD),
                full_name=DEMO_FULL_NAME,
                role=DEMO_ROLE,
            )
            db.add(user)
            try:
                await db.flush()
            except IntegrityError:
                await db.rollback()
                user = await db.scalar(select(User).where(User.email == DEMO_EMAIL))
                if user is None:
                    raise
            else:
                logger.info("Development demo user seeded")

        existing_patient = await db.scalar(
            select(Patient).where(Patient.owner_user_id == user.id).limit(1)
        )
        if existing_patient is None:
            db.add(
                Patient(
                    owner_user_id=user.id,
                    linked_user_id=user.id,
                    full_name=DEMO_PATIENT_NAME,
                    date_of_birth=date(1990, 1, 15),
                    gender="other",
                    blood_group="O+",
                    height_cm=170,
                    weight_kg=70,
                )
            )
            logger.info("Development demo patient seeded")
