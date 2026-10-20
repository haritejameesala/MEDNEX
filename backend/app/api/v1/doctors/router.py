from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Doctor, Hospital, Patient, User, Visit
from app.utils.security import get_password_hash
from app.schemas import DoctorCreate, DoctorResponse, DoctorUpdate
from app.services.doctors import (
    create_doctor,
    delete_doctor,
    get_doctor,
    list_doctors,
    update_doctor,
)

class DoctorProvisionRequest(BaseModel):
    hospital_id: UUID
    name: str = Field(..., min_length=2, max_length=255)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    specialization: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)


def _role(user: User) -> str:
    return (user.role or "").lower().replace("-", "_")


def _is_super_admin(user: User) -> bool:
    return _role(user) in {"super_admin", "superadmin", "platform_admin"}


router = APIRouter(
    prefix="/doctors",
    tags=["doctors"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/provision", status_code=status.HTTP_201_CREATED)
async def provision_doctor(
    payload: DoctorProvisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a doctor login and its clinical directory record."""
    if _role(current_user) not in {"admin", "hospital_admin"} and not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital administrator access required")
    if not _is_super_admin(current_user) and current_user.hospital_id != payload.hospital_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only provision doctors for your hospital")
    hospital = await db.get(Hospital, payload.hospital_id)
    if hospital is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found")
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter a valid doctor email")
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        email=email,
        phone=payload.phone,
        password_hash=get_password_hash(payload.password),
        full_name=payload.name,
        role="doctor",
        hospital_id=hospital.id,
    )
    db.add(user)
    await db.flush()
    doctor = Doctor(
        user_id=user.id,
        hospital_id=hospital.id,
        name=payload.name,
        specialization=payload.specialization,
        phone=payload.phone,
    )
    db.add(doctor)
    await db.commit()
    await db.refresh(user)
    await db.refresh(doctor)
    return {
        "doctor": DoctorResponse.model_validate(doctor).model_dump(mode="json"),
        "account": {"id": str(user.id), "email": user.email, "role": user.role, "hospital_id": str(hospital.id)},
        "message": "Doctor account created. The password is not returned.",
    }


@router.get("/me", response_model=DoctorResponse)
async def read_my_doctor_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Doctor:
    if (current_user.role or "").lower() != "doctor":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor account required")
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == current_user.id))
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile is not linked to this account")
    return doctor


@router.get("", response_model=list[DoctorResponse])
async def read_doctors(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Doctor]:
    doctors = await list_doctors(db=db, skip=skip, limit=limit)
    if _is_super_admin(current_user):
        return doctors
    if _role(current_user) == "patient":
        stmt = (select(Doctor).join(Visit, Visit.doctor_id == Doctor.id)
                .join(Patient, Patient.id == Visit.patient_id)
                .where(or_(Patient.owner_user_id == current_user.id, Patient.linked_user_id == current_user.id))
                .distinct().order_by(Doctor.name).offset(skip).limit(limit))
        result = await db.execute(stmt)
        return list(result.scalars().all())
    if current_user.hospital_id is None:
        return []
    return [doctor for doctor in doctors if doctor.hospital_id == current_user.hospital_id]


@router.post("", response_model=DoctorResponse, status_code=status.HTTP_201_CREATED)
async def create_doctor_route(
    payload: DoctorCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Doctor:
    if _role(current_user) not in {"admin", "hospital_admin"} and not _is_super_admin(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital administrator access required")
    if not _is_super_admin(current_user) and current_user.hospital_id != payload.hospital_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only add doctors to your hospital")
    return await create_doctor(db=db, payload=payload)


@router.get("/{doctor_id}", response_model=DoctorResponse)
async def read_doctor(
    doctor_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Doctor:
    doctor = await get_doctor(db=db, doctor_id=doctor_id)
    if doctor is not None and not _is_super_admin(current_user) and doctor.hospital_id != current_user.hospital_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    return doctor


@router.put("/{doctor_id}", response_model=DoctorResponse)
async def update_doctor_route(
    doctor_id: UUID,
    payload: DoctorUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Doctor:
    doctor = await get_doctor(db=db, doctor_id=doctor_id)
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    if not _is_super_admin(current_user) and (current_user.role != "admin" or doctor.hospital_id != current_user.hospital_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
    return await update_doctor(db=db, doctor_id=doctor_id, payload=payload)


@router.delete("/{doctor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_doctor_route(
    doctor_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    doctor = await get_doctor(db=db, doctor_id=doctor_id)
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found")
    if not _is_super_admin(current_user) and (current_user.role != "admin" or doctor.hospital_id != current_user.hospital_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
    await delete_doctor(db=db, doctor_id=doctor_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
