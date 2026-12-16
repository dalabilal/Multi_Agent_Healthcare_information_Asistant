
from types import SimpleNamespace

import pytest

from app.agents import report_agent
from app.agents.report_agent import (
    build_final_report,
    run_report_agent,
)
from app.services import llm_polisher
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    DocumentResult,
    EvidenceItem,
    ExtractedField,
    DrugInteraction,
    PatientProfile,
    XRayLabelScore,
    XRayResult,
)


def create_sample_inputs():
    patient = PatientProfile(
        patient_id="patient-001",
        age=45,
        sex="Female",
        medical_conditions=["Asthma"],
        medications=["Medication A"],
        allergies=["Penicillin"],
    )

    xray = XRayResult(
        image_id="xray-001",
        model_name="DenseNet121",
        labels=[
            XRayLabelScore(
                label="Pneumonia",
                score=0.75,
            )
        ],
        predicted_label="Pneumonia",
        limitations=["AI predictions require clinical review."],
    )

    document = DocumentResult(
        document_id="doc-001",
        filename="medical_report.pdf",
        extracted_text="Hemoglobin: 13.5 g/dL",
        medications=[
            ExtractedField(
                value="Medication A",
                source_page=1,
            )
        ],
        uncertain_fields=["Medication dosage"],
    )

    evidence = EvidenceItem(
        claim="Sample medical claim",
        explanation="Sample explanation",
        is_supported=True,
    )

    interaction = DrugInteraction(
        drug_a="Medication A",
        drug_b="Medication B",
        interaction_found=False,
        evaluation_status="evaluated",
    )

    agent_status = AgentOutput(
        agent_name="xray_agent",
        status=AgentStatus.COMPLETED,
    )

    return patient, xray, document, evidence, interaction, agent_status


def test_build_final_report_with_all_inputs():
    patient, xray, document, evidence, interaction, agent_status = (
        create_sample_inputs()
    )

    report = build_final_report(
        patient_profile=patient,
        xray_results=[xray],
        document_findings=[document],
        medical_evidence=[evidence],
        drug_interactions=[interaction],
        agent_statuses=[agent_status],
    )

    assert report.patient_id == "patient-001"
    assert "Patient ID: patient-001" in report.patient_summary
    assert "Age: 45" in report.patient_summary

    assert len(report.xray_results) == 1
    assert len(report.document_findings) == 1
    assert len(report.medical_evidence) == 1
    assert len(report.drug_interactions) == 1
    assert len(report.agent_statuses) == 1

    assert (
        "AI predictions require clinical review."
        in report.limitations
    )
    assert any(
        "Medication dosage" in item
        for item in report.limitations
    )

    assert "not a medical diagnosis" in report.disclaimer


def test_build_final_report_without_patient():
    report = build_final_report()

    assert report.patient_id is None
    assert report.patient_summary == "No patient profile was provided."
    assert report.xray_results == []
    assert report.document_findings == []
    assert report.limitations == []


def test_run_report_agent_returns_completed_output():
    patient, xray, document, evidence, interaction, agent_status = (
        create_sample_inputs()
    )

    output = run_report_agent(
        patient_profile=patient,
        xray_results=[xray],
        document_findings=[document],
        medical_evidence=[evidence],
        drug_interactions=[interaction],
        agent_statuses=[agent_status],
    )

    assert output.agent_name == "report_agent"
    assert output.status == AgentStatus.COMPLETED
    assert output.result is not None
    assert output.result["patient_id"] == "patient-001"
    assert len(output.result["xray_results"]) == 1


def test_run_report_agent_without_inputs():
    output = run_report_agent()

    assert output.agent_name == "report_agent"
    assert output.status == AgentStatus.COMPLETED
    assert output.result["xray_results"] == []
    assert output.result["document_findings"] == []
    assert output.error is None


# OpenRouter integration tests


def test_openrouter_polishes_patient_summary(monkeypatch):
    """The report agent should use the polished summary when available."""

    patient, *_ = create_sample_inputs()

    polished_text = (
        "Patient 001 is 45 years old and has a history of asthma."
    )

    class FakeLLM:
        def invoke(self, messages):
            return SimpleNamespace(content=polished_text)

    monkeypatch.setattr(
        llm_polisher.settings,
        "use_llm_polishing",
        True,
    )
    monkeypatch.setattr(
        llm_polisher.settings,
        "openrouter_api_key",
        "test-api-key",
    )
    monkeypatch.setattr(
        llm_polisher,
        "get_llm",
        lambda: FakeLLM(),
    )

    output = run_report_agent(patient_profile=patient)

    assert output.status == AgentStatus.COMPLETED
    assert output.result["patient_summary"] == polished_text


def test_openrouter_failure_preserves_original_summary(monkeypatch):
    """The report should still succeed if OpenRouter is unavailable."""

    patient, *_ = create_sample_inputs()

    def failing_get_llm():
        raise RuntimeError("Simulated OpenRouter failure")

    monkeypatch.setattr(
        llm_polisher.settings,
        "use_llm_polishing",
        True,
    )
    monkeypatch.setattr(
        llm_polisher.settings,
        "openrouter_api_key",
        "test-api-key",
    )
    monkeypatch.setattr(
        llm_polisher,
        "get_llm",
        failing_get_llm,
    )

    output = run_report_agent(patient_profile=patient)

    assert output.status == AgentStatus.COMPLETED
    assert (
        output.result["patient_summary"]
        == report_agent.build_patient_summary(patient)
    )


def test_openrouter_is_not_called_when_disabled(monkeypatch):
    """The LLM should not be initialized when polishing is disabled."""

    def unexpected_llm_call():
        pytest.fail("OpenRouter should not be called when disabled")

    monkeypatch.setattr(
        llm_polisher.settings,
        "use_llm_polishing",
        False,
    )
    monkeypatch.setattr(
        llm_polisher,
        "get_llm",
        unexpected_llm_call,
    )

    output = run_report_agent()

    assert output.status == AgentStatus.COMPLETED
    assert output.result["patient_summary"] == (
        "No patient profile was provided."
    )
