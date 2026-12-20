
import pytest

from app.config import settings
from app.schemas.analysis import (
    MedicalQAInformationSource,
    MedicalQAOutput,
)
from app.schemas.knowledge import RetrievedPassage
from app.services import medical_qa
from app.services.medical_qa_cache import build_cache_key


PASSAGE = RetrievedPassage(
    text="Pneumonia is an infection that inflames the air sacs in one or both lungs.",
    source_id="pneumonia",
    title="Pneumonia",
    source_name="Medical Knowledge Base",
    source_url="https://example.com/pneumonia",
    chunk_index=0,
    distance=0.3,
)

@pytest.fixture(autouse=True)
def isolate_medical_qa_cache(monkeypatch):
    """Prevent Redis cache entries from leaking between tests."""
    monkeypatch.setattr(
        medical_qa,
        "get_cached_answer",
        lambda cache_key: None,
    )
    monkeypatch.setattr(
        medical_qa,
        "cache_answer",
        lambda cache_key, answer: None,
    )

class FakeStructuredLLM:
    def __init__(self, parent):
        self.parent = parent

    def invoke(self, messages):
        self.parent.calls += 1
        self.parent.messages = messages

        prompt = "\n".join(
            content for _, content in messages
        )

        assert "What is pneumonia?" in prompt
        assert PASSAGE.text in prompt
        assert PASSAGE.source_id in prompt

        return MedicalQAOutput(
            answer=(
                "Pneumonia is an infection affecting the lungs. "
                "[Source: pneumonia]"
            ),
            information_sources=[
                MedicalQAInformationSource.MEDICAL_KNOWLEDGE
            ],
            cited_source_ids=["pneumonia"],
            limitations=[],
        )


class FakeLLM:
    def __init__(self):
        self.messages = None
        self.calls = 0

    def with_structured_output(self, schema, method=None):
        assert schema is MedicalQAOutput
        assert method == "function_calling"
        return FakeStructuredLLM(self)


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
    assert isinstance(answer, MedicalQAOutput)
    assert "pneumonia" in answer.answer.lower()
    assert "[Source: pneumonia]" in answer.answer
    assert answer.cited_source_ids == ["pneumonia"]
    assert (
        MedicalQAInformationSource.MEDICAL_KNOWLEDGE
        in answer.information_sources
    )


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

    prompt = "\n".join(
        content for _, content in fake_llm.messages
    )

    assert answer is not None
    assert "No patient profile was provided." in prompt
    assert "No completed analysis report was found." in prompt


def test_medical_qa_does_not_call_llm_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "use_llm_medical_qa", False)
    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")

    def unexpected_call():
        pytest.fail(
            "LLM should not be called when Medical Q&A is disabled."
        )

    monkeypatch.setattr(medical_qa, "get_llm", unexpected_call)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None


def test_medical_qa_does_not_call_llm_without_verified_passages(
    monkeypatch,
):
    enable_medical_qa(monkeypatch)

    def unexpected_call():
        pytest.fail(
            "LLM should not be called without verified passages."
        )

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
        pytest.fail(
            "LLM should not be called without an API key."
        )

    monkeypatch.setattr(medical_qa, "get_llm", unexpected_call)

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None


def test_medical_qa_handles_openrouter_errors(monkeypatch):
    enable_medical_qa(monkeypatch)

    class BrokenStructuredLLM:
        def invoke(self, messages):
            raise RuntimeError("OpenRouter unavailable")

    class BrokenLLM:
        def with_structured_output(self, schema, method=None):
            return BrokenStructuredLLM()

    monkeypatch.setattr(
        medical_qa,
        "get_llm",
        lambda: BrokenLLM(),
    )

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is None


def test_medical_qa_returns_cached_answer_without_calling_llm(
    monkeypatch,
):
    enable_medical_qa(monkeypatch)

    fake_llm = FakeLLM()
    monkeypatch.setattr(medical_qa, "get_llm", lambda: fake_llm)

    cache = {}

    monkeypatch.setattr(
        medical_qa,
        "get_cached_answer",
        lambda key: cache.get(key),
    )
    monkeypatch.setattr(
        medical_qa,
        "cache_answer",
        lambda key, answer: cache.__setitem__(key, answer),
    )

    first_answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
        patient_context="Patient ID: patient_1",
    )

    second_answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
        patient_context="Patient ID: patient_1",
    )

    assert first_answer is not None
    assert second_answer == first_answer
    assert fake_llm.calls == 1


def test_medical_qa_cache_key_changes_with_patient_context():
    first_key = build_cache_key(
        question="What is pneumonia?",
        passages=[PASSAGE],
        patient_context="Patient ID: patient_1",
        report_context=None,
    )

    second_key = build_cache_key(
        question="What is pneumonia?",
        passages=[PASSAGE],
        patient_context="Patient ID: patient_2",
        report_context=None,
    )

    assert first_key != second_key


def test_medical_qa_continues_when_redis_is_unavailable(monkeypatch):
    enable_medical_qa(monkeypatch)

    fake_llm = FakeLLM()
    monkeypatch.setattr(medical_qa, "get_llm", lambda: fake_llm)

    monkeypatch.setattr(
        medical_qa,
        "get_cached_answer",
        lambda cache_key: None,
    )
    monkeypatch.setattr(
        medical_qa,
        "cache_answer",
        lambda cache_key, answer: None,
    )

    answer = medical_qa.generate_medical_answer(
        question="What is pneumonia?",
        passages=[PASSAGE],
    )

    assert answer is not None
    assert fake_llm.calls == 1
