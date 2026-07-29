from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Doctor
from app.schemas import DoctorCreate, DoctorUpdate


async def list_doctors(*, db: AsyncSession, skip: int = 0, limit: int = 100) -> list[Doctor]:
    result = await db.execute(select(Doctor).offset(skip).limit(limit))
    return list(result.scalars().all())


async def get_doctor(*, db: AsyncSession, doctor_id: UUID) -> Doctor | None:
    return await db.get(Doctor, doctor_id)


async def create_doctor(*, db: AsyncSession, payload: DoctorCreate) -> Doctor:
    doctor = Doctor(**payload.model_dump())
    db.add(doctor)
    await db.commit()
    await db.refresh(doctor)
    return doctor


async def update_doctor(*, db: AsyncSession, doctor_id: UUID, payload: DoctorUpdate) -> Doctor:
    doctor = await db.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(doctor, field, value)

    await db.commit()
    await db.refresh(doctor)
    return doctor


async def delete_doctor(*, db: AsyncSession, doctor_id: UUID) -> None:
    doctor = await db.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")

    await db.delete(doctor)
    await db.commit()
