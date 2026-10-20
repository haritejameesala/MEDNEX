from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BaseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class UserCreate(BaseSchema):
    email: str = Field(..., max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., max_length=255)
    role: str = Field(default="patient", max_length=30)


class UserUpdate(BaseSchema):
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    password_hash: str | None = Field(default=None, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    role: str | None = Field(default=None, max_length=30)


class UserResponse(BaseSchema):
    id: UUID
    email: str
    phone: str | None
    full_name: str
    role: str
    hospital_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class PatientCreate(BaseSchema):
    owner_user_id: UUID
    linked_user_id: UUID | None = None
    full_name: str = Field(..., max_length=255)
    date_of_birth: date
    gender: str = Field(..., max_length=20)
    blood_group: str | None = Field(default=None, max_length=5)
    height_cm: float | None = None
    weight_kg: float | None = None


class PatientUpdate(BaseSchema):
    owner_user_id: UUID | None = None
    linked_user_id: UUID | None = None
    full_name: str | None = Field(default=None, max_length=255)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    blood_group: str | None = Field(default=None, max_length=5)
    height_cm: float | None = None
    weight_kg: float | None = None


class PatientResponse(BaseSchema):
    id: UUID
    owner_user_id: UUID
    linked_user_id: UUID | None
    full_name: str
    date_of_birth: date
    gender: str
    blood_group: str | None
    height_cm: float | None
    weight_kg: float | None
    created_at: datetime
    updated_at: datetime


class HospitalCreate(BaseSchema):
    name: str = Field(..., max_length=255)
    city: str = Field(..., max_length=100)
    address: str | None = None
    phone: str | None = Field(default=None, max_length=20)


class HospitalUpdate(BaseSchema):
    name: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=100)
    address: str | None = None
    phone: str | None = Field(default=None, max_length=20)


class HospitalResponse(BaseSchema):
    id: UUID
    name: str
    city: str
    address: str | None
    phone: str | None
    created_at: datetime


class DoctorCreate(BaseSchema):
    hospital_id: UUID | None = None
    name: str = Field(..., max_length=255)
    specialization: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)


class DoctorUpdate(BaseSchema):
    hospital_id: UUID | None = None
    name: str | None = Field(default=None, max_length=255)
    specialization: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=20)


class DoctorResponse(BaseSchema):
    id: UUID
    user_id: UUID | None = None
    hospital_id: UUID | None
    name: str
    specialization: str | None
    phone: str | None
    created_at: datetime


class VisitCreate(BaseSchema):
    patient_id: UUID
    doctor_id: UUID | None = None
    hospital_id: UUID | None = None
    visit_type: str = Field(..., max_length=30)
    visit_date: date
    reason: str | None = None
    notes: str | None = None
    intake_modality: str = Field(default="manual", max_length=20)


class VisitUpdate(BaseSchema):
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    hospital_id: UUID | None = None
    visit_type: str | None = Field(default=None, max_length=30)
    visit_date: date | None = None
    reason: str | None = None
    notes: str | None = None
    intake_modality: str | None = Field(default=None, max_length=20)


class VisitResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    doctor_id: UUID | None
    hospital_id: UUID | None
    visit_type: str
    visit_date: date
    reason: str | None
    notes: str | None
    intake_modality: str
    status: str = "scheduled"
    created_at: datetime


