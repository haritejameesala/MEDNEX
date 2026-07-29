from app.ai.xray.service import ChestXrayAnalysisService


def test_build_finding_includes_display_fields() -> None:
    service = ChestXrayAnalysisService()

    finding = service._build_finding(index=0, probability=0.82)

    assert finding["finding_name"] == "class_0"
    assert finding["label"] == "class 0"
    assert finding["finding"] == "class 0"
    assert finding["confidence"] == 0.82
