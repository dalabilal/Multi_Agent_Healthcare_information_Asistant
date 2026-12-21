"""Legacy /chat endpoint, now served by the patient-scoped Smart Medical Chat.

The generic medical-knowledge Q&A was replaced: answers must be grounded in
one patient's records, so a ``patient_id`` is required.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import medical_knowledge, smart_chat

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/status")
def chat_status() -> dict:
    """Whether the AI assistant behind the chat is configured and reachable."""
    return medical_knowledge.llm_status()


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    patient_id: str | None = None


@router.post("")
def chat(request: ChatRequest) -> dict:
    if not request.patient_id:
        raise HTTPException(
            status_code=422,
            detail="Smart Medical Chat answers from a patient's records. Select a patient first.",
        )
    answer = smart_chat.ask(request.patient_id, request.question.strip())
    if answer is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    return answer
