"""LLM JSON extraction for visit intake. No API routes; never logs source text."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.ai.extraction.prompt import MEDICAL_JSON_PROMPT
from app.config import settings

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_structured_json(text: str) -> dict[str, Any] | None:
    """Return parsed medical JSON, or None if cloud intake is off or the LLM fails.

    Visit intake stays on-device unless ``settings.intake_use_cloud_llm`` is true.
    Source text is PHI and must never be written to logs.
    """
    if not text.strip():
        return None
    if not getattr(settings, "intake_use_cloud_llm", False):
        return None
    if not getattr(settings, "groq_api_key", ""):
        return None

    try:
        from app.core.llm_provider import LLMProvider

        raw = LLMProvider.generate(
            MEDICAL_JSON_PROMPT.format(text=text),
            temperature=0.1,
            max_tokens=2048,
        )
    except Exception:
        logger.info("LLM extraction unavailable; using rule-based fallback")
        return None

    parsed = _parse_json_object(raw)
    if parsed is None:
        logger.info("LLM extraction returned unusable JSON; using rule-based fallback")
    return parsed


def _parse_json_object(raw: str | None) -> dict[str, Any] | None:
    if not raw or not raw.strip():
        return None
    candidate = _FENCE_RE.sub("", raw.strip())
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            payload = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            return None
    if not isinstance(payload, dict):
        return None
    return payload
