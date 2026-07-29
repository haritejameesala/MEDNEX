from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Allergy, Medication


class DrugInteractionService:
    """Detect medication interactions, duplicate medicines, and allergy conflicts."""

    async def analyze(self, *, db: AsyncSession, patient_id: UUID) -> dict[str, Any]:
        medications_result = await db.execute(select(Medication).where(Medication.patient_id == patient_id))
        medications = medications_result.scalars().all()

        allergies_result = await db.execute(select(Allergy).where(Allergy.patient_id == patient_id))
        allergies = allergies_result.scalars().all()

        warnings: list[dict[str, Any]] = []
        warnings.extend(self._detect_duplicate_meds(medications))
        warnings.extend(self._detect_allergy_conflicts(medications, allergies))
        warnings.extend(self._detect_interactions(medications))

        return {
            "patient_id": str(patient_id),
            "warnings": warnings,
        }

    def _detect_duplicate_meds(self, medications: list[Medication]) -> list[dict[str, Any]]:
        names: dict[str, list[Medication]] = {}
        for medication in medications:
            key = self._normalize_name(medication.medicine_name)
            names.setdefault(key, []).append(medication)

        duplicates = []
        for key, items in names.items():
            if len(items) > 1:
                duplicates.append(
                    {
                        "type": "duplicate_medicine",
                        "message": f"Multiple entries found for {items[0].medicine_name}.",
                        "medicines": [item.medicine_name for item in items],
                    }
                )
        return duplicates

    def _detect_allergy_conflicts(self, medications: list[Medication], allergies: list[Allergy]) -> list[dict[str, Any]]:
        warnings = []
        allergy_names = {self._normalize_name(item.allergen) for item in allergies}
        for medication in medications:
            med_name = self._normalize_name(medication.medicine_name)
            if med_name in allergy_names:
                warnings.append(
                    {
                        "type": "allergy_conflict",
                        "message": f"Medication {medication.medicine_name} may conflict with a recorded allergy.",
                        "medicine": medication.medicine_name,
                    }
                )
        return warnings

    def _detect_interactions(self, medications: list[Medication]) -> list[dict[str, Any]]:
        rules = {
            "aspirin": ["warfarin", "clopidogrel"],
            "warfarin": ["aspirin", "ibuprofen"],
            "ibuprofen": ["warfarin", "aspirin"],
            "metformin": ["glimepiride"],
        }

        warnings = []
        names = [self._normalize_name(item.medicine_name) for item in medications]
        for index, name in enumerate(names):
            for other_name in names[index + 1 :]:
                if name in rules and other_name in rules[name]:
                    warnings.append(
                        {
                            "type": "drug_interaction",
                            "message": f"{medications[index].medicine_name} may interact with {medications[index + 1 + names[index + 1 :].index(other_name)].medicine_name}.",
                            "medicines": [medications[index].medicine_name, medications[index + 1 + names[index + 1 :].index(other_name)].medicine_name],
                        }
                    )
        return warnings

    def _normalize_name(self, value: str) -> str:
        return " ".join(value.lower().split())
