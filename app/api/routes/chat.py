import logging

from fastapi import APIRouter, HTTPException

from app.agents.evidence_agent import run_evidence_agent
from app.agents.medical_knowledge_agent import run_medical_knowledge_agent
from app.agents.report_agent import build_patient_summary
from app.schemas.analysis import ChatRequest, ChatResponse
from app.schemas.knowledge import RetrievedPassage
from app.services import analysis_service
from shared.schemas import AgentStatus

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """Answer a question with verified source passages; no text is generated."""
    patient_summary = None
    if request.patient_id:
        patient = analysis_service.get_patient(request.patient_id)
        if patient is None:
            raise HTTPException(status_code=404, detail="Patient not found.")
        patient_summary = build_patient_summary(patient)

    knowledge = run_medical_knowledge_agent(request.question)
    if knowledge.status == AgentStatus.FAILED:
        logger.error("Chat retrieval failed: %s", knowledge.error)
        raise HTTPException(
            status_code=503, detail="The knowledge base is unavailable."
        )

    evidence = run_evidence_agent({"medical_knowledge_agent": knowledge})
    verified = {
        item["claim"]
        for item in evidence.result["evidence"]
        if item["is_supported"]
    }
    passages = [
        RetrievedPassage.model_validate(passage)
        for passage in knowledge.result["passages"]
        if passage["text"] in verified
    ]

    note = (
        "These are passages from the knowledge base, shown with their "
        "sources. This is not medical advice."
        if passages
        else "No supporting passage was found for this question."
    )

    return ChatResponse(
        question=request.question,
        passages=passages,
        sources=evidence.sources,
        patient_summary=patient_summary,
        note=note,
    )
