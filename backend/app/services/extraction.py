from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.extraction.service import extract_structured_json

_VISIT_TYPES = frozenset(
    {
        "consultation",
        "follow_up",
        "follow-up",
        "lab_test",
        "imaging",
        "surgery",
        "vaccination",
        "emergency",
    }
)
_GENERIC_NAMES = frozenset(
    {
        "doctor",
        "dr",
        "physician",
        "provider",
        "hospital",
        "clinic",
        "medical center",
        "unknown",
    }
)
_DATE_PATTERN = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ ]\d{2,4})\b",
    re.IGNORECASE,
)
_LAB_VALUE_PATTERN = re.compile(
    r"([A-Za-z][A-Za-z0-9 \-]{1,40}?)\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z/%µμ]+)?",
)
_ICD10_PATTERN = re.compile(r"\b([A-TV-Z][0-9]{2}(?:\.[0-9A-TV-Z]{1,4})?)\b", re.IGNORECASE)


def empty_entities() -> dict[str, Any]:
    """Canonical visit-intake entity payload. Always the same keys."""
    return {
        "visit_type": None,
        "visit_date": None,
        "reason": None,
        "notes": None,
        "doctor_name": None,
        "hospital_name": None,
        "diagnoses": [],
        "medications": [],
        "allergies": [],
        "lab_results": [],
    }


def extract_entities(text: str) -> dict[str, Any]:
    """Shared extractor for OCR text and voice transcripts.

    Tries the existing LLM JSON prompt when a provider key is configured,
    then fills gaps from the rule-based parser. Never logs source text.
    """
    rules = _extract_entities_rules(text)
    llm_payload = extract_structured_json(text)
    if llm_payload is None:
        return rules
    return _merge_entities(_normalize_llm_payload(llm_payload), rules)


class MedicalExtractionService:
    """Rule-based medical entity extraction, with optional LLM JSON overlay."""

    def extract_entities(self, text: str) -> dict[str, Any]:
        return extract_entities(text)

    async def extract_and_store(
        self,
        *,
        db: AsyncSession,
        document_id: UUID,
        patient_id: UUID,
        text: str,
    ) -> dict[str, Any]:
        """Persist extracted visit + diagnostics. Prefer VisitIntakeService.ingest."""
        from app.services.visit_intake import VisitIntakeService

        result = await VisitIntakeService().ingest(
            db=db,
            patient_id=patient_id,
            raw_text=text,
            modality="ocr",
            document_id=document_id,
        )
        return {"entities": result.entities, "visit_id": result.visit_id}


