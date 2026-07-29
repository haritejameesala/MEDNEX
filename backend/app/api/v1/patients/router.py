from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Patient
from app.schemas import PatientCreate, PatientResponse, PatientUpdate
from app.services.patients import (
    create_patient,
    delete_patient,
    get_patient,
    list_patients,
    update_patient,
)

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("", response_model=list[PatientResponse])
async def read_patients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Patient]:
    return await list_patients(db=db, skip=skip, limit=limit)


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient_route(payload: PatientCreate, db: AsyncSession = Depends(get_db)) -> Patient:
    return await create_patient(db=db, payload=payload)


@router.get("/{patient_id}", response_model=PatientResponse)
async def read_patient(patient_id: UUID, db: AsyncSession = Depends(get_db)) -> Patient:
    patient = await get_patient(db=db, patient_id=patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    return patient


@router.put("/{patient_id}", response_model=PatientResponse)
async def update_patient_route(patient_id: UUID, payload: PatientUpdate, db: AsyncSession = Depends(get_db)) -> Patient:
    return await update_patient(db=db, patient_id=patient_id, payload=payload)


@router.delete("/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient_route(patient_id: UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await delete_patient(db=db, patient_id=patient_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
