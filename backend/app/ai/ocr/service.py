from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class PaddleOCRService:
    """Document text extraction & OCR wrapper for MEDNEX.
    
    Supports plain text files, PDF documents (via PyMuPDF/pypdf), and images
    (via EasyOCR / PaddleOCR). Gracefully falls back if an optional OCR engine
    is missing so document uploads never crash.
    """

    def __init__(self, lang: str = "en") -> None:
        self.lang = lang
        self._ocr: Any | None = None
        self._easyocr_reader: Any | None = None
        self.last_engine: str = "ocr"

    def _load_easyocr(self) -> Any:
        if self._easyocr_reader is None:
            try:
                import easyocr
                self._easyocr_reader = easyocr.Reader([self.lang], gpu=False)
            except Exception as exc:
                logger.debug("EasyOCR initialization failed: %s", exc)
                return None
        return self._easyocr_reader

    def _load_paddleocr(self) -> Any:
        if self._ocr is None:
            try:
                import os
                os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")
                from paddleocr import PaddleOCR
                self._ocr = PaddleOCR(lang=self.lang)
            except Exception as exc:
                logger.debug("PaddleOCR initialization failed: %s", exc)
                return None
        return self._ocr

    def extract_text(self, file_path: str | Path) -> str:
        """Extract plain text from a stored document (text, PDF, or image)."""
        path = Path(file_path)
        if not path.exists():
            logger.warning("File does not exist for text extraction: %s", file_path)
            return ""

        suffix = path.suffix.lower()

        # 1. Plain text documents (.txt, .csv, .md, .json, .log)
        if suffix in {".txt", ".text", ".csv", ".tsv", ".md", ".json", ".log"}:
            try:
                self.last_engine = "direct_text"
                return path.read_text(encoding="utf-8", errors="replace").strip()
            except Exception as exc:
                logger.warning("Failed to read text file %s: %s", path, exc)
                try:
                    return path.read_text(encoding="latin-1", errors="replace").strip()
                except Exception:
                    return ""

        # 2. PDF documents (.pdf)
        if suffix == ".pdf":
            # Primary: PyMuPDF (fitz)
            try:
                import fitz
                doc = fitz.open(str(path))
                pages_text: list[str] = []
                for page in doc:
                    text = page.get_text()
                    if text and text.strip():
                        pages_text.append(text.strip())
                doc.close()
                if pages_text:
                    self.last_engine = "pymupdf"
                    return "\n\n".join(pages_text).strip()
            except Exception as exc:
                logger.debug("PyMuPDF PDF text extraction failed for %s: %s", path, exc)

            # Secondary: pypdf
            try:
                from pypdf import PdfReader
                reader = PdfReader(str(path))
                pages_text = [
                    page.extract_text()
                    for page in reader.pages
                    if page.extract_text() and page.extract_text().strip()
                ]
                if pages_text:
                    self.last_engine = "pypdf"
                    return "\n\n".join(pages_text).strip()
            except Exception as exc:
                logger.debug("pypdf extraction failed for %s: %s", path, exc)

        # 3. Image OCR or scanned document fallback
        # Try EasyOCR first
        easyocr_reader = self._load_easyocr()
        if easyocr_reader is not None:
            try:
                results = easyocr_reader.readtext(str(path), detail=0)
                if results:
                    self.last_engine = "easyocr"
                    return "\n".join(str(r) for r in results).strip()
            except Exception as exc:
                logger.debug("EasyOCR text extraction failed for %s: %s", path, exc)

        # Try PaddleOCR second
        paddle_ocr = self._load_paddleocr()
        if paddle_ocr is not None:
            try:
                result = paddle_ocr.predict(str(path))
                full_text: list[str] = []
                for page in result:
                    texts = page.get("rec_texts") or []
                    full_text.extend(str(text) for text in texts if text)
                if full_text:
                    self.last_engine = "paddleocr"
                    return "\n".join(full_text).strip()
            except Exception as exc:
                logger.debug("PaddleOCR text extraction failed for %s: %s", path, exc)

        # If it was a text file with unrecognized extension, attempt utf-8 decode
        try:
            raw_bytes = path.read_bytes()
            if b"\x00" not in raw_bytes[:1024]:
                self.last_engine = "direct_text"
                return raw_bytes.decode("utf-8", errors="replace").strip()
        except Exception:
            pass

        self.last_engine = "none"
        return ""


def create_default_ocr_service() -> PaddleOCRService:
    return PaddleOCRService()
