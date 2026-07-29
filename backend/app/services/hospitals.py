from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Hospital
from app.schemas import HospitalCreate, HospitalUpdate


async def list_hospitals(*, db: AsyncSession, skip: int = 0, limit: int = 100) -> list[Hospital]:
    result = await db.execute(select(Hospital).offset(skip).limit(limit))
    return list(result.scalars().all())


async def get_hospital(*, db: AsyncSession, hospital_id: UUID) -> Hospital | None:
    return await db.get(Hospital, hospital_id)


async def create_hospital(*, db: AsyncSession, payload: HospitalCreate) -> Hospital:
    hospital = Hospital(**payload.model_dump())
    db.add(hospital)
    await db.commit()
    await db.refresh(hospital)
    return hospital


async def update_hospital(*, db: AsyncSession, hospital_id: UUID, payload: HospitalUpdate) -> Hospital:
    hospital = await db.get(Hospital, hospital_id)
    if hospital is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(hospital, field, value)

    await db.commit()
    await db.refresh(hospital)
    return hospital


async def delete_hospital(*, db: AsyncSession, hospital_id: UUID) -> None:
    hospital = await db.get(Hospital, hospital_id)
    if hospital is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found")

    await db.delete(hospital)
    await db.commit()
