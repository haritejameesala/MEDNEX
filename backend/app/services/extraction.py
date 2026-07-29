from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Allergy, Doctor, Hospital, LabResult, MedicalCondition, Medication, MedicalEntity
from app.services.timeline import MedicalTimelineService


class MedicalExtractionService:
    """Rule-based medical entity extraction service for uploaded documents."""

    def __init__(self) -> None:
        self.timeline_service = MedicalTimelineService()
        self._medicine_keywords = ["medication", "medicine", "tablet", "capsule", "dose", "drug"]
        self._diagnosis_keywords = ["diagnosis", "diagnosed", "condition", "disease", "illness"]
        self._allergy_keywords = ["allergy", "allergic", "allergen", "reaction"]
        self._lab_keywords = ["lab", "labs", "test", "result", "value", "cbc", "glucose", "cholesterol"]
        self._hospital_keywords = ["hospital", "clinic", "medical center"]
        self._doctor_keywords = ["doctor", "dr", "physician", "provider"]
        self._date_pattern = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ ]\d{2,4})\b", re.IGNORECASE)

    async def extract_and_store(self, *, db: AsyncSession, document_id: UUID, patient_id: UUID, text: str) -> dict[str, Any]:
        entities = self._extract_entities(text)
        self._store_entities(db=db, document_id=document_id, patient_id=patient_id, entities=entities)
        self.timeline_service.create_events_for_entities(
            db=db,
            patient_id=patient_id,
            document_id=document_id,
            entities=entities,
        )
        await db.commit()
        return {"entities": entities}

    def _extract_entities(self, text: str) -> dict[str, Any]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        entities: dict[str, Any] = {
            "medicines": [],
            "diagnoses": [],
            "allergies": [],
            "lab_results": [],
            "hospitals": [],
            "doctors": [],
            "dates": [],
        }

        for line in lines:
            lower = line.lower()
            if any(keyword in lower for keyword in self._medicine_keywords):
                entities["medicines"].append({"name": line, "source": line})
            if any(keyword in lower for keyword in self._diagnosis_keywords):
                entities["diagnoses"].append({"name": line, "source": line})
            if any(keyword in lower for keyword in self._allergy_keywords):
                entities["allergies"].append({"name": line, "source": line})
            if any(keyword in lower for keyword in self._lab_keywords):
                entities["lab_results"].append({"name": line, "source": line})
            if any(keyword in lower for keyword in self._hospital_keywords):
                entities["hospitals"].append({"name": line, "source": line})
            if any(keyword in lower for keyword in self._doctor_keywords):
                entities["doctors"].append({"name": line, "source": line})

            for match in self._date_pattern.findall(line):
                entities["dates"].append({"value": match, "source": line})

        return {key: value for key, value in entities.items() if value}

    def _store_entities(self, *, db: AsyncSession, document_id: UUID, patient_id: UUID, entities: dict[str, Any]) -> None:
        for entity_type, items in entities.items():
            for item in items:
                if entity_type == "medicines":
                    medication = Medication(
                        document_id=document_id,
                        patient_id=patient_id,
                        medicine_name=item["name"],
                        status="active",
                    )
                    db.add(medication)
                elif entity_type == "diagnoses":
                    condition = MedicalCondition(
                        patient_id=patient_id,
                        condition_name=item["name"],
                        status="active",
                    )
                    db.add(condition)
                elif entity_type == "allergies":
                    allergy = Allergy(patient_id=patient_id, allergen=item["name"], severity="unknown")
                    db.add(allergy)
                elif entity_type == "lab_results":
                    lab = LabResult(
                        document_id=document_id,
                        patient_id=patient_id,
                        test_name=item["name"],
                        test_value=0.0,
                        status="pending",
                        test_date=datetime.utcnow().date(),
                    )
                    db.add(lab)
                elif entity_type == "hospitals":
                    hospital = Hospital(name=item["name"], city="Unknown")
                    db.add(hospital)
                elif entity_type == "doctors":
                    doctor = Doctor(name=item["name"], specialization=None)
                    db.add(doctor)
                elif entity_type == "dates":
                    pass

                db.add(
                    MedicalEntity(
                        document_id=document_id,
                        entity_type=entity_type,
                        entity_name=item.get("name") or item.get("value") or "unknown",
                        entity_value=item.get("value") or item.get("name") or "unknown",
                        confidence=0.5,
                    )
                )
