from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Notification, Patient, PatientLinkRequest, User, Visit
from app.utils.security import get_password_hash
from app.schemas import PatientCreate, PatientResponse, PatientUpdate
from app.services.access import is_staff, require_patient_scope
from app.services.audit import record_audit
from app.services.patients import (
    create_patient,
    delete_patient,
    list_patients,
    update_patient,
)

class PatientLinkCreate(BaseModel):
    patient_id: UUID
    note: str | None = Field(default=None, max_length=500)

class PatientLinkReview(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=500)

class PatientLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    patient_id: UUID
    requested_by_user_id: UUID
    status: str
    review_note: str | None
    reviewed_by_user_id: UUID | None
    created_at: datetime
    reviewed_at: datetime | None

class PatientProvisionRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=20)
    date_of_birth: date
    gender: str = Field(..., max_length=20)
    blood_group: str | None = Field(default=None, max_length=5)
    height_cm: float | None = None
    weight_kg: float | None = None


router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("/provision", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def provision_patient_portal_account(
    payload: PatientProvisionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    """Create a patient portal login and link it to the hospital's patient record."""
    if (current_user.role or "").lower() != "admin" or current_user.hospital_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hospital administrator access required")
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter a valid patient email")
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered. Patient identity linking must be completed by an authorized workflow.")
    user = User(
        email=email,
        phone=payload.phone,
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name,
        role="patient",
    )
    db.add(user)
    await db.flush()
    patient = Patient(
        owner_user_id=current_user.id,
        linked_user_id=user.id,
        full_name=payload.full_name,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        blood_group=payload.blood_group,
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
    )
    db.add(patient)
    await db.commit()
    await db.refresh(patient)
    await record_audit(
        db, user=current_user, patient_id=patient.id,
        action="create", resource_type="patient", resource_id=patient.id,
    )
    return patient


@router.post("/link-requests", response_model=PatientLinkResponse, status_code=status.HTTP_201_CREATED)
async def create_patient_link_request(
    payload: PatientLinkCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> PatientLinkRequest:
    if (current_user.role or "").lower() != "patient":
        raise HTTPException(status_code=403, detail="Only a patient account can request a record link")
    target = await db.get(Patient, payload.patient_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Patient record not found")
    if target.linked_user_id == current_user.id or target.owner_user_id == current_user.id:
        raise HTTPException(status_code=409, detail="This record is already linked to your account")
    pending = await db.scalar(select(PatientLinkRequest).where(PatientLinkRequest.patient_id == target.id, PatientLinkRequest.requested_by_user_id == current_user.id, PatientLinkRequest.status == "pending"))
    if pending is not None:
        return pending
    request = PatientLinkRequest(patient_id=target.id, requested_by_user_id=current_user.id, status="pending", review_note=payload.note)
    db.add(request); await db.commit(); await db.refresh(request)
    return request

@router.get("/link-requests", response_model=list[PatientLinkResponse])
async def list_patient_link_requests(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[PatientLinkRequest]:
    role = (current_user.role or "").lower().replace("-", "_")
    if role in {"super_admin", "superadmin", "platform_admin"}:
        stmt = select(PatientLinkRequest).where(PatientLinkRequest.status == "pending")
    elif role in {"admin", "hospital_admin"} and current_user.hospital_id is not None:
        local_patient_ids = select(Visit.patient_id).where(Visit.hospital_id == current_user.hospital_id).distinct()
        stmt = select(PatientLinkRequest).where(PatientLinkRequest.status == "pending", PatientLinkRequest.patient_id.in_(local_patient_ids))
    else:
        raise HTTPException(status_code=403, detail="Hospital or Super Admin access required")
    rows = await db.execute(stmt.order_by(PatientLinkRequest.created_at.asc()).limit(100))
    return list(rows.scalars().all())

@router.post("/link-requests/{request_id}/review", response_model=PatientLinkResponse)
async def review_patient_link_request(
    request_id: UUID, payload: PatientLinkReview, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> PatientLinkRequest:
    role = (current_user.role or "").lower().replace("-", "_")
    request = await db.get(PatientLinkRequest, request_id)
    if request is None or request.status != "pending":
        raise HTTPException(status_code=404, detail="Pending link request not found")
    if role not in {"super_admin", "superadmin", "platform_admin"}:
        if role not in {"admin", "hospital_admin"} or current_user.hospital_id is None:
            raise HTTPException(status_code=403, detail="Hospital or Super Admin access required")
        local_visit = await db.scalar(select(Visit.id).where(Visit.patient_id == request.patient_id, Visit.hospital_id == current_user.hospital_id).limit(1))
        if local_visit is None:
            raise HTTPException(status_code=403, detail="This record is outside your hospital")
    target = await db.get(Patient, request.patient_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Patient record not found")
    if payload.approved:
        if target.linked_user_id not in (None, request.requested_by_user_id):
            raise HTTPException(status_code=409, detail="Record is already linked to another portal account")
        target.linked_user_id = request.requested_by_user_id
        request.status = "approved"
    else:
        request.status = "rejected"
    request.review_note = payload.note or ("Identity verified by authorized staff" if payload.approved else "Request rejected by authorized staff")
    request.reviewed_by_user_id = current_user.id
    request.reviewed_at = datetime.now(timezone.utc)
    db.add(Notification(user_id=request.requested_by_user_id, title="Patient record link reviewed", message="Your request to link a hospital record was " + request.status + ". Sign in again or refresh your records to see any approved link.", event_type="patient_link_review", resource_type="patient", resource_id=request.patient_id))
    await db.commit(); await db.refresh(request)
    await record_audit(db, user=current_user, patient_id=request.patient_id, action="link_" + request.status, resource_type="patient_link_request", resource_id=request.id)
    return request

@router.get("", response_model=list[PatientResponse])
async def read_patients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Patient]:
    return await list_patients(db=db, skip=skip, limit=limit, viewer=current_user)


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient_route(
    payload: PatientCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin"}:
        payload = payload.model_copy(update={"owner_user_id": current_user.id, "linked_user_id": None})
    elif role == "patient":
        existing_profile = await db.scalar(select(Patient.id).where(Patient.linked_user_id == current_user.id).limit(1))
        if existing_profile is not None:
            raise HTTPException(status_code=409, detail="A patient profile is already linked to this account. Use record linking to add another hospital record.")
        payload = payload.model_copy(update={"owner_user_id": current_user.id, "linked_user_id": current_user.id})
    else:
        raise HTTPException(status_code=403, detail="Only a hospital administrator or a patient creating their first profile can create patient records")
    patient = await create_patient(db=db, payload=payload)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient.id,
        action="create",
        resource_type="patient",
        resource_id=patient.id,
    )
    return patient


@router.get("/{patient_id}", response_model=PatientResponse)
async def read_patient(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    patient = await require_patient_scope(db, current_user, patient_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient.id,
        action="read",
        resource_type="patient",
        resource_id=patient.id,
    )
    return patient


@router.put("/{patient_id}", response_model=PatientResponse)
async def update_patient_route(
    patient_id: UUID,
    payload: PatientUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    await require_patient_scope(db, current_user, patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role == "doctor":
        raise HTTPException(status_code=403, detail="Doctors cannot edit patient demographics")
    if role == "patient":
        patient_record = await db.get(Patient, patient_id)
        if patient_record is None or patient_record.owner_user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Patients can edit only their own primary profile")
    if role not in {"admin", "hospital_admin", "patient"}:
        raise HTTPException(status_code=403, detail="Not authorized to update this patient profile")
    if not is_staff(current_user):
        data = payload.model_dump(exclude_unset=True)
        data.pop("owner_user_id", None)
        data.pop("linked_user_id", None)
        payload = PatientUpdate(**data)
    else:
        data = payload.model_dump(exclude_unset=True)
        data.pop("owner_user_id", None)
        data.pop("linked_user_id", None)
        payload = PatientUpdate(**data)
    patient = await update_patient(db=db, patient_id=patient_id, payload=payload)
    await record_audit(
        db,
        user=current_user,
        patient_id=patient.id,
        action="update",
        resource_type="patient",
        resource_id=patient.id,
    )
    return patient


@router.delete("/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient_route(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    patient = await require_patient_scope(db, current_user, patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin"}:
        if current_user.hospital_id is not None:
            local_visit = await db.scalar(select(Visit.id).where(Visit.patient_id == patient.id, Visit.hospital_id == current_user.hospital_id).limit(1))
            if patient.owner_user_id != current_user.id and local_visit is None:
                raise HTTPException(status_code=403, detail="Patient is outside your hospital")
    else:
        raise HTTPException(status_code=403, detail="Only the hospital administrator can delete patient records")
    await record_audit(
        db,
        user=current_user,
        patient_id=patient.id,
        action="delete",
        resource_type="patient",
        resource_id=patient.id,
    )
    await delete_patient(db=db, patient_id=patient.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
