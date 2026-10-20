"""Prescription endpoints backed by the existing medication records."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import Doctor, Medication, Notification, Patient, User, Visit
from app.schemas import MedicationCreate, MedicationResponse
from app.services.access import require_patient_scope
from app.services.audit import record_audit

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])


@router.get("/me", response_model=list[MedicationResponse])
async def list_my_unified_prescriptions(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[Medication]:
    if (current_user.role or "").lower() != "patient":
        raise HTTPException(status_code=403, detail="Patient account required")
    from app.models import Patient
    patient_ids_result = await db.execute(select(Patient.id).where((Patient.owner_user_id == current_user.id) | (Patient.linked_user_id == current_user.id)))
    patient_ids = list(patient_ids_result.scalars().all())
    if not patient_ids:
        return []
    result = await db.execute(select(Medication).where(Medication.patient_id.in_(patient_ids)).order_by(Medication.created_at.desc()).limit(500))
    items = list(result.scalars().all())
    for item in items:
        await record_audit(db, user=current_user, patient_id=item.patient_id, action="read", resource_type="prescription", resource_id=item.id)
    return items


@router.get("/patients/{patient_id}", response_model=list[MedicationResponse])
async def list_prescriptions(
    patient_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Medication]:
    await require_patient_scope(db, current_user, patient_id)
    stmt = select(Medication).where(Medication.patient_id == patient_id)
    role = (current_user.role or "").strip().lower().replace("-", "_")
    if role in {"admin", "hospital_admin", "doctor"} and current_user.hospital_id is not None:
        local_visit_ids = select(Visit.id).where(Visit.hospital_id == current_user.hospital_id)
        local_doctor_ids = select(Doctor.id).where(Doctor.hospital_id == current_user.hospital_id)
        from sqlalchemy import or_
        stmt = stmt.where(or_(Medication.visit_id.in_(local_visit_ids), Medication.doctor_id.in_(local_doctor_ids)))
    result = await db.execute(stmt.order_by(Medication.created_at.desc()))
    return list(result.scalars().all())


@router.post("/patients/{patient_id}", response_model=MedicationResponse, status_code=status.HTTP_201_CREATED)
async def create_prescription(
    patient_id: UUID,
    payload: MedicationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    if (current_user.role or "").lower() != "doctor":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a doctor can issue a prescription")
    if payload.patient_id != patient_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Patient ID mismatch")
    await require_patient_scope(db, current_user, patient_id)
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == current_user.id))
    if doctor is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor account is not linked to a clinical profile")
    if payload.visit_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A visit is required for a prescription")
    visit = await db.get(Visit, payload.visit_id)
    if visit is None or visit.patient_id != patient_id or visit.doctor_id != doctor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Prescription must be linked to a visit assigned to this doctor")
    if current_user.hospital_id is not None and visit.hospital_id != current_user.hospital_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Visit is outside your hospital")
    medication = Medication(
        document_id=payload.document_id,
        patient_id=patient_id,
        visit_id=payload.visit_id,
        doctor_id=doctor.id,
        medicine_name=payload.medicine_name,
        dosage=payload.dosage,
        frequency=payload.frequency,
        timing=payload.timing,
        route=payload.route,
        instructions=payload.instructions,
        quantity=payload.quantity,
        refills=payload.refills or 0,
        duration=payload.duration,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status=payload.status,
    )
    db.add(medication)
    await db.commit()
    await db.refresh(medication)
    patient = await db.get(Patient, patient_id)
    if patient is not None and patient.linked_user_id is not None:
        db.add(Notification(user_id=patient.linked_user_id, title="New prescription", message="A prescription was added to your health record.", event_type="prescription_created", resource_type="prescription", resource_id=medication.id))
        await db.commit()
    await record_audit(
        db, user=current_user, patient_id=patient_id,
        action="create", resource_type="prescription", resource_id=medication.id,
    )
    return medication
