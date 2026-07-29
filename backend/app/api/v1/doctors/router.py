from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Doctor
from app.schemas import DoctorCreate, DoctorResponse, DoctorUpdate
from app.services.doctors import (
    create_doctor,
    delete_doctor,
    get_doctor,
    list_doctors,
    update_doctor,
)

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.get("", response_model=list[DoctorResponse])
async def read_doctors(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Doctor]:
    return await list_doctors(db=db, skip=skip, limit=limit)


@router.post("", response_model=DoctorResponse, status_code=status.HTTP_201_CREATED)
async def create_doctor_route(payload: DoctorCreate, db: AsyncSession = Depends(get_db)) -> Doctor:
    return await create_doctor(db=db, payload=payload)


@router.get("/{doctor_id}", response_model=DoctorResponse)
async def read_doctor(doctor_id: UUID, db: AsyncSession = Depends(get_db)) -> Doctor:
    doctor = await get_doctor(db=db, doctor_id=doctor_id)
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    return doctor


@router.put("/{doctor_id}", response_model=DoctorResponse)
async def update_doctor_route(doctor_id: UUID, payload: DoctorUpdate, db: AsyncSession = Depends(get_db)) -> Doctor:
    return await update_doctor(db=db, doctor_id=doctor_id, payload=payload)


@router.delete("/{doctor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_doctor_route(doctor_id: UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await delete_doctor(db=db, doctor_id=doctor_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
