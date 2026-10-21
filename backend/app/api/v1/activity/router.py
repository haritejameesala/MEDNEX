"""In-app notifications and read-only operational audit views."""
from __future__ import annotations
from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.v1.auth.router import get_current_user
from app.core.database import get_db
from app.models import AuditLog, Notification, User

router = APIRouter(prefix="/activity", tags=["activity"])

class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    message: str
    event_type: str
    resource_type: str
    resource_id: UUID
    read_at: datetime | None
    created_at: datetime

def _role(user: User) -> str:
    return (user.role or "").strip().lower().replace("-", "_")

@router.get("/notifications", response_model=list[NotificationResponse])
async def notifications(limit: int = Query(default=50, ge=1, le=100), current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = await db.execute(select(Notification).where(Notification.user_id == current_user.id).order_by(Notification.created_at.desc()).limit(limit))
    return list(rows.scalars().all())

@router.post("/notifications/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(notification_id: UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    item = await db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == current_user.id))
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    item.read_at = datetime.now(timezone.utc)
    await db.commit(); await db.refresh(item)
    return item

@router.post("/notifications/read-all")
async def mark_all_notifications_read(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(update(Notification).where(Notification.user_id == current_user.id, Notification.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))
    await db.commit()
    return {"updated": True}

@router.get("/audit")
async def audit_events(limit: int = Query(default=100, ge=1, le=500), current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    role = _role(current_user)
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    # Each role sees only the audit scope it is entitled to. Doctors see audit
    # events for patients assigned to them at their hospital; patients see only
    # events concerning their own linked patient records.
    if role in {"patient"}:
        from app.models import Patient
        own_patient_ids = select(Patient.id).where((Patient.owner_user_id == current_user.id) | (Patient.linked_user_id == current_user.id))
        stmt = stmt.where(AuditLog.patient_id.in_(own_patient_ids))
    elif role == "doctor":
        from app.models import Doctor, Visit
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == current_user.id))
        if doctor is None or current_user.hospital_id is None:
            stmt = stmt.where(AuditLog.user_id == current_user.id)
        else:
            assigned_patient_ids = select(Visit.patient_id).where(Visit.doctor_id == doctor.id, Visit.hospital_id == current_user.hospital_id).distinct()
            stmt = stmt.where(AuditLog.patient_id.in_(assigned_patient_ids))
    elif role not in {"super_admin", "superadmin", "platform_admin", "admin", "hospital_admin"}:
        stmt = stmt.where(AuditLog.user_id == current_user.id)
    # Hospital admins only see their hospital's audit records where the audited
    # patient has a visit at that hospital. Platform admins can see platform-wide metadata.
    if role in {"admin", "hospital_admin"} and current_user.hospital_id is not None:
        from app.models import Visit
        allowed_patient_ids = select(Visit.patient_id).where(Visit.hospital_id == current_user.hospital_id).distinct()
        hospital_actor_ids = select(User.id).where(User.hospital_id == current_user.hospital_id)
        stmt = stmt.where(AuditLog.patient_id.in_(allowed_patient_ids), AuditLog.user_id.in_(hospital_actor_ids))
    rows = await db.execute(stmt)
    return [{"id": str(r.id), "user_id": str(r.user_id), "patient_id": str(r.patient_id), "action": r.action, "resource_type": r.resource_type, "resource_id": str(r.resource_id), "intake_modality": r.intake_modality, "created_at": r.created_at.isoformat()} for r in rows.scalars().all()]
