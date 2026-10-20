from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Allergy, Doctor, Document, LabResult, MedicalCondition, Medication, Notification, Patient, User, Visit
from app.schemas import (
    VisitCreate,
    VisitIntakeResponse,
    VisitIntakeTextRequest,
    VisitResponse,
    VisitUpdate,
)
from app.services.access import require_ai_processing_consent, require_patient_scope, require_visit_scope
from app.services.audit import record_audit
from app.services.visit_intake import VisitIntakeService
from app.services.visits import (
    create_visit,
    delete_visit,
    list_visits,
    update_visit,
)

router = APIRouter(prefix="/visits", tags=["visits"])

VISIT_STATUSES = {"scheduled", "checked_in", "assigned", "in_consultation", "completed", "cancelled"}
ALLOWED_TRANSITIONS = {
    "scheduled": {"checked_in", "assigned", "cancelled"},
    "checked_in": {"assigned", "in_consultation", "cancelled"},
    "assigned": {"checked_in", "in_consultation", "cancelled"},
    "in_consultation": {"completed"},
    "completed": set(),
    "cancelled": set(),
}

class VisitStatusUpdate(BaseModel):
    status: str = Field(..., min_length=3, max_length=30)

async def _notify(db: AsyncSession, user_id, title: str, message: str, event_type: str, resource_type: str, resource_id) -> None:
    db.add(Notification(user_id=user_id, title=title, message=message, event_type=event_type, resource_type=resource_type, resource_id=resource_id))


@router.get("", response_model=list[VisitResponse])
async def read_visits(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Visit]:
    return await list_visits(db=db, skip=skip, limit=limit, viewer=current_user)