def _extract_entities_rules(text: str) -> dict[str, Any]:
    entities = empty_entities()
    if not text or not text.strip():
        return entities

    notes: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()

        labeled = _labeled_value(
            line,
            (
                "visit date",
                "date of visit",
                "encounter date",
                "date",
            ),
        )
        if labeled and entities["visit_date"] is None:
            entities["visit_date"] = labeled

        visit_type = _labeled_value(line, ("visit type", "encounter type", "type of visit"))
        if visit_type:
            entities["visit_type"] = _normalize_visit_type(visit_type)

        reason = _labeled_value(
            line,
            ("chief complaint", "presenting complaint", "reason for visit", "reason", "cc"),
        )
        if reason:
            entities["reason"] = reason

        doctor = _labeled_value(line, ("doctor", "physician", "provider", "consultant"))
        if doctor and _usable_name(doctor):
            entities["doctor_name"] = doctor
        elif lower.startswith("dr.") or lower.startswith("dr "):
            name = line.split(":", 1)[-1].strip()
            if _usable_name(name):
                entities["doctor_name"] = name

        hospital = _labeled_value(line, ("hospital", "clinic", "facility", "medical center"))
        if hospital and _usable_name(hospital):
            entities["hospital_name"] = hospital

        diagnosis = _labeled_value(
            line,
            ("diagnosis", "diagnoses", "diagnosed", "condition", "impression"),
        )
        if diagnosis:
            entities["diagnoses"].append(_diagnosis_from_text(diagnosis))
        elif any(token in lower for token in ("diagnosis", "diagnosed", "condition", "disease", "illness")):
            entities["diagnoses"].append(_diagnosis_from_text(_strip_leading_label(line)))

        medication = _labeled_value(
            line,
            ("medication", "medications", "medicine", "prescription", "rx", "drug"),
        )
        if medication:
            entities["medications"].append(_medication_from_text(medication))
        elif any(token in lower for token in ("medication", "medicine", "tablet", "capsule", "dose", "drug")):
            entities["medications"].append(_medication_from_text(_strip_leading_label(line)))

        allergy = _labeled_value(line, ("allergy", "allergies", "allergen", "allergic to"))
        if allergy:
            entities["allergies"].append(_allergy_from_text(allergy))
        elif any(token in lower for token in ("allergy", "allergic", "allergen")):
            entities["allergies"].append(_allergy_from_text(_strip_leading_label(line)))

        lab = _labeled_value(line, ("lab", "labs", "lab result", "test", "result"))
        if lab:
            entities["lab_results"].append(_lab_from_text(lab))
        elif any(token in lower for token in ("lab", "cbc", "glucose", "cholesterol", "hba1c")):
            entities["lab_results"].append(_lab_from_text(_strip_leading_label(line)))

        note = _labeled_value(line, ("notes", "note", "plan", "comment"))
        if note:
            notes.append(note)

        if entities["visit_date"] is None:
            match = _DATE_PATTERN.search(line)
            if match:
                entities["visit_date"] = match.group(1)

        if entities["visit_type"] is None:
            for candidate in _VISIT_TYPES:
                if candidate.replace("_", " ") in lower or candidate.replace("-", " ") in lower:
                    entities["visit_type"] = _normalize_visit_type(candidate)
                    break

    if notes:
        entities["notes"] = " ".join(notes)
    return _dedupe_entities(entities)


def _normalize_llm_payload(payload: dict[str, Any]) -> dict[str, Any]:
    entities = empty_entities()
    entities["visit_type"] = _normalize_visit_type(
        _as_str(payload.get("visit_type")) or _as_str(payload.get("document_type"))
    )
    entities["visit_date"] = _as_str(payload.get("date"))
    entities["reason"] = _as_str(payload.get("chief_complaint")) or _as_str(payload.get("reason"))
    entities["doctor_name"] = _as_str(payload.get("doctor_name"))
    entities["hospital_name"] = _as_str(payload.get("hospital_name"))
    notes = payload.get("notes")
    if isinstance(notes, list):
        entities["notes"] = " ".join(str(item).strip() for item in notes if str(item).strip()) or None
    elif isinstance(notes, str) and notes.strip():
        entities["notes"] = notes.strip()

    for item in _as_list(payload.get("diagnoses")):
        name = _as_str(item.get("name")) if isinstance(item, dict) else _as_str(item)
        if not name:
            continue
        row = item if isinstance(item, dict) else {}
        entities["diagnoses"].append(
            {
                "name": name,
                "severity": _as_str(row.get("severity")),
                "status": _as_str(row.get("status")) or "active",
                "icd10": _as_str(row.get("icd10") or row.get("icd10_code")),
                "confidence": _as_float(row.get("confidence")),
            }
        )

    meds = payload.get("medications")
    if meds is None:
        meds = payload.get("medicines")
    for item in _as_list(meds):
        name = _as_str(item.get("name")) if isinstance(item, dict) else _as_str(item)
        if not name:
            continue
        row = item if isinstance(item, dict) else {}
        entities["medications"].append(
            {
                "name": name,
                "dosage": _as_str(row.get("dosage")),
                "frequency": _as_str(row.get("frequency")),
                "duration": _as_str(row.get("duration")),
            }
        )

    for item in _as_list(payload.get("allergies")):
        name = _as_str(item.get("name") or item.get("allergen")) if isinstance(item, dict) else _as_str(item)
        if not name:
            continue
        row = item if isinstance(item, dict) else {}
        entities["allergies"].append(
            {
                "name": name,
                "severity": _as_str(row.get("severity")) or "unknown",
                "reaction": _as_str(row.get("reaction")),
            }
        )

    for item in _as_list(payload.get("lab_results")):
        if isinstance(item, dict):
            test_name = _as_str(item.get("test_name") or item.get("name"))
            if not test_name:
                continue
            entities["lab_results"].append(
                {
                    "test_name": test_name,
                    "value": _as_str(item.get("value") or item.get("test_value")),
                    "unit": _as_str(item.get("unit")),
                    "status": _as_str(item.get("status")) or "pending",
                }
            )
        else:
            parsed = _lab_from_text(str(item))
            if parsed.get("test_name"):
                entities["lab_results"].append(parsed)

    return _dedupe_entities(entities)