class VisitIntakeTextRequest(BaseSchema):
    patient_id: UUID
    text: str = Field(..., min_length=1)
    modality: str = Field(default="voice", max_length=20)
    intake_modality: str | None = Field(default=None, max_length=20)
    document_id: UUID | None = None
    visit_id: UUID | None = None
    visit_type: str | None = Field(default=None, max_length=30)
    visit_date: date | None = None

    @model_validator(mode="before")
    @classmethod
    def _accept_transcript_alias(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        payload = dict(data)
        if not payload.get("text") and payload.get("transcript"):
            payload["text"] = payload.pop("transcript")
        else:
            payload.pop("transcript", None)
        return payload

    @model_validator(mode="after")
    def _apply_intake_modality(self) -> VisitIntakeTextRequest:
        """Chat save-as-visit sends intake_modality; the router reads modality."""
        if self.intake_modality:
            self.modality = self.intake_modality
        return self


class ClinicalQuestionRequest(BaseSchema):
    """JSON body so clinical questions are not placed in URL query strings."""

    question: str = Field(..., min_length=1, max_length=8000)
    user_id: UUID | None = None


class RagQueryRequest(BaseSchema):
    patient_id: UUID
    question: str = Field(..., min_length=1, max_length=8000)
    limit: int = Field(default=5, ge=1, le=50)


class VisitIntakeResponse(BaseSchema):
    visit_id: UUID
    patient_id: UUID
    document_id: UUID | None = None
    intake_modality: str
    visit_type: str
    visit_date: date
    reason: str | None = None
    extraction_status: str
    condition_count: int = 0
    medication_count: int = 0
    lab_result_count: int = 0
    allergy_count: int = 0


class DocumentCreate(BaseSchema):
    patient_id: UUID
    hospital_id: UUID | None = None
    visit_id: UUID | None = None
    uploaded_by_user_id: UUID
    document_type: str = Field(..., max_length=30)
    file_url: str
    original_filename: str = Field(..., max_length=255)
    mime_type: str = Field(..., max_length=100)
    ocr_text: str | None = None
    ocr_engine: str | None = Field(default=None, max_length=30)
    extracted_entities: dict[str, Any] | None = None
    ai_summary: str | None = None
    processing_status: str = Field(default="uploaded", max_length=30)


class DocumentUpdate(BaseSchema):
    patient_id: UUID | None = None
    hospital_id: UUID | None = None
    visit_id: UUID | None = None
    uploaded_by_user_id: UUID | None = None
    document_type: str | None = Field(default=None, max_length=30)
    file_url: str | None = None
    original_filename: str | None = Field(default=None, max_length=255)
    mime_type: str | None = Field(default=None, max_length=100)
    ocr_text: str | None = None
    ocr_engine: str | None = Field(default=None, max_length=30)
    extracted_entities: dict[str, Any] | None = None
    ai_summary: str | None = None
    processing_status: str | None = Field(default=None, max_length=30)


class DocumentResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    hospital_id: UUID | None = None
    visit_id: UUID | None
    uploaded_by_user_id: UUID
    document_type: str
    file_url: str
    original_filename: str
    mime_type: str
    ocr_text: str | None
    ocr_engine: str | None
    extracted_entities: dict[str, Any] | None
    ai_summary: str | None
    processing_status: str
    created_at: datetime
    updated_at: datetime


class MedicalEntityCreate(BaseSchema):
    document_id: UUID
    entity_type: str = Field(..., max_length=30)
    entity_name: str = Field(..., max_length=255)
    entity_value: str | None = Field(default=None, max_length=255)
    normalized_name: str | None = Field(default=None, max_length=255)
    confidence: float | None = None
    page_number: int | None = None
    bounding_box: dict[str, Any] | None = None


class MedicalEntityUpdate(BaseSchema):
    document_id: UUID | None = None
    entity_type: str | None = Field(default=None, max_length=30)
    entity_name: str | None = Field(default=None, max_length=255)
    entity_value: str | None = Field(default=None, max_length=255)
    normalized_name: str | None = Field(default=None, max_length=255)
    confidence: float | None = None
    page_number: int | None = None
    bounding_box: dict[str, Any] | None = None


class MedicalEntityResponse(BaseSchema):
    id: UUID
    document_id: UUID
    entity_type: str
    entity_name: str
    entity_value: str | None
    normalized_name: str | None
    confidence: float | None
    page_number: int | None
    bounding_box: dict[str, Any] | None
    created_at: datetime


class AIProcessingCreate(BaseSchema):
    document_id: UUID
    processing_stage: str = Field(..., max_length=30)
    model_used: str | None = Field(default=None, max_length=100)
    status: str = Field(default="pending", max_length=20)
    confidence: float | None = None
    runtime_ms: int | None = None
    error_message: str | None = None
    processed_at: datetime | None = None


class AIProcessingUpdate(BaseSchema):
    document_id: UUID | None = None
    processing_stage: str | None = Field(default=None, max_length=30)
    model_used: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, max_length=20)
    confidence: float | None = None
    runtime_ms: int | None = None
    error_message: str | None = None
    processed_at: datetime | None = None


class AIProcessingResponse(BaseSchema):
    id: UUID
    document_id: UUID
    processing_stage: str
    model_used: str | None
    status: str
    confidence: float | None
    runtime_ms: int | None
    error_message: str | None
    processed_at: datetime | None
    created_at: datetime


class EmbeddingCreate(BaseSchema):
    document_id: UUID
    patient_id: UUID
    chunk_number: int
    chunk_text: str
    vector_id: str = Field(..., max_length=255)
    chunk_metadata: dict[str, Any] | None = None


