"""Visit intake extraction stays on-device unless INTAKE_USE_CLOUD_LLM is set."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.ai.extraction.service import extract_structured_json
from app.services.extraction import extract_entities


def test_extract_structured_json_does_not_call_groq_when_flag_false(monkeypatch):
    monkeypatch.setattr("app.ai.extraction.service.settings.intake_use_cloud_llm", False)
    monkeypatch.setattr("app.ai.extraction.service.settings.groq_api_key", "gsk_dummy_not_for_network")

    generate = MagicMock(return_value='{"diagnoses":[{"name":"ConditionY"}]}')
    monkeypatch.setattr("app.core.llm_provider.LLMProvider.generate", generate)

    result = extract_structured_json("Diagnosis: ConditionY. Medication: DrugX.")

    assert result is None
    generate.assert_not_called()


def test_extract_entities_does_not_construct_groq_when_flag_false(monkeypatch):
    monkeypatch.setattr("app.ai.extraction.service.settings.intake_use_cloud_llm", False)
    monkeypatch.setattr("app.ai.extraction.service.settings.groq_api_key", "gsk_dummy_not_for_network")

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("Groq client must not be constructed for local intake")

    monkeypatch.setattr("app.core.llm_provider.Groq", _forbidden)
    monkeypatch.setattr("app.core.llm_provider.LLMProvider._client", None)

    result = extract_entities("Diagnosis: ConditionY\nMedication: DrugX")
    assert any(item.get("name") == "ConditionY" for item in result["diagnoses"])
    assert any(item.get("name") == "DrugX" for item in result["medications"])


def test_extract_structured_json_calls_llm_only_when_flag_true(monkeypatch):
    monkeypatch.setattr("app.ai.extraction.service.settings.intake_use_cloud_llm", True)
    monkeypatch.setattr("app.ai.extraction.service.settings.groq_api_key", "gsk_dummy_not_for_network")

    generate = MagicMock(return_value='{"diagnoses":[{"name":"ConditionY"}]}')
    monkeypatch.setattr("app.core.llm_provider.LLMProvider.generate", generate)

    result = extract_structured_json("Diagnosis: ConditionY.")

    generate.assert_called_once()
    assert result == {"diagnoses": [{"name": "ConditionY"}]}
    prompt = generate.call_args.args[0] if generate.call_args.args else generate.call_args.kwargs.get("prompt")
    assert "ConditionY" in prompt
