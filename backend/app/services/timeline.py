from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import TimelineEvent


class MedicalTimelineService:
    """Create automatic timeline events from structured medical data."""

    def __init__(self) -> None:
        self._event_type_map = {
            "medicines": "medication",
            "diagnoses": "diagnosis",
            "allergies": "allergy",
            "lab_results": "lab_result",
            "hospitals": "hospital",
            "doctors": "doctor",
            "dates": "date",
        }

    def create_events_for_entities(
        self,
        *,
        db: AsyncSession,
        patient_id: UUID,
        document_id: UUID | None = None,
        entities: dict[str, Any] | None = None,
    ) -> list[TimelineEvent]:
        if not entities:
            return []

        events: list[TimelineEvent] = []
        for entity_type, items in entities.items():
            for item in items:
                event_type = self._event_type_map.get(entity_type, "medical_event")
                name = item.get("name") or item.get("value") or "medical record"
                description = item.get("source") or None
                event_date = self._parse_event_date(item)
                title = self._build_title(entity_type=entity_type, name=name)

                event = TimelineEvent(
                    patient_id=patient_id,
                    event_type=event_type,
                    source_table="medical_entities",
                    source_id=document_id,
                    title=title,
                    description=description,
                    event_date=event_date,
                )
                db.add(event)
                events.append(event)

        return events

    def _build_title(self, *, entity_type: str, name: str) -> str:
        labels = {
            "medicines": "Medication recorded",
            "diagnoses": "Diagnosis recorded",
            "allergies": "Allergy recorded",
            "lab_results": "Lab result recorded",
            "hospitals": "Hospital recorded",
            "doctors": "Doctor recorded",
            "dates": "Date recorded",
        }
        prefix = labels.get(entity_type, "Medical event recorded")
        return f"{prefix}: {name}" if name else prefix

    def _parse_event_date(self, item: dict[str, Any]) -> date:
        value = item.get("value") or item.get("name") or ""
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
            try:
                return datetime.strptime(str(value), fmt).date()
            except ValueError:
                continue
        return datetime.utcnow().date()
