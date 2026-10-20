"""Optional medication hints for local Whisper (never logged)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_MAX_MEDICATION_NAMES = 20


def _medication_display_name(medication: Any) -> str | None:
    for attr in ("medicine_name", "name", "generic_name", "drug_name"):
        value = getattr(medication, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


async def medication_transcription_hints(
    db: AsyncSession | None,
    patient_id: UUID | None,
    *,
    request_id: str,
) -> tuple[str | None, str | None]:
    """Return (hotwords, initial_prompt) from current medications when available.

    Failures are swallowed so STT still works if the record layer is mid-change.
    Medication names are PHI — they are never written to logs.
    """
    if db is None or patient_id is None:
        return None, None

    try:
        from sqlalchemy import select

        from app.models import Medication
    except Exception:
        logger.info(
            "STT medication hints skipped (models unavailable) request_id=%s",
            request_id,
        )
        return None, None

    try:
        result = await db.execute(
            select(Medication).where(Medication.patient_id == patient_id)
        )
        names: list[str] = []
        seen: set[str] = set()
        for medication in result.scalars().all():
            name = _medication_display_name(medication)
            if name is None:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            names.append(name)
            if len(names) >= _MAX_MEDICATION_NAMES:
                break
    except Exception:
        logger.info(
            "STT medication hints skipped (lookup failed) request_id=%s",
            request_id,
        )
        return None, None

    if not names:
        return None, None

    hotwords = " ".join(names)
    initial_prompt = "Medical dictation. Medications include: " + ", ".join(names) + "."
    return hotwords, initial_prompt
