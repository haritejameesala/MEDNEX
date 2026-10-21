from __future__ import annotations

import logging
from typing import Optional

from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)


class LLMProvider:
    """Singleton wrapper around the Groq client."""

    _client: Optional[Groq] = None

    @classmethod
    def client(cls) -> Groq:
        if cls._client is None:
            api_key = (settings.groq_api_key or "").strip()
            if not api_key:
                raise RuntimeError("GROQ_API_KEY environment variable is not set.")
            cls._client = Groq(
                api_key=api_key,
                timeout=45.0,
                max_retries=2,
            )
        return cls._client

    @classmethod
    def generate(
        cls,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.1,
        max_tokens: int = 1024,
    ) -> str:
        client = cls.client()
        selected_model = (model or settings.groq_model or "").strip()
        if not selected_model:
            raise RuntimeError("GROQ_MODEL is not configured.")

        try:
            response = client.chat.completions.create(
                model=selected_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except Exception as exc:
            # Never log prompts, clinical records, or credentials.
            logger.warning(
                "Groq completion failed model=%s error_type=%s status_code=%s",
                selected_model,
                type(exc).__name__,
                getattr(exc, "status_code", None),
            )
            raise

        if not response.choices:
            raise RuntimeError("Groq returned no completion choices.")
        return response.choices[0].message.content or ""
