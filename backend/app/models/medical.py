from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    event,
    func,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.database import Base, GUID, PortableJSON


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="patient")
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("hospitals.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    patients: Mapped[list["Patient"]] = relationship(
        back_populates="owner_user",
        foreign_keys="[Patient.owner_user_id]",
        cascade="all, delete-orphan",
    )
    linked_patients: Mapped[list["Patient"]] = relationship(
        back_populates="linked_user",
        foreign_keys="[Patient.linked_user_id]",
    )
    chat_history: Mapped[list["ChatHistory"]] = relationship(back_populates="user")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=False
    )
    linked_user_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    gender: Mapped[str] = mapped_column(String(20), nullable=False)
    blood_group: Mapped[str | None] = mapped_column(String(5), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    owner_user: Mapped[User] = relationship(
        back_populates="patients",
        foreign_keys=[owner_user_id],
    )
    linked_user: Mapped[User | None] = relationship(
        back_populates="linked_patients",
        foreign_keys=[linked_user_id],
        lazy="select",
    )
    visits: Mapped[list["Visit"]] = relationship(back_populates="patient")
    documents: Mapped[list["Document"]] = relationship(back_populates="patient")
    lab_results: Mapped[list["LabResult"]] = relationship(back_populates="patient")
    medications: Mapped[list["Medication"]] = relationship(back_populates="patient")
    medical_conditions: Mapped[list["MedicalCondition"]] = relationship(
        back_populates="patient"
    )
    allergies: Mapped[list["Allergy"]] = relationship(back_populates="patient")
    imaging_studies: Mapped[list["ImagingStudy"]] = relationship(back_populates="patient")
    embeddings: Mapped[list["Embedding"]] = relationship(back_populates="patient")
    timeline_events: Mapped[list["TimelineEvent"]] = relationship(back_populates="patient")
    ai_insights: Mapped[list["AIInsight"]] = relationship(back_populates="patient")
    chat_history: Mapped[list["ChatHistory"]] = relationship(back_populates="patient")


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    doctors: Mapped[list["Doctor"]] = relationship(back_populates="hospital")
    visits: Mapped[list["Visit"]] = relationship(back_populates="hospital")


class PatientConsent(Base):
    """Patient-controlled permissions for AI processing and cross-hospital sharing."""

    __tablename__ = "patient_consents"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=False
    )
    ai_processing_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    cross_hospital_allowed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=True, unique=True
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("hospitals.id"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    specialization: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    hospital: Mapped[Hospital | None] = relationship(back_populates="doctors")
    visits: Mapped[list["Visit"]] = relationship(back_populates="doctor")
    medications: Mapped[list["Medication"]] = relationship(back_populates="doctor")
    medical_conditions: Mapped[list["MedicalCondition"]] = relationship(
        back_populates="diagnosed_by_doctor"
    )


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("doctors.id"), nullable=True
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("hospitals.id"), nullable=True
    )
    visit_type: Mapped[str] = mapped_column(String(30), nullable=False)
    visit_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    intake_modality: Mapped[str] = mapped_column(
        String(20), nullable=False, default="manual", server_default="manual"
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="scheduled", server_default="scheduled"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="visits")
    doctor: Mapped[Doctor | None] = relationship(back_populates="visits")
    hospital: Mapped[Hospital | None] = relationship(back_populates="visits")
    documents: Mapped[list["Document"]] = relationship(back_populates="visit")
    medical_conditions: Mapped[list["MedicalCondition"]] = relationship(back_populates="visit")
    medications: Mapped[list["Medication"]] = relationship(back_populates="visit")
    lab_results: Mapped[list["LabResult"]] = relationship(back_populates="visit")
    allergies: Mapped[list["Allergy"]] = relationship(back_populates="visit")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("hospitals.id"), nullable=True
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("visits.id"), nullable=True
    )
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    file_url: Mapped[str] = mapped_column(Text, nullable=False)
    file_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_engine: Mapped[str | None] = mapped_column(String(30), nullable=True)
    extracted_entities: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="uploaded")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    patient: Mapped[Patient] = relationship(back_populates="documents")
    visit: Mapped[Visit | None] = relationship(back_populates="documents")
    uploaded_by_user: Mapped[User] = relationship(lazy="select")
    medical_entities: Mapped[list["MedicalEntity"]] = relationship(back_populates="document")
    ai_processing: Mapped[list["AIProcessing"]] = relationship(back_populates="document")
    embeddings: Mapped[list["Embedding"]] = relationship(back_populates="document")
    lab_results: Mapped[list["LabResult"]] = relationship(back_populates="document")
    medications: Mapped[list["Medication"]] = relationship(back_populates="document")
    imaging_studies: Mapped[list["ImagingStudy"]] = relationship(back_populates="document")


class MedicalEntity(Base):
    __tablename__ = "medical_entities"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=False
    )
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_name: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    normalized_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bounding_box: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="medical_entities")


class AIProcessing(Base):
    __tablename__ = "ai_processing"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=False
    )
    processing_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    runtime_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="ai_processing")


class Embedding(Base):
    __tablename__ = "embeddings"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    chunk_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    vector_id: Mapped[str] = mapped_column(String(255), nullable=False)
    chunk_metadata: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="embeddings")
    patient: Mapped[Patient] = relationship(back_populates="embeddings")


