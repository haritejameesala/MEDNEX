from __future__ import annotations

from typing import Optional

from groq import Groq

from app.config import settings


class LLMProvider:
    """
    Singleton wrapper around the Groq client.
    """

    _client: Optional[Groq] = None

    @classmethod
    def client(cls) -> Groq:
        if cls._client is None:
            if not settings.groq_api_key:
                raise RuntimeError(
                    "GROQ_API_KEY environment variable is not set."
                )

            cls._client = Groq(
                api_key=settings.groq_api_key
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

        response = client.chat.completions.create(
            model=model or settings.groq_model,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )

        return response.choices[0].message.content or ""