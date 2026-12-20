import json
import logging

from fastapi import APIRouter, HTTPException

from app.agents.evidence_agent import run_evidence_agent
from app.agents.medical_knowledge_agent import run_medical_knowledge_agent
from app.agents.report_agent import build_patient_summary
from app.schemas.analysis import (
    ChatRequest,
    ChatResponse,
    MedicalQAInformationSource,
)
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
    """Answer a question using verified passages and optional patient context."""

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

    # Step 1: Retrieve medical knowledge passages.
    knowledge = run_medical_knowledge_agent(request.question)

    if knowledge.status == AgentStatus.FAILED:
        logger.error("Chat retrieval failed: %s", knowledge.error)
        raise HTTPException(
            status_code=503,
            detail="The knowledge base is unavailable.",
        )

    # Step 2: Verify retrieved passages.
    evidence = run_evidence_agent(
        {"medical_knowledge_agent": knowledge}
    )

    verified_claims = {
        item["claim"]
        for item in evidence.result["evidence"]
        if item["is_supported"]
    }

    verified_passages = [
        RetrievedPassage.model_validate(passage)
        for passage in knowledge.result["passages"]
        if passage["text"] in verified_claims
    ]

    # Step 3: Generate the structured answer.
    qa_output = generate_medical_answer(
        question=request.question,
        passages=verified_passages,
        patient_context=patient_summary,
        report_context=report_context,
    )

    if qa_output is None:
        note = (
            "No supporting passage was found for this question, "
            "or an AI-generated answer is currently unavailable. "
            "Review the available patient context and verified sources. "
            "This is not medical advice."
        )

        return ChatResponse(
            question=request.question,
            answer=None,
            passages=[],
            sources=[],
            patient_summary=patient_summary,
            note=note,
        )

    # Step 4: Only return passages actually cited by the answer.
    cited_source_ids = set(qa_output.cited_source_ids)

    cited_passages = [
        passage
        for passage in verified_passages
        if passage.source_id in cited_source_ids
    ]

    cited_source_ids = {
        passage.source_id for passage in cited_passages
    }

    # Keep only medical knowledge citations that still have a
    # corresponding verified passage.
    final_cited_ids = [
        source_id
        for source_id in qa_output.cited_source_ids
        if source_id in cited_source_ids
    ]

    information_sources = list(qa_output.information_sources)

    if not final_cited_ids:
        information_sources = [
            source
            for source in information_sources
            if source != MedicalQAInformationSource.MEDICAL_KNOWLEDGE
        ]

    # Evidence-agent references are returned only when the answer
    # actually uses verified medical knowledge.
    source_references = (
        evidence.sources
        if final_cited_ids
        else []
    )

    if cited_passages:
        note = (
            "The answer uses the information categories listed below. "
            "Medical citations refer only to verified passages. "
            "Patient records and model outputs are not medical diagnoses. "
            "This is not medical advice."
        )
    else:
        note = (
            "The answer uses available patient or report information. "
            "No verified medical passage was cited. "
            "This is not medical advice."
        )

    return ChatResponse(
        question=request.question,
        answer=qa_output.answer,
        information_sources=information_sources,
        cited_source_ids=final_cited_ids,
        limitations=qa_output.limitations,
        passages=cited_passages,
        sources=source_references,
        patient_summary=patient_summary,
        note=note,
    )