class EmbeddingUpdate(BaseSchema):
    document_id: UUID | None = None
    patient_id: UUID | None = None
    chunk_number: int | None = None
    chunk_text: str | None = None
    vector_id: str | None = Field(default=None, max_length=255)
    chunk_metadata: dict[str, Any] | None = None


class EmbeddingResponse(BaseSchema):
    id: UUID
    document_id: UUID
    patient_id: UUID
    chunk_number: int
    chunk_text: str
    vector_id: str
    chunk_metadata: dict[str, Any] | None
    created_at: datetime


class LabResultCreate(BaseSchema):
    document_id: UUID
    patient_id: UUID
    visit_id: UUID | None = None
    test_name: str = Field(..., max_length=100)
    test_value: float
    unit: str | None = Field(default=None, max_length=20)
    reference_low: float | None = None
    reference_high: float | None = None
    status: str = Field(..., max_length=20)
    test_date: date


class LabResultUpdate(BaseSchema):
    document_id: UUID | None = None
    patient_id: UUID | None = None
    visit_id: UUID | None = None
    test_name: str | None = Field(default=None, max_length=100)
    test_value: float | None = None
    unit: str | None = Field(default=None, max_length=20)
    reference_low: float | None = None
    reference_high: float | None = None
    status: str | None = Field(default=None, max_length=20)
    test_date: date | None = None


class LabResultResponse(BaseSchema):
    id: UUID
    document_id: UUID
    patient_id: UUID
    visit_id: UUID | None = None
    test_name: str
    test_value: float
    unit: str | None
    reference_low: float | None
    reference_high: float | None
    status: str
    test_date: date
    created_at: datetime


class MedicationCreate(BaseSchema):
    document_id: UUID | None = None
    patient_id: UUID
    visit_id: UUID | None = None
    doctor_id: UUID | None = None
    medicine_name: str = Field(..., max_length=255)
    dosage: str | None = Field(default=None, max_length=50)
    frequency: str | None = Field(default=None, max_length=50)
    timing: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=50)
    instructions: str | None = Field(default=None, max_length=2000)
    quantity: int | None = Field(default=None, ge=0, le=10000)
    refills: int | None = Field(default=0, ge=0, le=20)
    duration: str | None = Field(default=None, max_length=50)
    start_date: date | None = None
    end_date: date | None = None
    status: str = Field(default="active", max_length=20)


class MedicationUpdate(BaseSchema):
    document_id: UUID | None = None
    patient_id: UUID | None = None
    visit_id: UUID | None = None
    doctor_id: UUID | None = None
    medicine_name: str | None = Field(default=None, max_length=255)
    dosage: str | None = Field(default=None, max_length=50)
    frequency: str | None = Field(default=None, max_length=50)
    timing: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=50)
    instructions: str | None = Field(default=None, max_length=2000)
    quantity: int | None = Field(default=None, ge=0, le=10000)
    refills: int | None = Field(default=0, ge=0, le=20)
    duration: str | None = Field(default=None, max_length=50)
    start_date: date | None = None
    end_date: date | None = None
    status: str | None = Field(default=None, max_length=20)


class MedicationResponse(BaseSchema):
    id: UUID
    document_id: UUID | None
    patient_id: UUID
    visit_id: UUID | None = None
    doctor_id: UUID | None
    medicine_name: str
    dosage: str | None
    frequency: str | None
    timing: str | None = None
    route: str | None = None
    instructions: str | None = None
    quantity: int | None = None
    refills: int | None = None
    duration: str | None
    start_date: date | None
    end_date: date | None
    status: str
    created_at: datetime


class MedicalConditionCreate(BaseSchema):
    patient_id: UUID
    visit_id: UUID | None = None
    condition_name: str = Field(..., max_length=255)
    icd10_code: str | None = Field(default=None, max_length=10)
    severity: str | None = Field(default=None, max_length=20)
    confidence: float | None = None
    diagnosed_by: UUID | None = None
    diagnosis_date: date | None = None
    status: str = Field(default="active", max_length=20)
    notes: str | None = None


class MedicalConditionUpdate(BaseSchema):
    patient_id: UUID | None = None
    visit_id: UUID | None = None
    condition_name: str | None = Field(default=None, max_length=255)
    icd10_code: str | None = Field(default=None, max_length=10)
    severity: str | None = Field(default=None, max_length=20)
    confidence: float | None = None
    diagnosed_by: UUID | None = None
    diagnosis_date: date | None = None
    status: str | None = Field(default=None, max_length=20)
    notes: str | None = None


class MedicalConditionResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    visit_id: UUID | None
    condition_name: str
    icd10_code: str | None
    severity: str | None
    confidence: float | None
    diagnosed_by: UUID | None
    diagnosis_date: date | None
    status: str
    notes: str | None
    created_at: datetime


class AllergyCreate(BaseSchema):
    patient_id: UUID
    visit_id: UUID | None = None
    allergen: str = Field(..., max_length=255)
    reaction: str | None = Field(default=None, max_length=255)
    severity: str = Field(..., max_length=20)


class AllergyUpdate(BaseSchema):
    patient_id: UUID | None = None
    visit_id: UUID | None = None
    allergen: str | None = Field(default=None, max_length=255)
    reaction: str | None = Field(default=None, max_length=255)
    severity: str | None = Field(default=None, max_length=20)


class AllergyResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    visit_id: UUID | None = None
    allergen: str
    reaction: str | None
    severity: str
    created_at: datetime


class ImagingStudyCreate(BaseSchema):
    document_id: UUID
    patient_id: UUID
    modality: str = Field(..., max_length=30)
    body_part: str | None = Field(default=None, max_length=100)
    findings: str | None = None
    study_date: date


class ImagingStudyUpdate(BaseSchema):
    document_id: UUID | None = None
    patient_id: UUID | None = None
    modality: str | None = Field(default=None, max_length=30)
    body_part: str | None = Field(default=None, max_length=100)
    findings: str | None = None
    study_date: date | None = None


class ImagingStudyResponse(BaseSchema):
    id: UUID
    document_id: UUID
    patient_id: UUID
    modality: str
    body_part: str | None
    findings: str | None
    study_date: date
    created_at: datetime


class ImagingFindingCreate(BaseSchema):
    study_id: UUID
    finding_name: str = Field(..., max_length=255)
    confidence: float | None = None
    location: str | None = Field(default=None, max_length=100)
    model_used: str | None = Field(default=None, max_length=100)


class ImagingFindingUpdate(BaseSchema):
    study_id: UUID | None = None
    finding_name: str | None = Field(default=None, max_length=255)
    confidence: float | None = None
    location: str | None = Field(default=None, max_length=100)
    model_used: str | None = Field(default=None, max_length=100)


class ImagingFindingResponse(BaseSchema):
    id: UUID
    study_id: UUID
    finding_name: str
    confidence: float | None
    location: str | None
    model_used: str | None
    created_at: datetime


class TimelineEventCreate(BaseSchema):
    patient_id: UUID
    event_type: str = Field(..., max_length=30)
    source_table: str | None = Field(default=None, max_length=50)
    source_id: UUID | None = None
    title: str = Field(..., max_length=255)
    description: str | None = None
    event_date: date


class TimelineEventUpdate(BaseSchema):
    patient_id: UUID | None = None
    event_type: str | None = Field(default=None, max_length=30)
    source_table: str | None = Field(default=None, max_length=50)
    source_id: UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    description: str | None = None
    event_date: date | None = None


class TimelineEventResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    event_type: str
    source_table: str | None
    source_id: UUID | None
    title: str
    description: str | None
    event_date: date
    created_at: datetime


class AIInsightCreate(BaseSchema):
    patient_id: UUID
    insight_type: str = Field(..., max_length=30)
    content: str
    source_document_ids: dict[str, Any] | None = None
    model_used: str | None = Field(default=None, max_length=100)


class AIInsightUpdate(BaseSchema):
    patient_id: UUID | None = None
    insight_type: str | None = Field(default=None, max_length=30)
    content: str | None = None
    source_document_ids: dict[str, Any] | None = None
    model_used: str | None = Field(default=None, max_length=100)


class AIInsightResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    insight_type: str
    content: str
    source_document_ids: dict[str, Any] | None
    model_used: str | None
    created_at: datetime


class ChatHistoryCreate(BaseSchema):
    patient_id: UUID
    user_id: UUID
    role: str = Field(..., max_length=20)
    message: str
    retrieved_context: dict[str, Any] | None = None


class ChatHistoryUpdate(BaseSchema):
    patient_id: UUID | None = None
    user_id: UUID | None = None
    role: str | None = Field(default=None, max_length=20)
    message: str | None = None
    retrieved_context: dict[str, Any] | None = None


class ChatHistoryResponse(BaseSchema):
    id: UUID
    patient_id: UUID
    user_id: UUID
    role: str
    message: str
    retrieved_context: dict[str, Any] | None
    created_at: datetime
