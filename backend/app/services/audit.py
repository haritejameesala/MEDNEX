"""Insert-only PHI access log. IDs and action labels only — never names or transcripts."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, User


async def record_audit(
    db: AsyncSession,
    *,
    user: User,
    patient_id: UUID,
    action: str,
    resource_type: str,
    resource_id: UUID,
    intake_modality: str | None = None,
) -> AuditLog:
    """Append one audit row. Callers must not pass PHI text."""
    row = AuditLog(
        user_id=user.id,
        patient_id=patient_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        intake_modality=intake_modality,
    )
    db.add(row)
    await db.flush()
    return row
