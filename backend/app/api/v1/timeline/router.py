from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import TimelineEvent
from app.schemas import TimelineEventResponse

router = APIRouter(prefix="/timeline", tags=["timeline"])


@router.get("/patients/{patient_id}", response_model=list[TimelineEventResponse])
async def list_patient_timeline(
    patient_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[TimelineEventResponse]:
    offset = (page - 1) * page_size

    stmt = (
        select(TimelineEvent)
        .where(TimelineEvent.patient_id == patient_id)
        .order_by(TimelineEvent.event_date.desc(), TimelineEvent.created_at.desc())
        .limit(page_size)
        .offset(offset)
    )

    result = await db.execute(stmt)
    events = result.scalars().all()
    return [TimelineEventResponse.model_validate(event) for event in events]
