from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Doctor, Document, TimelineEvent, User, Visit
from app.schemas import TimelineEventResponse
from app.services.access import require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/timeline", tags=["timeline"])


@router.get("/me", response_model=list[TimelineEventResponse])
async def list_my_unified_timeline(
    page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[TimelineEventResponse]:
    if (current_user.role or "").lower() != "patient":
        raise HTTPException(status_code=403, detail="Patient account required")
    from app.models import Patient
    patient_ids_result = await db.execute(select(Patient.id).where(or_(Patient.owner_user_id == current_user.id, Patient.linked_user_id == current_user.id)))
    patient_ids = list(patient_ids_result.scalars().all())
    if not patient_ids:
        return []
    offset = (page - 1) * page_size
    result = await db.execute(select(TimelineEvent).where(TimelineEvent.patient_id.in_(patient_ids)).order_by(TimelineEvent.event_date.desc(), TimelineEvent.created_at.desc()).limit(page_size).offset(offset))
    events = list(result.scalars().all())
    for pid in {event.patient_id for event in events}:
        await record_audit(db, user=current_user, patient_id=pid, action="read", resource_type="unified_timeline", resource_id=pid)
    return [TimelineEventResponse.model_validate(event) for event in events]


@router.get("/patients/{patient_id}", response_model=list[TimelineEventResponse])
async def list_patient_timeline(
    patient_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TimelineEventResponse]:
    await require_patient_scope(db, current_user, patient_id)
    offset = (page - 1) * page_size

    stmt = select(TimelineEvent).where(TimelineEvent.patient_id == patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin", "doctor"} and current_user.hospital_id is not None:
        local_visit_ids = select(Visit.id).where(Visit.hospital_id == current_user.hospital_id)
        local_document_ids = select(Document.id).where(
            or_(Document.hospital_id == current_user.hospital_id, Document.visit_id.in_(local_visit_ids))
        )
        stmt = stmt.where(
            or_(
                (TimelineEvent.source_table == "visits") & TimelineEvent.source_id.in_(local_visit_ids),
                (TimelineEvent.source_table == "documents") & TimelineEvent.source_id.in_(local_document_ids),
            )
        )
    stmt = stmt.order_by(TimelineEvent.event_date.desc(), TimelineEvent.created_at.desc()).limit(page_size).offset(offset)

    result = await db.execute(stmt)
    events = result.scalars().all()
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="read",
        resource_type="timeline",
        resource_id=patient_id,
    )
    return [TimelineEventResponse.model_validate(event) for event in events]