class LabResult(Base):
    __tablename__ = "lab_results"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("visits.id"), nullable=True
    )
    test_name: Mapped[str] = mapped_column(String(100), nullable=False)
    test_value: Mapped[float] = mapped_column(Numeric(10, 3), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reference_low: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    reference_high: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    test_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="lab_results")
    patient: Mapped[Patient] = relationship(back_populates="lab_results")
    visit: Mapped["Visit | None"] = relationship(back_populates="lab_results")


class Medication(Base):
    __tablename__ = "medications"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("visits.id"), nullable=True
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("doctors.id"), nullable=True
    )
    medicine_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dosage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(50), nullable=True)
    timing: Mapped[str | None] = mapped_column(String(100), nullable=True)
    route: Mapped[str | None] = mapped_column(String(50), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    refills: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0, server_default="0")
    duration: Mapped[str | None] = mapped_column(String(50), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document | None] = relationship(back_populates="medications")
    patient: Mapped[Patient] = relationship(back_populates="medications")
    visit: Mapped["Visit | None"] = relationship(back_populates="medications")
    doctor: Mapped[Doctor | None] = relationship(back_populates="medications")


class MedicalCondition(Base):
    __tablename__ = "medical_conditions"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("visits.id"), nullable=True
    )
    condition_name: Mapped[str] = mapped_column(String(255), nullable=False)
    icd10_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    diagnosed_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("doctors.id"), nullable=True
    )
    diagnosis_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="medical_conditions")
    visit: Mapped[Visit | None] = relationship(back_populates="medical_conditions")
    diagnosed_by_doctor: Mapped[Doctor | None] = relationship(back_populates="medical_conditions")


class Allergy(Base):
    __tablename__ = "allergies"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(), ForeignKey("visits.id"), nullable=True
    )
    allergen: Mapped[str] = mapped_column(String(255), nullable=False)
    reaction: Mapped[str | None] = mapped_column(String(255), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="allergies")
    visit: Mapped["Visit | None"] = relationship(back_populates="allergies")


class ImagingStudy(Base):
    __tablename__ = "imaging_studies"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("documents.id"), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    modality: Mapped[str] = mapped_column(String(30), nullable=False)
    body_part: Mapped[str | None] = mapped_column(String(100), nullable=True)
    findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    study_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    document: Mapped[Document] = relationship(back_populates="imaging_studies")
    patient: Mapped[Patient] = relationship(back_populates="imaging_studies")
    imaging_findings: Mapped[list["ImagingFinding"]] = relationship(back_populates="study")


class ImagingFinding(Base):
    __tablename__ = "imaging_findings"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    study_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("imaging_studies.id"), nullable=False
    )
    finding_name: Mapped[str] = mapped_column(String(255), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    location: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    study: Mapped[ImagingStudy] = relationship(back_populates="imaging_findings")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_table: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="timeline_events")


class AIInsight(Base):
    __tablename__ = "ai_insights"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    insight_type: Mapped[str] = mapped_column(String(30), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_document_ids: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="ai_insights")


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("patients.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    retrieved_context: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    patient: Mapped[Patient] = relationship(back_populates="chat_history")
    user: Mapped[User] = relationship(back_populates="chat_history")


class PatientLinkRequest(Base):
    """Patient-initiated request to link an existing hospital record after manual identity verification."""

    __tablename__ = "patient_link_requests"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    """In-app workflow notification; contains no clinical narrative."""

    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class AuditLogImmutableError(RuntimeError):
    """Raised when application code attempts to UPDATE or DELETE an audit_log row."""


class AuditLog(Base):
    """Insert-only access log. IDs and action labels only — never PHI text."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID(), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id"), nullable=False
    )
    # No FK to patients: audit rows must outlive hard-deletes of the record.
    patient_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    intake_modality: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


def _refuse_audit_log_mutation() -> None:
    raise AuditLogImmutableError(
        "audit_log is insert-only; UPDATE and DELETE are not allowed"
    )


def _orm_execute_targets_audit_log(execute_state: Any) -> bool:
    mapper = getattr(execute_state, "bind_mapper", None)
    if mapper is not None and getattr(mapper, "class_", None) is AuditLog:
        return True
    for candidate in getattr(execute_state, "all_mappers", ()) or ():
        if getattr(candidate, "class_", None) is AuditLog:
            return True
    return False


@event.listens_for(AuditLog, "before_update")
def _reject_audit_log_update(_mapper, _connection, _target) -> None:
    _refuse_audit_log_mutation()


@event.listens_for(AuditLog, "before_delete")
def _reject_audit_log_delete(_mapper, _connection, _target) -> None:
    _refuse_audit_log_mutation()


@event.listens_for(Session, "before_flush")
def _reject_audit_log_flush(session, _flush_context, _instances) -> None:
    if any(isinstance(obj, AuditLog) for obj in session.dirty):
        _refuse_audit_log_mutation()
    if any(isinstance(obj, AuditLog) for obj in session.deleted):
        _refuse_audit_log_mutation()


@event.listens_for(Session, "do_orm_execute")
def _reject_audit_log_orm_execute(execute_state) -> None:
    if execute_state.is_insert or execute_state.is_select:
        return
    if not (execute_state.is_update or execute_state.is_delete):
        return
    if _orm_execute_targets_audit_log(execute_state):
        _refuse_audit_log_mutation()
