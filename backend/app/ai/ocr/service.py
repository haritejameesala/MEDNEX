from __future__ import annotations

from pathlib import Path
from typing import Any


class PaddleOCRService:
    """PaddleOCR wrapper for HealthOS that returns plain extracted text."""

    def __init__(self, lang: str = "en") -> None:
        self.lang = lang
        self._ocr: Any | None = None

    def _load_ocr(self) -> Any:
        if self._ocr is None:
            try:
                from paddleocr import PaddleOCR
            except ImportError as exc:  # pragma: no cover - optional dependency
                raise RuntimeError("paddleocr is not installed. Install it with 'pip install paddleocr'.") from exc
            self._ocr = PaddleOCR(lang=self.lang)
        return self._ocr

    def extract_text(self, image_path: str | Path) -> str:
        ocr = self._load_ocr()
        result = ocr.predict(str(image_path))
        full_text: list[str] = []

        for page in result:
            texts = page.get("rec_texts") or []
            if not texts:
                continue
            full_text.extend(str(text) for text in texts)

        return "\n".join(full_text).strip()


def create_default_ocr_service() -> PaddleOCRService:
    return PaddleOCRService()
