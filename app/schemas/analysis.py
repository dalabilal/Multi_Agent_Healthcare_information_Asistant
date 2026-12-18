
from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.schemas.knowledge import RetrievedPassage
from shared.schemas import SchemaBase, SourceReference


class AnalysisRequest(SchemaBase):
    """Request body for POST /analysis/run. Files are referenced by ID."""

    patient_id: str | None = None
    xray_id: str | None = None
    document_ids: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    question: str | None = None

    @field_validator("question")
    @classmethod
    def blank_question_is_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def require_at_least_one_input(self) -> "AnalysisRequest":
        if not (
            self.patient_id
            or self.xray_id
            or self.document_ids
            or self.medications
            or self.question
        ):
            raise ValueError("Provide at least one input to analyze.")
        return self


class AnalysisRunResponse(SchemaBase):
    run_id: str
    status: str


class RunStatusResponse(SchemaBase):
    run_id: str
    patient_id: str | None = None
    status: str
    report_id: str | None = None
    completed_agents: list[str] = Field(default_factory=list)
    skipped_agents: list[str] = Field(default_factory=list)
    failed_agents: list[str] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class ChatRequest(SchemaBase):
    question: str = Field(min_length=1)
    patient_id: str | None = None


class ChatResponse(SchemaBase):
    question: str
    answer: str | None = None
    passages: list[RetrievedPassage] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)
    patient_summary: str | None = None
    note: str
