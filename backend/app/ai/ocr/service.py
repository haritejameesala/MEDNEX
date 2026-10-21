from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {".txt", ".text", ".csv", ".tsv", ".md", ".json", ".log"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


class PaddleOCRService:
    """Extract text from text files, digital/scanned PDFs, and images.

    PDF bytes are never decoded as plain text. For scanned PDFs, pages are
    rendered to images with PyMuPDF before OCR is attempted.
    """

    def __init__(self, lang: str = "en") -> None:
        self.lang = lang
        self._ocr: Any | None = None
        self._easyocr_reader: Any | None = None
        self.last_engine = "none"

    def _load_easyocr(self) -> Any | None:
        if self._easyocr_reader is None:
            try:
                import easyocr
                self._easyocr_reader = easyocr.Reader([self.lang], gpu=False)
            except Exception as exc:
                logger.info("EasyOCR is unavailable (%s)", type(exc).__name__)
                return None
        return self._easyocr_reader

    def _load_paddleocr(self) -> Any | None:
        if self._ocr is None:
            try:
                import os
                os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")
                from paddleocr import PaddleOCR
                self._ocr = PaddleOCR(lang=self.lang)
            except Exception as exc:
                logger.info("PaddleOCR is unavailable (%s)", type(exc).__name__)
                return None
        return self._ocr

    @staticmethod
    def _useful_text(text: str | None) -> bool:
        if not text or not text.strip():
            return False
        sample = text.strip()[:5000].lower()
        pdf_markers = ("%pdf-", "endobj", "endstream", "/basefont", "/subtype /type")
        return not (sum(marker in sample for marker in pdf_markers) >= 2)

    def _ocr_image(self, image: Any) -> str:
        if hasattr(image, "convert"):
            try:
                import numpy as np
                image = np.asarray(image.convert("RGB"))
            except Exception:
                pass

        reader = self._load_easyocr()
        if reader is not None:
            try:
                results = reader.readtext(image, detail=0, paragraph=True)
                text = "\n".join(str(item) for item in results if str(item).strip()).strip()
                if self._useful_text(text):
                    self.last_engine = "easyocr"
                    return text
            except Exception as exc:
                logger.debug("EasyOCR failed (%s)", type(exc).__name__)

        paddle = self._load_paddleocr()
        if paddle is not None:
            try:
                # PaddleOCR versions expose either predict() or the older ocr().
                if hasattr(paddle, "predict"):
                    result = paddle.predict(image)
                    texts: list[str] = []
                    for page in result or []:
                        if isinstance(page, dict):
                            texts.extend(str(t) for t in page.get("rec_texts", []) if t)
                        else:
                            texts.extend(self._paddle_legacy_texts(page))
                else:
                    result = paddle.ocr(image, cls=True)
                    texts = self._paddle_legacy_texts(result)
                text = "\n".join(texts).strip()
                if self._useful_text(text):
                    self.last_engine = "paddleocr"
                    return text
            except Exception as exc:
                logger.debug("PaddleOCR failed (%s)", type(exc).__name__)
        return ""

    @staticmethod
    def _paddle_legacy_texts(result: Any) -> list[str]:
        texts: list[str] = []
        if not isinstance(result, (list, tuple)):
            return texts
        for line in result:
            if isinstance(line, (list, tuple)):
                for item in line:
                    if isinstance(item, (list, tuple)) and len(item) >= 2:
                        candidate = item[1]
                        if isinstance(candidate, (list, tuple)) and candidate:
                            candidate = candidate[0]
                        if isinstance(candidate, str) and candidate.strip():
                            texts.append(candidate.strip())
        return texts

    def _extract_pdf(self, path: Path) -> str:
        # Embedded text first; render pages for OCR only if needed.
        try:
            import fitz
            with fitz.open(str(path)) as pdf:
                page_texts = [page.get_text("text").strip() for page in pdf]
                text = "\n\n".join(t for t in page_texts if t)
                if self._useful_text(text):
                    self.last_engine = "pymupdf"
                    return text.strip()

                ocr_texts: list[str] = []
                for page in pdf:
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    # PIL is optional; EasyOCR accepts a numpy array.
                    try:
                        from PIL import Image
                        import io
                        image = Image.open(io.BytesIO(pix.tobytes("png")))
                    except Exception:
                        try:
                            import numpy as np
                            image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
                                pix.height, pix.width, pix.n
                            )
                        except Exception:
                            continue
                    page_text = self._ocr_image(image)
                    if page_text:
                        ocr_texts.append(page_text)
                combined = "\n\n".join(ocr_texts).strip()
                if self._useful_text(combined):
                    # Preserve the OCR engine label set by _ocr_image.
                    if self.last_engine not in {"easyocr", "paddleocr"}:
                        self.last_engine = "pdf_ocr"
                    return combined
        except Exception as exc:
            logger.info("PyMuPDF PDF extraction/rendering unavailable (%s)", type(exc).__name__)

        # Secondary digital-text parser. Do not use pypdf for OCR; scanned pages
        # have no text layer and are handled by the rendered-page path above.
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            page_texts = []
            for page in reader.pages:
                page_text = page.extract_text() or ""
                if page_text.strip():
                    page_texts.append(page_text.strip())
            text = "\n\n".join(page_texts).strip()
            if self._useful_text(text):
                self.last_engine = "pypdf"
                return text
        except Exception as exc:
            logger.info("pypdf extraction unavailable (%s)", type(exc).__name__)
        return ""

    def extract_text(self, file_path: str | Path) -> str:
        path = Path(file_path)
        self.last_engine = "none"
        if not path.is_file():
            logger.warning("Document file not found for extraction")
            return ""

        suffix = path.suffix.lower()
        if suffix in TEXT_EXTENSIONS:
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
                if self._useful_text(text):
                    self.last_engine = "direct_text"
                    return text
            except OSError as exc:
                logger.warning("Text file read failed (%s)", type(exc).__name__)
            return ""

        if suffix == ".pdf":
            return self._extract_pdf(path)

        if suffix in IMAGE_EXTENSIONS:
            return self._ocr_image(str(path))

        # Unknown extensions may be text, but only accept a clean UTF-8 decode.
        # Never run this fallback for PDFs or images (binary content).
        try:
            raw = path.read_bytes()
            if b"\x00" not in raw[:4096]:
                text = raw.decode("utf-8").strip()
                if self._useful_text(text):
                    self.last_engine = "direct_text"
                    return text
        except (OSError, UnicodeDecodeError):
            pass
        return ""


def create_default_ocr_service() -> PaddleOCRService:
    return PaddleOCRService()
