from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Patient
from app.schemas import PatientCreate, PatientUpdate


async def list_patients(*, db: AsyncSession, skip: int = 0, limit: int = 100) -> list[Patient]:
    result = await db.execute(select(Patient).offset(skip).limit(limit))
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