def _merge_entities(primary: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    merged = empty_entities()
    for key in ("visit_type", "visit_date", "reason", "notes", "doctor_name", "hospital_name"):
        merged[key] = primary.get(key) or fallback.get(key)
    for key in ("diagnoses", "medications", "allergies", "lab_results"):
        merged[key] = list(primary.get(key) or []) or list(fallback.get(key) or [])
    return _dedupe_entities(merged)


def _dedupe_entities(entities: dict[str, Any]) -> dict[str, Any]:
    for key, name_field in (
        ("diagnoses", "name"),
        ("medications", "name"),
        ("allergies", "name"),
        ("lab_results", "test_name"),
    ):
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for item in entities.get(key) or []:
            name = str(item.get(name_field) or "").strip().casefold()
            if not name or name in seen:
                continue
            seen.add(name)
            unique.append(item)
        entities[key] = unique
    return entities


def _diagnosis_from_text(text: str) -> dict[str, Any]:
    icd_match = _ICD10_PATTERN.search(text)
    return {
        "name": text.strip(),
        "severity": None,
        "status": "active",
        "icd10": icd_match.group(1).upper() if icd_match else None,
        "confidence": None,
    }


def _medication_from_text(text: str) -> dict[str, Any]:
    return {
        "name": text.strip(),
        "dosage": None,
        "frequency": None,
        "duration": None,
    }


def _allergy_from_text(text: str) -> dict[str, Any]:
    return {
        "name": text.strip(),
        "severity": "unknown",
        "reaction": None,
    }


def _lab_from_text(text: str) -> dict[str, Any]:
    match = _LAB_VALUE_PATTERN.search(text)
    if match:
        return {
            "test_name": match.group(1).strip(),
            "value": match.group(2),
            "unit": (match.group(3) or "").strip() or None,
            "status": "pending",
        }
    return {
        "test_name": text.strip(),
        "value": None,
        "unit": None,
        "status": "pending",
    }


def _labeled_value(line: str, labels: tuple[str, ...]) -> str | None:
    lower = line.lower()
    for label in labels:
        prefix = f"{label}:"
        if lower.startswith(prefix):
            return line.split(":", 1)[1].strip() or None
        prefix_eq = f"{label} ="
        if lower.startswith(prefix_eq) or lower.startswith(f"{label}="):
            return line.split("=", 1)[1].strip() or None
    return None


def _strip_leading_label(line: str) -> str:
    if ":" in line:
        return line.split(":", 1)[1].strip() or line.strip()
    return line.strip()


def _normalize_visit_type(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "followup": "follow_up",
        "lab": "lab_test",
        "labs": "lab_test",
        "lab_report": "lab_test",
        "prescription": "consultation",
        "discharge": "consultation",
        "discharge_summary": "consultation",
        "voice_note": "consultation",
        "consult": "consultation",
    }
    cleaned = aliases.get(cleaned, cleaned)
    if cleaned in {"consultation", "follow_up", "lab_test", "imaging", "surgery", "vaccination", "emergency"}:
        return cleaned
    return None


def _usable_name(value: str) -> bool:
    cleaned = value.strip().lower()
    return len(cleaned) >= 3 and cleaned not in _GENERIC_NAMES


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "n/a"}:
        return None
    return text


def _as_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def parse_visit_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None
