"""Prompt templates for structured medical JSON extraction from visit text."""

MEDICAL_JSON_PROMPT = """
You are an expert medical data extraction assistant.
Convert the provided clinical text (OCR from a visit document, or a voice transcript)
into structured JSON for a doctor's visit record.

Return ONLY valid JSON with no markdown, no commentary, and no extra text.

Instructions:
- Extract visit metadata and diagnostic entities from the text.
- Use the following schema exactly:
{{
  "document_type": "string | null",
  "visit_type": "consultation | follow_up | lab_test | imaging | surgery | vaccination | emergency | null",
  "patient_name": "string | null",
  "date": "string | null",
  "hospital_name": "string | null",
  "doctor_name": "string | null",
  "chief_complaint": "string | null",
  "diagnoses": [
    {{"name": "string", "severity": "string | null", "status": "string | null", "icd10": "string | null", "confidence": 0.0}}
  ],
  "medications": [
    {{"name": "string", "dosage": "string | null", "frequency": "string | null", "duration": "string | null", "confidence": 0.0}}
  ],
  "allergies": [
    {{"name": "string", "severity": "string | null", "reaction": "string | null", "confidence": 0.0}}
  ],
  "lab_results": [
    {{"test_name": "string", "value": "string | null", "unit": "string | null", "confidence": 0.0}}
  ],
  "notes": ["string"]
}}

Rules:
- If a field is not found, use null for scalar fields and empty arrays for list fields.
- Confidence values must be numeric between 0.0 and 1.0.
- Use the highest confidence you can justify from the text.
- Preserve medically meaningful content but avoid hallucinating.
- If multiple values appear, include all that are supported by the text.
- Normalize dates into ISO 8601 when possible, otherwise keep a readable string.
- For lab tests, include the test name and any value/unit if visible.
- Keep values concise and structured.
- Do not invent ICD-10 codes that are not present in the text.

TEXT:
{text}
"""

# Backward-compatible alias used by older OCR-only callers.
OCR_TO_MEDICAL_JSON_PROMPT = MEDICAL_JSON_PROMPT
