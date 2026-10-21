from pathlib import Path

from app.ai.ocr.service import PaddleOCRService


def test_pdf_bytes_are_never_returned_as_extracted_text(tmp_path: Path) -> None:
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4\\n1 0 obj\\n<< /Type /Catalog >>\\nendobj\\n%%EOF")

    service = PaddleOCRService()
    extracted = service.extract_text(pdf)

    assert extracted == ""
    assert service.last_engine == "none"


def test_plain_text_file_is_extracted(tmp_path: Path) -> None:
    source = tmp_path / "report.txt"
    source.write_text("Hemoglobin: 13.2 g/dL. Patient report.", encoding="utf-8")

    service = PaddleOCRService()
    extracted = service.extract_text(source)

    assert "Hemoglobin: 13.2 g/dL" in extracted
    assert service.last_engine == "direct_text"


def test_missing_file_returns_empty_text(tmp_path: Path) -> None:
    service = PaddleOCRService()

    assert service.extract_text(tmp_path / "missing.pdf") == ""
    assert service.last_engine == "none"
