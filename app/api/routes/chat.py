import json
import logging

from fastapi import APIRouter, HTTPException

from app.agents.evidence_agent import run_evidence_agent
from app.agents.medical_knowledge_agent import run_medical_knowledge_agent
from app.agents.report_agent import build_patient_summary
from app.schemas.analysis import ChatRequest, ChatResponse
from app.schemas.knowledge import RetrievedPassage
from app.services import analysis_service
from app.services.medical_qa import generate_medical_answer
from app.services.patient_context import get_latest_report_for_patient
from shared.schemas import AgentStatus, FinalReport

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def build_report_context(report: FinalReport | None) -> str | None:
    """Build a readable context from a patient's latest completed report."""
    if report is None:
        return None

    sections = [
        f"Report ID: {report.report_id}",
        f"Generated at: {report.generated_at.isoformat()}",
        f"Patient summary:\n{report.patient_summary}",
    ]

    if report.xray_results:
        sections.append(
            "X-ray model results:\n"
            + json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in report.xray_results
                ],
                ensure_ascii=False,
                indent=2,
            )
        )

    if report.document_findings:
        sections.append(
            "Extracted document findings:\n"
            + json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in report.document_findings
                ],
                ensure_ascii=False,
                indent=2,
            )
        )

    if report.drug_interactions:
        sections.append(
            "Drug interaction agent outputs:\n"
            + json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in report.drug_interactions
                ],
                ensure_ascii=False,
                indent=2,
            )
        )

    if report.medical_evidence:
        sections.append(
            "Medical evidence recorded in the report:\n"
            + json.dumps(
                [
                    item.model_dump(mode="json")
                    for item in report.medical_evidence
                ],
                ensure_ascii=False,
                indent=2,
            )
        )

    if report.limitations:
        sections.append(
            "Analysis limitations:\n"
            + "\n".join(f"- {item}" for item in report.limitations)
        )

    return "\n\n".join(sections)


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """Answer a medical question using verified passages and optional patient context."""

    patient_summary = None
    report_context = None

    if request.patient_id:
        patient = analysis_service.get_patient(request.patient_id)

        if patient is None:
            raise HTTPException(
                status_code=404,
                detail="Patient not found.",
            )

        patient_summary = build_patient_summary(patient)

        latest_report = get_latest_report_for_patient(request.patient_id)
        report_context = build_report_context(latest_report)

    # Step 1: Retrieve passages from the medical knowledge base.
    knowledge = run_medical_knowledge_agent(request.question)

    if knowledge.status == AgentStatus.FAILED:
        logger.error("Chat retrieval failed: %s", knowledge.error)
        raise HTTPException(
            status_code=503,
            detail="The knowledge base is unavailable.",
        )

    # Step 2: Verify the retrieved passages using the Evidence Agent.
    evidence = run_evidence_agent(
        {"medical_knowledge_agent": knowledge}
    )

    verified_claims = {
        item["claim"]
        for item in evidence.result["evidence"]
        if item["is_supported"]
    }

    passages = [
        RetrievedPassage.model_validate(passage)
        for passage in knowledge.result["passages"]
        if passage["text"] in verified_claims
    ]

    # Step 3: Generate an answer using verified passages and optional
    # patient-specific context.
    answer = generate_medical_answer(
        question=request.question,
        passages=passages,
        patient_context=patient_summary,
        report_context=report_context,
    )

    # Step 4: Preserve a useful response if evidence or LLM is unavailable.
    if not passages:
        note = "No supporting passage was found for this question."
    elif answer:
        note = (
            "The answer was generated using verified knowledge-base passages. "
            "Patient information and report findings are used only as context. "
            "Review the listed sources. This is not medical advice."
        )
    else:
        note = (
            "Verified passages were retrieved, but an AI-generated answer "
            "is currently unavailable. Review the passages and their sources. "
            "This is not medical advice."
        )

    return ChatResponse(
        question=request.question,
        answer=answer,
        passages=passages,
        sources=evidence.sources,
        patient_summary=patient_summary,
        note=note,
    )