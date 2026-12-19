
import json
import time
from uuid import uuid4

from app.services.llm_polisher import (
    generate_report_summary,
    polish_patient_summary,
)
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    DocumentResult,
    DrugInteraction,
    EvidenceItem,
    FinalReport,
    PatientProfile,
    XRayResult,
)


DISCLAIMER = (
    "This output is for research and educational decision support only. "
    "It is not a medical diagnosis or a substitute for professional care."
)


def build_patient_summary(
    patient: PatientProfile | None,
) -> str:
    """Build a factual patient summary from the supplied profile."""

    if patient is None:
        return "No patient profile was provided."

    details = [f"Patient ID: {patient.patient_id}"]

    if patient.age is not None:
        details.append(f"Age: {patient.age}")

    if patient.sex:
        details.append(f"Sex: {patient.sex}")

    if patient.medical_conditions:
        details.append(
            "Medical conditions: "
            + ", ".join(patient.medical_conditions)
        )

    if patient.medications:
        details.append(
            "Current medications: "
            + ", ".join(patient.medications)
        )

    if patient.allergies:
        details.append("Allergies: " + ", ".join(patient.allergies))

    if patient.medical_history:
        details.append(
            "Medical history: "
            + ", ".join(patient.medical_history)
        )

    if patient.lab_results:
        lab_names = [
            f"{lab.name}: {lab.value}"
            + (f" {lab.unit}" if lab.unit else "")
            for lab in patient.lab_results
        ]
        details.append("Patient lab results: " + "; ".join(lab_names))

    return "\n".join(details)


def collect_report_limitations(
    xray_results: list[XRayResult],
    document_findings: list[DocumentResult],
) -> list[str]:
    """Collect limitations and uncertainty notes from source results."""

    limitations = []

    for xray in xray_results:
        limitations.extend(xray.limitations)

    for document in document_findings:
        if document.uncertain_fields:
            limitations.append(
                f"Document {document.filename} contains uncertain fields: "
                + ", ".join(document.uncertain_fields)
            )

    return list(dict.fromkeys(limitations))


def build_final_report(
    patient_profile: PatientProfile | None = None,
    xray_results: list[XRayResult] | None = None,
    document_findings: list[DocumentResult] | None = None,
    medical_evidence: list[EvidenceItem] | None = None,
    drug_interactions: list[DrugInteraction] | None = None,
    agent_statuses: list[AgentOutput] | None = None,
    report_id: str | None = None,
) -> FinalReport:
    """Build a structured report using only supplied information."""

    xray_results = xray_results or []
    document_findings = document_findings or []
    medical_evidence = medical_evidence or []
    drug_interactions = drug_interactions or []
    agent_statuses = agent_statuses or []

    return FinalReport(
        report_id=report_id or str(uuid4()),
        patient_id=(
            patient_profile.patient_id
            if patient_profile is not None
            else None
        ),
        patient_summary=build_patient_summary(patient_profile),
        xray_results=xray_results,
        document_findings=document_findings,
        medical_evidence=medical_evidence,
        drug_interactions=drug_interactions,
        agent_statuses=agent_statuses,
        limitations=collect_report_limitations(
            xray_results,
            document_findings,
        ),
        disclaimer=DISCLAIMER,
    )


def build_report_summary_context(report: FinalReport) -> str:
    """
    Prepare concise, relevant report data for the LLM.

    Large extracted document text and nested agent results are excluded.
    Original report data remains unchanged.
    """

    xray_data = []

    for xray in report.xray_results:
        data = xray.model_dump(mode="json")

        labels = data.get("labels", [])
        if labels:
            data["labels"] = sorted(
                labels,
                key=lambda item: item.get("score", 0),
                reverse=True,
            )[:10]

        xray_data.append(data)

    document_data = []

    for document in report.document_findings:
        data = document.model_dump(mode="json")
        data.pop("extracted_text", None)
        data.pop("pages", None)
        document_data.append(data)

    agent_data = []

    for agent in report.agent_statuses:
        data = agent.model_dump(mode="json")
        data.pop("result", None)
        agent_data.append(data)

    context = {
        "patient_summary": report.patient_summary,
        "xray_results": xray_data,
        "document_findings": document_data,
        "drug_interactions": [
            item.model_dump(mode="json")
            for item in report.drug_interactions
        ],
        "medical_evidence": [
            item.model_dump(mode="json")
            for item in report.medical_evidence
        ],
        "agent_statuses": agent_data,
        "limitations": report.limitations,
    }

    return json.dumps(context, ensure_ascii=False, indent=2)


def run_report_agent(
    patient_profile: PatientProfile | None = None,
    xray_results: list[XRayResult] | None = None,
    document_findings: list[DocumentResult] | None = None,
    medical_evidence: list[EvidenceItem] | None = None,
    drug_interactions: list[DrugInteraction] | None = None,
    agent_statuses: list[AgentOutput] | None = None,
) -> AgentOutput:
    """Generate a final report with optional LLM summaries."""

    start_time = time.perf_counter()

    try:
        report = build_final_report(
            patient_profile=patient_profile,
            xray_results=xray_results,
            document_findings=document_findings,
            medical_evidence=medical_evidence,
            drug_interactions=drug_interactions,
            agent_statuses=agent_statuses,
        )

        # Polish the existing patient summary.
        polished_summary = polish_patient_summary(
            report.patient_summary
        )

        if polished_summary:
            report.patient_summary = polished_summary

        # Generate a separate overview of the complete report.
        report_context = build_report_summary_context(report)

        generated_summary = generate_report_summary(report_context)

        # Keep the report usable if the LLM is disabled or unavailable.
        report.report_summary = (
            generated_summary or report.patient_summary
        )

        return AgentOutput(
            agent_name="report_agent",
            status=AgentStatus.COMPLETED,
            result=report.model_dump(mode="json"),
            execution_time_seconds=time.perf_counter() - start_time,
        )

    except Exception as error:
        return AgentOutput(
            agent_name="report_agent",
            status=AgentStatus.FAILED,
            error=str(error),
            execution_time_seconds=time.perf_counter() - start_time,
        )
