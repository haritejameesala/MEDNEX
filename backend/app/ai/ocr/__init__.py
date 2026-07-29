"""OCR integrations for HealthOS."""

from app.ai.ocr.service import PaddleOCRService, create_default_ocr_service

__all__ = ["PaddleOCRService", "create_default_ocr_service"]
