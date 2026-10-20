"""Structured medical extraction (LLM JSON + shared by visit intake)."""

from app.ai.extraction.prompt import MEDICAL_JSON_PROMPT, OCR_TO_MEDICAL_JSON_PROMPT
from app.ai.extraction.service import extract_structured_json

__all__ = [
    "MEDICAL_JSON_PROMPT",
    "OCR_TO_MEDICAL_JSON_PROMPT",
    "extract_structured_json",
]
