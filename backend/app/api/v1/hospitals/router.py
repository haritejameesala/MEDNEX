from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Hospital, Patient, User, Visit
from app.utils.security import get_password_hash
from app.schemas import HospitalCreate, HospitalResponse, HospitalUpdate
from app.services.hospitals import (
    create_hospital,
    delete_hospital,
    get_hospital,
    list_hospitals,
    update_hospital,
)

class HospitalProvisionRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    city: str = Field(..., min_length=1, max_length=100)
    address: str | None = None
    phone: str | None = Field(default=None, max_length=20)
    admin_full_name: str = Field(..., min_length=2, max_length=255)
    admin_email: str = Field(..., min_length=5, max_length=255)
    admin_password: str = Field(..., min_length=8, max_length=128)
    admin_phone: str | None = Field(default=None, max_length=20)


def _is_super_admin(user: User) -> bool:
    return (user.role or "").lower().replace("-", "_") in {"super_admin", "superadmin", "platform_admin"}


router = APIRouter(
    prefix="/hospitals",
    tags=["hospitals"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/provision", status_code=status.HTTP_201_CREATED)
async def provision_hospital(
    payload: HospitalProvisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a hospital and its first hospital-admin account atomically."""
    if not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin access required")
    if "@" not in payload.admin_email or "." not in payload.admin_email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter a valid administrator email")
    existing = await db.scalar(select(User).where(User.email == payload.admin_email.strip().lower()))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator email already exists")
    hospital = Hospital(
        name=payload.name, city=payload.city, address=payload.address, phone=payload.phone
    )
    db.add(hospital)
    await db.flush()
    admin = User(
        email=payload.admin_email.strip().lower(),
        phone=payload.admin_phone,
        password_hash=get_password_hash(payload.admin_password),
        full_name=payload.admin_full_name,
        role="admin",
        hospital_id=hospital.id,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(hospital)
    await db.refresh(admin)
    return {
        "hospital": HospitalResponse.model_validate(hospital).model_dump(mode="json"),
        "administrator": {
            "id": str(admin.id),
            "full_name": admin.full_name,
            "email": admin.email,
            "role": admin.role,
            "hospital_id": str(hospital.id),
        },
        "message": "Hospital and administrator account created. The password is not returned.",
    }


@router.get("", response_model=list[HospitalResponse])
async def read_hospitals(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Hospital]:
    if _is_super_admin(current_user):
        return await list_hospitals(db=db, skip=skip, limit=limit)
    if (current_user.role or "").strip().lower() == "patient":
        stmt = (select(Hospital).join(Visit, Visit.hospital_id == Hospital.id)
                .join(Patient, Patient.id == Visit.patient_id)
                .where(or_(Patient.owner_user_id == current_user.id, Patient.linked_user_id == current_user.id))
                .distinct().order_by(Hospital.name).offset(skip).limit(limit))
        result = await db.execute(stmt)
        return list(result.scalars().all())
    if current_user.hospital_id is None:
        return []
    hospital = await get_hospital(db=db, hospital_id=current_user.hospital_id)
    return [hospital] if hospital is not None else []


@router.post("", response_model=HospitalResponse, status_code=status.HTTP_201_CREATED)
async def create_hospital_route(
    payload: HospitalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Hospital:
    if not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin access required")
    return await create_hospital(db=db, payload=payload)


@router.get("/{hospital_id}", response_model=HospitalResponse)
async def read_hospital(
    hospital_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Hospital:
    if not _is_super_admin(current_user) and current_user.hospital_id != hospital_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
    hospital = await get_hospital(db=db, hospital_id=hospital_id)
    if hospital is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found")
    return hospital


@router.put("/{hospital_id}", response_model=HospitalResponse)
async def update_hospital_route(
    hospital_id: UUID,
    payload: HospitalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Hospital:
    if not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin access required")
    return await update_hospital(db=db, hospital_id=hospital_id, payload=payload)


@router.delete("/{hospital_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hospital_route(
    hospital_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin access required")
    await delete_hospital(db=db, hospital_id=hospital_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
