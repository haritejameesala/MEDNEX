from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Hospital
from app.schemas import HospitalCreate, HospitalResponse, HospitalUpdate
from app.services.hospitals import (
    create_hospital,
    delete_hospital,
    get_hospital,
    list_hospitals,
    update_hospital,
)

router = APIRouter(prefix="/hospitals", tags=["hospitals"])


@router.get("", response_model=list[HospitalResponse])
async def read_hospitals(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[Hospital]:
    return await list_hospitals(db=db, skip=skip, limit=limit)


@router.post("", response_model=HospitalResponse, status_code=status.HTTP_201_CREATED)
async def create_hospital_route(payload: HospitalCreate, db: AsyncSession = Depends(get_db)) -> Hospital:
    return await create_hospital(db=db, payload=payload)


@router.get("/{hospital_id}", response_model=HospitalResponse)
async def read_hospital(hospital_id: UUID, db: AsyncSession = Depends(get_db)) -> Hospital:
    hospital = await get_hospital(db=db, hospital_id=hospital_id)
    if hospital is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found")
    return hospital


@router.put("/{hospital_id}", response_model=HospitalResponse)
async def update_hospital_route(hospital_id: UUID, payload: HospitalUpdate, db: AsyncSession = Depends(get_db)) -> Hospital:
    return await update_hospital(db=db, hospital_id=hospital_id, payload=payload)


@router.delete("/{hospital_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hospital_route(hospital_id: UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await delete_hospital(db=db, hospital_id=hospital_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
