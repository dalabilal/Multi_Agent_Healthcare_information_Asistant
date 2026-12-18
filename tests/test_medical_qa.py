from types import SimpleNamespace

import pytest

from app.config import settings
from app.schemas.knowledge import RetrievedPassage
from app.services import medical_qa


PASSAGE = RetrievedPassage(
    text="Pneumonia is an infection that inflames the air sacs in one or both lungs.",
    source_id="pneumonia",
    title="Pneumonia",
    source_name="Medical Knowledge Base",
    source_url="https://example.com/pneumonia",
    chunk_index=0,
    distance=0.3,
)


class FakeLLM:
    def __init__(self):
        self.messages = None

    def invoke(self, messages):
        self.messages = messages
        prompt = str(messages)

        assert "What is pneumonia?" in prompt
        assert PASSAGE.text in prompt
        assert PASSAGE.source_id in prompt

        return SimpleNamespace(
            content="Pneumonia is an infection affecting the lungs. [Source: pneumonia]"
        )


def enable_medical_qa(monkeypatch):
    monkeypatch.setattr(settings, "use_llm_medical_qa", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")


def test_medical_qa_generates_answer_from_verified_passages(monkeypatch):
    enable_medical_qa(monkeypatch)
    fake_llm = FakeLLM()
    monkeypatch.setattr(medical_qa, "get_llm", lambda: fake_llm)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is not None
    assert "pneumonia" in answer.lower()
    assert "[Source: pneumonia]" in answer


def test_medical_qa_passes_patient_and_report_context_to_llm(monkeypatch):
    enable_medical_qa(monkeypatch)
    fake_llm = FakeLLM()
    monkeypatch.setattr(medical_qa, "get_llm", lambda: fake_llm)

    patient_context = (
        "Patient ID: patient_1\n"
        "Age: 60\n"
        "Current medications: Aspirin"
    )
    report_context = (
        "Report ID: report_latest\n"
        "X-ray model results: Pneumonia score 0.4"
    )

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
        patient_context=patient_context,
        report_context=report_context,
    )

    prompt = "\n".join(
        content for _, content in fake_llm.messages
    )

    assert answer is not None
    assert patient_context in prompt
    assert report_context in prompt
    assert PASSAGE.text in prompt
    assert "ONLY source of medical knowledge" in prompt


def test_medical_qa_uses_general_context_when_patient_is_not_provided(
    monkeypatch,
):
    enable_medical_qa(monkeypatch)
    fake_llm = FakeLLM()
    monkeypatch.setattr(medical_qa, "get_llm", lambda: fake_llm)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    prompt = str(fake_llm.messages)

    assert answer is not None
    assert "No patient profile was provided." in prompt
    assert "No completed analysis report was found." in prompt


def test_medical_qa_does_not_call_llm_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "use_llm_medical_qa", False)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")

    def unexpected_call():
        pytest.fail("LLM should not be called when Medical Q&A is disabled.")

    monkeypatch.setattr(medical_qa, "get_llm", unexpected_call)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None


def test_medical_qa_does_not_call_llm_without_verified_passages(monkeypatch):
    enable_medical_qa(monkeypatch)

    def unexpected_call():
        pytest.fail("LLM should not be called without verified passages.")

    monkeypatch.setattr(medical_qa, "get_llm", unexpected_call)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[],
    )

    assert answer is None


def test_medical_qa_skips_when_openrouter_key_is_missing(monkeypatch):
    monkeypatch.setattr(settings, "use_llm_medical_qa", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "")

    def unexpected_call():
        pytest.fail("LLM should not be called without an API key.")

    monkeypatch.setattr(medical_qa, "get_llm", unexpected_call)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None


def test_medical_qa_handles_openrouter_errors(monkeypatch):
    enable_medical_qa(monkeypatch)

    class BrokenLLM:
        def invoke(self, messages):
            raise RuntimeError("OpenRouter unavailable")

    monkeypatch.setattr(medical_qa, "get_llm", lambda: BrokenLLM())

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None
