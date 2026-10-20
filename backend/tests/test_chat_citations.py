from types import SimpleNamespace

from app.ai.chat.service import ChatService


def test_build_citations_includes_patient_and_record_sources() -> None:
    service = ChatService()
    context = {
        "patient": SimpleNamespace(full_name="Jane Doe", date_of_birth="1990-01-01"),
        "medications": [SimpleNamespace(name="Aspirin")],
        "conditions": [SimpleNamespace(name="Hypertension")],
    }

    citations = service._build_citations(context=context)

    assert any(citation["label"] == "Patient" for citation in citations)
    assert any(citation["label"] == "Medication" for citation in citations)
    assert any(citation["label"] == "Condition" for citation in citations)
