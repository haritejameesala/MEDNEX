from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Doctor, Patient, User, Visit
from app.schemas import PatientCreate, PatientUpdate
from app.services.access import is_staff


async def list_patients(
    *,
    db: AsyncSession,
    skip: int = 0,
    limit: int = 100,
    viewer: User | None = None,
) -> list[Patient]:
    stmt = select(Patient)
    if viewer is not None and is_staff(viewer) and viewer.hospital_id is not None:
        if (viewer.role or "").lower() == "admin":
            stmt = (
                select(Patient)
                .outerjoin(Visit, Visit.patient_id == Patient.id)
                .where(
                    or_(
                        Patient.owner_user_id == viewer.id,
                        Visit.hospital_id == viewer.hospital_id,
                    )
                )
                .distinct()
            )
        elif (viewer.role or "").lower() == "doctor":
            doctor = await db.scalar(select(Doctor).where(Doctor.user_id == viewer.id))
            if doctor is None:
                return []
            stmt = (
                select(Patient)
                .join(Visit, Visit.patient_id == Patient.id)
                .where(
                    Visit.hospital_id == viewer.hospital_id,
                    Visit.doctor_id == doctor.id,
                )
                .distinct()
            )
    elif viewer is not None and not is_staff(viewer):
        stmt = stmt.where(
            or_(
                Patient.owner_user_id == viewer.id,
                Patient.linked_user_id == viewer.id,
            )
        )
    result = await db.execute(stmt.offset(skip).limit(limit))
    return list(result.scalars().all())


async def get_patient(*, db: AsyncSession, patient_id: UUID) -> Patient | None:
    return await db.get(Patient, patient_id)


async def create_patient(*, db: AsyncSession, payload: PatientCreate) -> Patient:
    patient = Patient(**payload.model_dump())
    db.add(patient)
    await db.commit()
    await db.refresh(patient)
    return patient


async def update_patient(*, db: AsyncSession, patient_id: UUID, payload: PatientUpdate) -> Patient:
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(patient, field, value)

    await db.commit()
    await db.refresh(patient)
    return patient


async def delete_patient(*, db: AsyncSession, patient_id: UUID) -> None:
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    await db.delete(patient)
    await db.commit()