@router.post("", response_model=VisitResponse, status_code=status.HTTP_201_CREATED)
async def create_visit_route(
    payload: VisitCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Visit:
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role not in {"admin", "hospital_admin", "super_admin", "superadmin", "platform_admin"}:
        raise HTTPException(status_code=403, detail="Hospital staff must create official visits.")
    if current_user.hospital_id is not None:
        if role == "doctor":
            raise HTTPException(status_code=403, detail="Visits must be created by hospital staff.")
        if role == "admin":
            if payload.hospital_id not in (None, current_user.hospital_id):
                raise HTTPException(status_code=403, detail="You can only create visits for your hospital.")
            payload = payload.model_copy(update={"hospital_id": current_user.hospital_id})
            if payload.doctor_id is not None:
                doctor = await db.get(Doctor, payload.doctor_id)
                if doctor is None or doctor.hospital_id != current_user.hospital_id:
                    raise HTTPException(status_code=403, detail="Assigned doctor must belong to your hospital.")
    # A hospital must be able to create the first visit for an existing patient
    # who has arrived with their Patient ID. Requiring an earlier visit at this
    # same hospital here creates a circular dependency and rejects valid IDs.
    # Validate existence here; subsequent patient/document access remains scoped
    # by require_patient_scope / require_document_scope after the visit is created.
    if role == "admin":
        patient = await db.get(Patient, payload.patient_id)
        if patient is None:
            raise HTTPException(status_code=404, detail="No patient record matches that Patient ID. Check the ID and try again.")
    else:
        await require_patient_scope(db, current_user, payload.patient_id)
    visit = await create_visit(db=db, payload=payload)
    if visit.doctor_id is not None:
        doctor = await db.get(Doctor, visit.doctor_id)
        if doctor is not None and doctor.user_id is not None:
            await _notify(db, doctor.user_id, "New visit assigned", "A visit has been assigned to your queue.", "visit_assigned", "visit", visit.id)
    patient = await db.get(Patient, visit.patient_id)
    if patient is not None and patient.linked_user_id is not None:
        await _notify(db, patient.linked_user_id, "Visit created", "A visit has been added to your health timeline.", "visit_created", "visit", visit.id)
    await db.commit()
    await record_audit(
        db,
        user=current_user,
        patient_id=visit.patient_id,
        action="create",
        resource_type="visit",
        resource_id=visit.id,
        intake_modality=visit.intake_modality,
    )
    return visit


@router.post("/intake", response_model=VisitIntakeResponse, status_code=status.HTTP_201_CREATED)
async def intake_visit_from_text(
    payload: VisitIntakeTextRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VisitIntakeResponse:
    """Record a structured visit from OCR text or a voice transcript (no audio)."""
    if (current_user.role or "").strip().lower() not in {"admin", "hospital_admin", "doctor"}:
        raise HTTPException(status_code=403, detail="Hospital staff or a doctor must create clinical intake visits")
    await require_patient_scope(db, current_user, payload.patient_id)
    await require_ai_processing_consent(db, payload.patient_id, current_user)
    service = VisitIntakeService()
    result = await service.ingest(
        db=db,
        patient_id=payload.patient_id,
        raw_text=payload.text,
        modality=payload.modality,
        document_id=payload.document_id,
        existing_visit_id=payload.visit_id,
        visit_type=payload.visit_type,
        visit_date=payload.visit_date,
    )
    await record_audit(
        db,
        user=current_user,
        patient_id=result.patient_id,
        action="create",
        resource_type="visit",
        resource_id=result.visit_id,
        intake_modality=result.intake_modality,
    )
    return VisitIntakeResponse.model_validate(result.as_response())


@router.get("/{visit_id}", response_model=VisitResponse)
async def read_visit(
    visit_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Visit:
    visit = await require_visit_scope(db, current_user, visit_id)
    await record_audit(
        db,
        user=current_user,
        patient_id=visit.patient_id,
        action="read",
        resource_type="visit",
        resource_id=visit.id,
    )
    return visit


@router.get("/{visit_id}/clinical-record")
async def read_visit_clinical_record(
    visit_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return a visit and its linked clinical artifacts after one access check."""
    visit = await require_visit_scope(db, current_user, visit_id)
    await record_audit(
        db, user=current_user, patient_id=visit.patient_id,
        action="read", resource_type="visit_clinical_record", resource_id=visit.id,
    )
    documents_result = await db.execute(select(Document).where(
        Document.patient_id == visit.patient_id, Document.visit_id == visit.id
    ).order_by(Document.created_at.desc()))
    medications_result = await db.execute(select(Medication).where(
        Medication.patient_id == visit.patient_id, Medication.visit_id == visit.id
    ).order_by(Medication.created_at.desc()))
    labs_result = await db.execute(select(LabResult).where(
        LabResult.patient_id == visit.patient_id, LabResult.visit_id == visit.id
    ).order_by(LabResult.test_date.desc()))
    conditions_result = await db.execute(select(MedicalCondition).where(
        MedicalCondition.patient_id == visit.patient_id, MedicalCondition.visit_id == visit.id
    ).order_by(MedicalCondition.created_at.desc()))
    allergies_result = await db.execute(select(Allergy).where(
        Allergy.patient_id == visit.patient_id, Allergy.visit_id == visit.id
    ).order_by(Allergy.created_at.desc()))

    def serialize(row, fields):
        result = {}
        for field in fields:
            value = getattr(row, field, None)
            if value is not None and hasattr(value, "isoformat"):
                value = value.isoformat()
            elif value is not None and not isinstance(value, (str, int, float, bool, dict, list)):
                value = str(value)
            result[field] = value
        return result

    return {
        "visit": VisitResponse.model_validate(visit).model_dump(mode="json"),
        "documents": [serialize(row, ("id", "patient_id", "hospital_id", "visit_id", "document_type", "original_filename", "mime_type", "processing_status", "created_at", "ai_summary")) for row in documents_result.scalars().all()],
        "medications": [serialize(row, ("id", "document_id", "patient_id", "visit_id", "doctor_id", "medicine_name", "dosage", "route", "timing", "frequency", "duration", "quantity", "refills", "instructions", "start_date", "end_date", "status", "created_at")) for row in medications_result.scalars().all()],
        "lab_results": [serialize(row, ("id", "document_id", "patient_id", "visit_id", "test_name", "test_value", "unit", "reference_low", "reference_high", "status", "test_date", "created_at")) for row in labs_result.scalars().all()],
        "diagnoses": [serialize(row, ("id", "patient_id", "visit_id", "condition_name", "icd10_code", "severity", "confidence", "diagnosed_by", "diagnosis_date", "status", "notes", "created_at")) for row in conditions_result.scalars().all()],
        "allergies": [serialize(row, ("id", "patient_id", "visit_id", "allergen", "reaction", "severity", "created_at")) for row in allergies_result.scalars().all()],
    }


@router.put("/{visit_id}", response_model=VisitResponse)
async def update_visit_route(
    visit_id: UUID,
    payload: VisitUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Visit:
    visit = await require_visit_scope(db, current_user, visit_id)
    if payload.patient_id is not None:
        await require_patient_scope(db, current_user, payload.patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin"} and current_user.hospital_id is not None:
        if visit.hospital_id != current_user.hospital_id:
            raise HTTPException(status_code=403, detail="Visit belongs to another hospital")
        if payload.hospital_id not in (None, current_user.hospital_id):
            raise HTTPException(status_code=403, detail="You can only move visits within your hospital")
        if payload.doctor_id is not None:
            assigned = await db.get(Doctor, payload.doctor_id)
            if assigned is None or assigned.hospital_id != current_user.hospital_id:
                raise HTTPException(status_code=403, detail="Assigned doctor must belong to your hospital")
    elif role == "doctor":
        doctor_profile = await db.scalar(select(Doctor).where(Doctor.user_id == current_user.id))
        if doctor_profile is None or visit.doctor_id != doctor_profile.id:
            raise HTTPException(status_code=403, detail="Only the assigned doctor can update this visit")
        if payload.doctor_id is not None or payload.hospital_id is not None or payload.patient_id is not None:
            raise HTTPException(status_code=403, detail="Doctors cannot reassign visits or change their patient/hospital")
    elif role not in {"admin", "hospital_admin", "super_admin", "superadmin", "platform_admin"}:
        raise HTTPException(status_code=403, detail="Not authorized")
    old_doctor_id = visit.doctor_id
    old_status = visit.status or "scheduled"
    visit = await update_visit(db=db, visit_id=visit_id, payload=payload)
    if payload.doctor_id is not None and payload.doctor_id != old_doctor_id:
        if old_status == "scheduled":
            visit.status = "assigned"
            await db.commit()
            await db.refresh(visit)
        assigned = await db.get(Doctor, payload.doctor_id)
        if assigned is not None and assigned.user_id is not None:
            await _notify(db, assigned.user_id, "Visit assigned", "A visit has been assigned to your queue.", "visit_assigned", "visit", visit.id)
            await db.commit()
    await record_audit(
        db,
        user=current_user,
        patient_id=visit.patient_id,
        action="update",
        resource_type="visit",
        resource_id=visit.id,
    )
    return visit


@router.post("/{visit_id}/status", response_model=VisitResponse)
async def update_visit_status(
    visit_id: UUID, payload: VisitStatusUpdate,
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> Visit:
    visit = await require_visit_scope(db, current_user, visit_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if payload.status not in VISIT_STATUSES:
        raise HTTPException(status_code=422, detail=f"Status must be one of: {', '.join(sorted(VISIT_STATUSES))}")
    if role in {"doctor"}:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == current_user.id))
        if doctor is None or visit.doctor_id != doctor.id:
            raise HTTPException(status_code=403, detail="Only the assigned doctor can update this visit")
        if payload.status not in {"in_consultation", "completed"}:
            raise HTTPException(status_code=403, detail="Doctors can start or complete their assigned consultations")
    elif role in {"admin", "hospital_admin"} and current_user.hospital_id is not None:
        if visit.hospital_id != current_user.hospital_id:
            raise HTTPException(status_code=403, detail="Visit belongs to another hospital")
    elif role not in {"admin", "hospital_admin", "super_admin", "superadmin", "platform_admin"}:
        raise HTTPException(status_code=403, detail="Not authorized to update visit status")
    old_status = visit.status or "scheduled"
    if payload.status != old_status and payload.status not in ALLOWED_TRANSITIONS.get(old_status, set()):
        raise HTTPException(status_code=409, detail=f"Invalid visit transition: {old_status} → {payload.status}")
    visit.status = payload.status
    await db.commit(); await db.refresh(visit)
    patient = await db.get(Patient, visit.patient_id)
    if patient is not None and patient.linked_user_id is not None:
        await _notify(db, patient.linked_user_id, "Visit status updated", f"Your visit status is now {payload.status.replace('_', ' ')}.", "visit_status", "visit", visit.id)
    if payload.status == "completed" and visit.hospital_id is not None:
        hospital_admins = await db.execute(select(User.id).where(User.hospital_id == visit.hospital_id, User.role == "admin"))
        for admin_id in hospital_admins.scalars().all():
            await _notify(db, admin_id, "Visit completed", "A doctor completed a visit at your hospital.", "visit_completed", "visit", visit.id)
    await db.commit()
    await record_audit(db, user=current_user, patient_id=visit.patient_id, action="status_change", resource_type="visit", resource_id=visit.id)
    return visit


@router.delete("/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_visit_route(
    visit_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    visit = await require_visit_scope(db, current_user, visit_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin"}:
        if current_user.hospital_id is not None and visit.hospital_id != current_user.hospital_id:
            raise HTTPException(status_code=403, detail="Visit belongs to another hospital")
    else:
        raise HTTPException(status_code=403, detail="Only the hospital administrator can delete visits")
    patient_id = visit.patient_id
    await record_audit(
        db,
        user=current_user,
        patient_id=patient_id,
        action="delete",
        resource_type="visit",
        resource_id=visit.id,
    )
    await delete_visit(db=db, visit_id=visit_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
