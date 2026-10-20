from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Doctor, Patient, User, Visit
from app.schemas import VisitCreate, VisitUpdate
from app.services.access import is_staff


async def list_visits(
    *,
    db: AsyncSession,
    skip: int = 0,
    limit: int = 100,
    viewer: User | None = None,
) -> list[Visit]:
    stmt = select(Visit)
    if viewer is not None and is_staff(viewer) and viewer.hospital_id is not None:
        if (viewer.role or "").lower() == "admin":
            stmt = stmt.where(Visit.hospital_id == viewer.hospital_id)
        elif (viewer.role or "").strip().lower().replace("-", "_") == "doctor":
            doctor = await db.scalar(select(Doctor).where(Doctor.user_id == viewer.id))
            if doctor is None:
                return []
            # A doctor's queue must contain only visits assigned to that doctor.
            # Filtering by patient IDs would accidentally expose every visit for
            # a patient after just one visit had been assigned to this doctor.
            stmt = stmt.where(
                Visit.hospital_id == viewer.hospital_id,
                Visit.doctor_id == doctor.id,
            )
    elif viewer is not None and not is_staff(viewer):
        stmt = stmt.join(Patient, Visit.patient_id == Patient.id).where(
            or_(
                Patient.owner_user_id == viewer.id,
                Patient.linked_user_id == viewer.id,
            )
        )
    result = await db.execute(stmt.offset(skip).limit(limit))
    return list(result.scalars().all())


async def get_visit(*, db: AsyncSession, visit_id: UUID) -> Visit | None:
    return await db.get(Visit, visit_id)


async def create_visit(*, db: AsyncSession, payload: VisitCreate) -> Visit:
    values = payload.model_dump()
    # A visit with a clinician assigned starts in the assigned queue.
    values["status"] = "assigned" if values.get("doctor_id") else "scheduled"
    visit = Visit(**values)
    db.add(visit)
    await db.commit()
    await db.refresh(visit)
    return visit


async def update_visit(*, db: AsyncSession, visit_id: UUID, payload: VisitUpdate) -> Visit:
    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(visit, field, value)

    await db.commit()
    await db.refresh(visit)
    return visit


async def delete_visit(*, db: AsyncSession, visit_id: UUID) -> None:
    visit = await db.get(Visit, visit_id)
    if visit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")

    await db.delete(visit)
    await db.commit()
