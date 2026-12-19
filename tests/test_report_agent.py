
from types import SimpleNamespace

import pytest

from app.agents import report_agent
from app.agents.report_agent import (
    build_final_report,
    build_report_summary_context,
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


def disable_llm(monkeypatch):
    """Prevent external LLM calls during report agent tests."""
    monkeypatch.setattr(
        report_agent,
        "polish_patient_summary",
        lambda summary: None,
    )
    monkeypatch.setattr(
        report_agent,
        "generate_report_summary",
        lambda context: None,
    )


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
    assert report.report_summary == ""
    assert report.xray_results == []
    assert report.document_findings == []
    assert report.limitations == []


def test_run_report_agent_returns_completed_output(monkeypatch):
    patient, xray, document, evidence, interaction, agent_status = (
        create_sample_inputs()
    )

    disable_llm(monkeypatch)

    monkeypatch.setattr(
        report_agent,
        "generate_report_summary",
        lambda context: "Generated report overview.",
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
    assert output.result["report_summary"] == "Generated report overview."


def test_run_report_agent_without_inputs(monkeypatch):
    disable_llm(monkeypatch)

    output = run_report_agent()

    assert output.agent_name == "report_agent"
    assert output.status == AgentStatus.COMPLETED
    assert output.result["xray_results"] == []
    assert output.result["document_findings"] == []
    assert output.result["report_summary"] == (
        "No patient profile was provided."
    )
    assert output.error is None


# OpenRouter integration tests


def test_openrouter_polishes_patient_summary(monkeypatch):
    """The report agent should use the polished summary when available."""

    patient, *_ = create_sample_inputs()

    polished_text = (
        "Patient 001 is 45 years old and has a history of asthma."
    )

    monkeypatch.setattr(
        report_agent,
        "polish_patient_summary",
        lambda summary: polished_text,
    )
    monkeypatch.setattr(
        report_agent,
        "generate_report_summary",
        lambda context: None,
    )

    output = run_report_agent(patient_profile=patient)

    assert output.status == AgentStatus.COMPLETED
    assert output.result["patient_summary"] == polished_text
    assert output.result["report_summary"] == polished_text


def test_openrouter_failure_preserves_original_summary(monkeypatch):
    """The report should still succeed if OpenRouter is unavailable."""

    patient, *_ = create_sample_inputs()

    disable_llm(monkeypatch)

    output = run_report_agent(patient_profile=patient)

    original_summary = report_agent.build_patient_summary(patient)

    assert output.status == AgentStatus.COMPLETED
    assert output.result["patient_summary"] == original_summary
    assert output.result["report_summary"] == original_summary


def test_openrouter_is_not_called_when_disabled(monkeypatch):
    """The LLM should not be called when polishing is disabled."""

    def unexpected_llm_call(*args, **kwargs):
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
    assert output.result["report_summary"] == (
        "No patient profile was provided."
    )


def test_report_summary_is_generated_from_report_context(monkeypatch):
    """The generated overview should be stored in the final report."""

    patient, xray, document, evidence, interaction, agent_status = (
        create_sample_inputs()
    )

    captured_context = {}

    def fake_generate_summary(context):
        captured_context["value"] = context
        return "The report contains patient and imaging information."

    monkeypatch.setattr(
        report_agent,
        "polish_patient_summary",
        lambda summary: None,
    )
    monkeypatch.setattr(
        report_agent,
        "generate_report_summary",
        fake_generate_summary,
    )

    output = run_report_agent(
        patient_profile=patient,
        xray_results=[xray],
        document_findings=[document],
        medical_evidence=[evidence],
        drug_interactions=[interaction],
        agent_statuses=[agent_status],
    )

    assert output.status == AgentStatus.COMPLETED
    assert "patient-001" in captured_context["value"]
    assert "Pneumonia" in captured_context["value"]
    assert "Medication dosage" in captured_context["value"]
    assert (
        output.result["report_summary"]
        == "The report contains patient and imaging information."
    )


def test_report_context_excludes_full_extracted_document_text():
    """Large document text should not be sent to the summary LLM."""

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

    context = build_report_summary_context(report)

    assert "Hemoglobin: 13.5 g/dL" not in context
    assert "medical_report.pdf" in context
    assert "Pneumonia" in context


def test_report_context_does_not_modify_original_report():
    """Preparing LLM context must not modify original report data."""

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

    original_labels = [
        item.model_dump(mode="json")
        for item in report.xray_results[0].labels
    ]
    original_text = report.document_findings[0].extracted_text
    original_agent_result = report.agent_statuses[0].result

    build_report_summary_context(report)

    assert [
        item.model_dump(mode="json")
        for item in report.xray_results[0].labels
    ] == original_labels

    assert report.document_findings[0].extracted_text == original_text
    assert report.agent_statuses[0].result == original_agent_result


def test_failed_agent_status_is_preserved_in_report(monkeypatch):
    """A failed agent must remain failed in the final report."""

    disable_llm(monkeypatch)

    failed_agent = AgentOutput(
        agent_name="document_agent",
        status=AgentStatus.FAILED,
        error="Document extraction failed.",
        execution_time_seconds=1.25,
    )

    output = run_report_agent(
        agent_statuses=[failed_agent],
    )

    assert output.status == AgentStatus.COMPLETED

    agent_statuses = output.result["agent_statuses"]

    assert len(agent_statuses) == 1
    assert agent_statuses[0]["agent_name"] == "document_agent"
    assert agent_statuses[0]["status"] == "failed"
    assert agent_statuses[0]["error"] == "Document extraction failed."
    assert agent_statuses[0]["execution_time_seconds"] == 1.25


def test_skipped_agent_status_is_preserved_in_report(monkeypatch):
    """A skipped agent must remain skipped in the final report."""

    disable_llm(monkeypatch)

    skipped_agent = AgentOutput(
        agent_name="medical_knowledge_agent",
        status=AgentStatus.SKIPPED,
        result={
            "reason": "No medical question was provided."
        },
    )

    output = run_report_agent(
        agent_statuses=[skipped_agent],
    )

    assert output.status == AgentStatus.COMPLETED

    agent_statuses = output.result["agent_statuses"]

    assert len(agent_statuses) == 1
    assert agent_statuses[0]["agent_name"] == "medical_knowledge_agent"
    assert agent_statuses[0]["status"] == "skipped"
    assert agent_statuses[0]["result"]["reason"] == (
        "No medical question was provided."
    )
