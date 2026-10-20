"""Shared visit + diagnostics intake. OCR and voice both land here."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AIProcessing,
    Allergy,
    Doctor,
    Document,
    Hospital,
    LabResult,
    MedicalCondition,
    MedicalEntity,
    Medication,
    Patient,
    TimelineEvent,
    Visit,
)
from app.services.extraction import empty_entities, extract_entities, parse_visit_date
from app.storage.local_storage import LocalStorageBackend

logger = logging.getLogger(__name__)

ExtractFn = Callable[[str], dict[str, Any]]
IntakeModality = Literal["document", "voice"]

_ALLOWED_VISIT_TYPES = frozenset(
    {
        "consultation",
        "follow_up",
        "lab_test",
        "imaging",
        "surgery",
        "vaccination",
        "emergency",
    }
)
_DOCUMENT_TYPE_TO_VISIT = {
    "prescription": "consultation",
    "lab": "lab_test",
    "lab_report": "lab_test",
    "lab_test": "lab_test",
    "imaging": "imaging",
    "discharge": "consultation",
    "discharge_summary": "consultation",
    "voice_note": "consultation",
    "other": "consultation",
}


@dataclass
class VisitIntakeResult:
    visit_id: UUID
    patient_id: UUID
    document_id: UUID | None
    intake_modality: str
    visit_type: str
    visit_date: date
    reason: str | None
    extraction_status: str
    condition_count: int = 0
    medication_count: int = 0
    lab_result_count: int = 0
    allergy_count: int = 0
    entities: dict[str, Any] = field(default_factory=empty_entities)

    def as_response(self) -> dict[str, Any]:
        return {
            "visit_id": self.visit_id,
            "patient_id": self.patient_id,
            "document_id": self.document_id,
            "intake_modality": self.intake_modality,
            "visit_type": self.visit_type,
            "visit_date": self.visit_date,
            "reason": self.reason,
            "extraction_status": self.extraction_status,
            "condition_count": self.condition_count,
            "medication_count": self.medication_count,
            "lab_result_count": self.lab_result_count,
            "allergy_count": self.allergy_count,
        }


class VisitIntakeService:
    """Write one visit plus related diagnostic rows from raw clinical text."""

    def __init__(self, extract_fn: ExtractFn | None = None) -> None:
        self._extract = extract_fn or extract_entities
        self._storage = LocalStorageBackend()

    async def ingest(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        raw_text: str,
        modality: str,
        document_id: UUID | None = None,
        existing_visit_id: UUID | None = None,
        visit_type: str | None = None,
        visit_date: date | None = None,
        document_type: str | None = None,
        audio_path: str | None = None,
    ) -> VisitIntakeResult:
        """Extract then persist visits + diagnostics in the current transaction.

        Does not commit. Callers (or the request session) commit once.
        Raw source text is stored on the visit and/or document; it is never logged.
        """
        del audio_path  # path lives on documents.file_url; kept for API symmetry
        intake_modality = _normalize_modality(modality)
        patient = await db.get(Patient, patient_id)
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        document = await self._load_document(db, document_id)
        if document is None:
            document = Document(
                patient_id=patient_id,
                uploaded_by_user_id=patient.owner_user_id,
                document_type="voice_note" if intake_modality == "voice" else "other",
                file_url=f"local://intake/{uuid4()}",
                file_data=None,
                original_filename="visit-intake.txt",
                mime_type="text/plain",
                ocr_text=raw_text or None,
                ocr_engine="visit_intake",
                processing_status="uploaded",
            )
            db.add(document)
            await db.flush()
        extraction_status = "complete"
        entities = empty_entities()
        try:
            entities = self._extract(raw_text or "")
            if not isinstance(entities, dict):
                entities = empty_entities()
                extraction_status = "failed"
        except Exception:
            logger.info(
                "Visit extraction failed patient_id=%s modality=%s",
                patient_id,
                intake_modality,
            )
            entities = empty_entities()
            extraction_status = "failed"

        resolved_date = visit_date or parse_visit_date(entities.get("visit_date")) or datetime.now(timezone.utc).date()
        resolved_type = _resolve_visit_type(
            explicit=visit_type,
            extracted=entities.get("visit_type"),
            document_type=document_type or (document.document_type if document is not None else None),
        )
        reason = _clip(entities.get("reason"), 10000)
        notes = _visit_notes(entities, raw_text, extraction_status)

        doctor = await self._get_or_create_doctor(db, entities.get("doctor_name"))
        hospital = await self._get_or_create_hospital(db, entities.get("hospital_name"))
        if doctor is not None and hospital is not None and doctor.hospital_id is None:
            doctor.hospital_id = hospital.id

        visit = await self._get_or_create_visit(
            db=db,
            existing_visit_id=existing_visit_id,
            patient_id=patient_id,
            doctor_id=doctor.id if doctor is not None else None,
            hospital_id=hospital.id if hospital is not None else None,
            visit_type=resolved_type,
            visit_date=resolved_date,
            reason=reason,
            notes=notes,
            intake_modality=intake_modality,
        )

        if document is not None:
            document.visit_id = visit.id
            if raw_text and not document.ocr_text:
                document.ocr_text = raw_text
            audit = _entities_for_document(entities)
            document.extracted_entities = audit

        conditions = self._store_conditions(
            db=db,
            patient_id=patient_id,
            visit=visit,
            doctor=doctor,
            items=entities.get("diagnoses") or [],
        )
        medications = self._store_medications(
            db=db,
            patient_id=patient_id,
            visit=visit,
            document_id=document.id if document is not None else None,
            doctor=doctor,
            items=entities.get("medications") or [],
        )
        labs = self._store_labs(
            db=db,
            patient_id=patient_id,
            visit=visit,
            document_id=document.id,
            items=entities.get("lab_results") or [],
            test_date=resolved_date,
        )
        allergies = self._store_allergies(
            db=db,
            patient_id=patient_id,
            visit=visit,
            items=entities.get("allergies") or [],
        )
        await db.flush()

        self._store_medical_entities(
            db=db,
            document_id=document.id,
            entities=entities,
        )
        self._store_ai_processing(
            db=db,
            document_id=document.id,
            extraction_status=extraction_status,
        )
        self._store_timeline(
            db=db,
            patient_id=patient_id,
            visit=visit,
            conditions=conditions,
            medications=medications,
            labs=labs,
            allergies=allergies,
        )

        await db.flush()
        logger.info(
            "Visit intake stored visit_id=%s patient_id=%s modality=%s status=%s",
            visit.id,
            patient_id,
            intake_modality,
            extraction_status,
        )
        return VisitIntakeResult(
            visit_id=visit.id,
            patient_id=patient_id,
            document_id=document.id if document is not None else None,
            intake_modality=intake_modality,
            visit_type=visit.visit_type,
            visit_date=visit.visit_date,
            reason=visit.reason,
            extraction_status=extraction_status,
            condition_count=len(conditions),
            medication_count=len(medications),
            lab_result_count=len(labs),
            allergy_count=len(allergies),
            entities=entities,
        )

    async def ingest_voice_audio(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        audio_bytes: bytes,
        request_id: str,
        suffix: str,
        content_type: str | None = None,
        uploaded_by_user_id: UUID | None = None,
    ) -> VisitIntakeResult:
        """Transcribe local audio, persist the file, then run the same intake path."""
        from app.ai.stt.pipeline import transcribe_request

        patient = await db.get(Patient, patient_id)
        if patient is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        transcript = await transcribe_request(
            audio_bytes=audio_bytes,
            request_id=request_id,
            suffix=suffix,
            patient_id=patient_id,
            db=db,
        )

        relative_path = f"audio/{patient_id}/{uuid4()}{suffix}"
        stored_path = relative_path
        try:
            stored_path = await self._storage.save(audio_bytes, relative_path)
        except Exception:
            logger.info("Voice audio persist failed request_id=%s", request_id)

        owner_id = uploaded_by_user_id or patient.owner_user_id
        document = Document(
            patient_id=patient_id,
            uploaded_by_user_id=owner_id,
            document_type="voice_note",
            file_url=stored_path,
            file_data=None,
            original_filename=f"voice-visit{suffix}",
            mime_type=content_type or "application/octet-stream",
            ocr_text=transcript,
            ocr_engine="faster-whisper",
            processing_status="uploaded",
        )
        db.add(document)
        await db.flush()

        result = await self.ingest(
            db=db,
            patient_id=patient_id,
            raw_text=transcript,
            modality="voice",
            document_id=document.id,
            document_type="voice_note",
            audio_path=stored_path,
        )
        document.processing_status = (
            "processed" if result.extraction_status == "complete" else "failed"
        )
        await db.flush()
        return result

    async def ingest_transcript(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        transcript: str,
        intake_modality: str = "voice",
        document_id: UUID | None = None,
        existing_visit_id: UUID | None = None,
        visit_type: str | None = None,
        visit_date: date | None = None,
    ) -> VisitIntakeResult:
        """Record a visit from a chat or STT transcript (no audio bytes).

        Same visit shape as OCR text intake. Transcript content is never logged.
        """
        normalized = _normalize_modality(intake_modality)
        return await self.ingest(
            db=db,
            patient_id=patient_id,
            raw_text=transcript,
            modality=normalized,
            document_id=document_id,
            existing_visit_id=existing_visit_id,
            visit_type=visit_type,
            visit_date=visit_date,
            document_type="voice_note" if normalized == "voice" else None,
        )

    async def _load_document(self, db: AsyncSession, document_id: UUID | None) -> Document | None:
        if document_id is None:
            return None
        document = await db.get(Document, document_id)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        return document

    async def _get_or_create_visit(
        self,
        *,
        db: AsyncSession,
        existing_visit_id: UUID | None,
        patient_id: UUID,
        doctor_id: UUID | None,
        hospital_id: UUID | None,
        visit_type: str,
        visit_date: date,
        reason: str | None,
        notes: str | None,
        intake_modality: str,
    ) -> Visit:
        if existing_visit_id is not None:
            visit = await db.get(Visit, existing_visit_id)
            if visit is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Visit not found")
            if visit.patient_id != patient_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Visit does not belong to patient")
            if doctor_id is not None and visit.doctor_id is None:
                visit.doctor_id = doctor_id
            if hospital_id is not None and visit.hospital_id is None:
                visit.hospital_id = hospital_id
            if not visit.reason and reason:
                visit.reason = reason
            if not visit.notes and notes:
                visit.notes = notes
            if visit.intake_modality == "manual":
                visit.intake_modality = intake_modality
            await db.flush()
            return visit

        visit = Visit(
            patient_id=patient_id,
            doctor_id=doctor_id,
            hospital_id=hospital_id,
            visit_type=visit_type,
            visit_date=visit_date,
            reason=reason,
            notes=notes,
            intake_modality=intake_modality,
        )
        db.add(visit)
        await db.flush()
        return visit

    async def _get_or_create_hospital(self, db: AsyncSession, name: Any) -> Hospital | None:
        cleaned = _clip(name, 255)
        if cleaned is None or len(cleaned) < 3:
            return None
        result = await db.execute(
            select(Hospital).where(func.lower(Hospital.name) == cleaned.lower())
        )
        hospital = result.scalars().first()
        if hospital is not None:
            return hospital
        hospital = Hospital(name=cleaned, city="Unknown")
        db.add(hospital)
        await db.flush()
        return hospital

    async def _get_or_create_doctor(self, db: AsyncSession, name: Any) -> Doctor | None:
        cleaned = _clip(name, 255)
        if cleaned is None or len(cleaned) < 3:
            return None
        result = await db.execute(
            select(Doctor).where(func.lower(Doctor.name) == cleaned.lower())
        )
        doctor = result.scalars().first()
        if doctor is not None:
            return doctor
        doctor = Doctor(name=cleaned, specialization=None)
        db.add(doctor)
        await db.flush()
        return doctor

    def _store_conditions(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        visit: Visit,
        doctor: Doctor | None,
        items: list[dict[str, Any]],
    ) -> list[MedicalCondition]:
        rows: list[MedicalCondition] = []
        for item in items:
            name = _clip(item.get("name"), 255)
            if not name:
                continue
            row = MedicalCondition(
                patient_id=patient_id,
                visit_id=visit.id,
                condition_name=name,
                icd10_code=_clip(item.get("icd10"), 10),
                severity=_clip(item.get("severity"), 20),
                confidence=_as_confidence(item.get("confidence")),
                diagnosed_by=doctor.id if doctor is not None else None,
                diagnosis_date=visit.visit_date,
                status=_clip(item.get("status"), 20) or "active",
            )
            db.add(row)
            rows.append(row)
        return rows

    def _store_medications(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        visit: Visit,
        document_id: UUID | None,
        doctor: Doctor | None,
        items: list[dict[str, Any]],
    ) -> list[Medication]:
        rows: list[Medication] = []
        for item in items:
            name = _clip(item.get("name"), 255)
            if not name:
                continue
            row = Medication(
                document_id=document_id,
                patient_id=patient_id,
                visit_id=visit.id,
                doctor_id=doctor.id if doctor is not None else None,
                medicine_name=name,
                dosage=_clip(item.get("dosage"), 50),
                frequency=_clip(item.get("frequency"), 50),
                duration=_clip(item.get("duration"), 50),
                start_date=visit.visit_date,
                status="active",
            )
            db.add(row)
            rows.append(row)
        return rows

    def _store_labs(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        visit: Visit,
        document_id: UUID,
        items: list[dict[str, Any]],
        test_date: date,
    ) -> list[LabResult]:
        rows: list[LabResult] = []
        for item in items:
            name = _clip(item.get("test_name") or item.get("name"), 100)
            if not name:
                continue
            row = LabResult(
                document_id=document_id,
                patient_id=patient_id,
                visit_id=visit.id,
                test_name=name,
                test_value=_as_lab_value(item.get("value")),
                unit=_clip(item.get("unit"), 20),
                status=_clip(item.get("status"), 20) or "pending",
                test_date=test_date,
            )
            db.add(row)
            rows.append(row)
        return rows

    def _store_allergies(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        visit: Visit,
        items: list[dict[str, Any]],
    ) -> list[Allergy]:
        rows: list[Allergy] = []
        for item in items:
            name = _clip(item.get("name") or item.get("allergen"), 255)
            if not name:
                continue
            row = Allergy(
                patient_id=patient_id,
                visit_id=visit.id,
                allergen=name,
                reaction=_clip(item.get("reaction"), 255),
                severity=_clip(item.get("severity"), 20) or "unknown",
            )
            db.add(row)
            rows.append(row)
        return rows

    def _store_medical_entities(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        entities: dict[str, Any],
    ) -> None:
        mapping = (
            ("diagnoses", "condition", "name"),
            ("medications", "medication", "name"),
            ("allergies", "allergy", "name"),
            ("lab_results", "lab_value", "test_name"),
        )
        for group, entity_type, name_field in mapping:
            for item in entities.get(group) or []:
                name = _clip(item.get(name_field) or item.get("name"), 255)
                if not name:
                    continue
                value = _clip(item.get("value") or item.get("icd10") or name, 255)
                db.add(
                    MedicalEntity(
                        document_id=document_id,
                        entity_type=entity_type,
                        entity_name=name,
                        entity_value=value,
                        confidence=_as_confidence(item.get("confidence")),
                    )
                )

    def _store_ai_processing(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        extraction_status: str,
    ) -> None:
        now = datetime.now(timezone.utc)
        db.add(
            AIProcessing(
                document_id=document_id,
                processing_stage="extraction",
                model_used="visit_intake",
                status="success" if extraction_status == "complete" else "failed",
                error_message=None if extraction_status == "complete" else "extraction failed",
                processed_at=now,
            )
        )

    def _store_timeline(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        visit: Visit,
        conditions: list[MedicalCondition],
        medications: list[Medication],
        labs: list[LabResult],
        allergies: list[Allergy],
    ) -> None:
        db.add(
            TimelineEvent(
                patient_id=patient_id,
                event_type="visit",
                source_table="visits",
                source_id=visit.id,
                title=_clip(f"Visit recorded ({visit.intake_modality})", 255) or "Visit recorded",
                description=_clip(visit.visit_type, 255),
                event_date=visit.visit_date,
            )
        )
        for condition in conditions:
            db.add(
                TimelineEvent(
                    patient_id=patient_id,
                    event_type="diagnosis",
                    source_table="medical_conditions",
                    source_id=condition.id,
                    title=_clip(f"Diagnosis recorded: {condition.condition_name}", 255) or "Diagnosis recorded",
                    description=None,
                    event_date=visit.visit_date,
                )
            )
        for medication in medications:
            db.add(
                TimelineEvent(
                    patient_id=patient_id,
                    event_type="medication",
                    source_table="medications",
                    source_id=medication.id,
                    title=_clip(f"Medication recorded: {medication.medicine_name}", 255) or "Medication recorded",
                    description=None,
                    event_date=visit.visit_date,
                )
            )
        for lab in labs:
            db.add(
                TimelineEvent(
                    patient_id=patient_id,
                    event_type="lab_result",
                    source_table="lab_results",
                    source_id=lab.id,
                    title=_clip(f"Lab result recorded: {lab.test_name}", 255) or "Lab result recorded",
                    description=None,
                    event_date=visit.visit_date,
                )
            )
        for allergy in allergies:
            db.add(
                TimelineEvent(
                    patient_id=patient_id,
                    event_type="allergy",
                    source_table="allergies",
                    source_id=allergy.id,
                    title=_clip(f"Allergy recorded: {allergy.allergen}", 255) or "Allergy recorded",
                    description=None,
                    event_date=visit.visit_date,
                )
            )


def _normalize_modality(modality: str) -> IntakeModality:
    cleaned = (modality or "").strip().lower()
    if cleaned in {"ocr", "document", "documents"}:
        return "document"
    if cleaned in {"voice", "stt", "audio", "transcript", "chat"}:
        return "voice"
    return "document"


def _resolve_visit_type(
    *,
    explicit: str | None,
    extracted: Any,
    document_type: str | None,
) -> str:
    for candidate in (explicit, extracted, _DOCUMENT_TYPE_TO_VISIT.get((document_type or "").lower())):
        if not candidate:
            continue
        cleaned = str(candidate).strip().lower().replace("-", "_").replace(" ", "_")
        if cleaned in _ALLOWED_VISIT_TYPES:
            return cleaned
    return "consultation"


def _visit_notes(entities: dict[str, Any], raw_text: str, extraction_status: str) -> str | None:
    extracted_notes = entities.get("notes")
    if isinstance(extracted_notes, list):
        extracted_notes = " ".join(str(item) for item in extracted_notes if item)
    if extraction_status != "complete":
        return raw_text or _clip(extracted_notes, None)
    return _clip(extracted_notes, None) or raw_text or None


def _entities_for_document(entities: dict[str, Any]) -> dict[str, Any]:
    """Audit payload for documents.extracted_entities — names only, not source lines."""
    return {
        "visit_type": entities.get("visit_type"),
        "visit_date": str(entities["visit_date"]) if entities.get("visit_date") else None,
        "reason": entities.get("reason"),
        "doctor_name": entities.get("doctor_name"),
        "hospital_name": entities.get("hospital_name"),
        "diagnoses": [item.get("name") for item in entities.get("diagnoses") or [] if item.get("name")],
        "medications": [item.get("name") for item in entities.get("medications") or [] if item.get("name")],
        "allergies": [item.get("name") for item in entities.get("allergies") or [] if item.get("name")],
        "lab_results": [
            item.get("test_name") or item.get("name")
            for item in entities.get("lab_results") or []
            if item.get("test_name") or item.get("name")
        ],
    }


def _clip(value: Any, max_len: int | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "n/a"}:
        return None
    if max_len is not None:
        return text[:max_len]
    return text


def _as_confidence(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return 0.0
    if number > 1:
        return 1.0
    return number


def _as_lab_value(value: Any) -> float:
    try:
        if value is None or value == "":
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
