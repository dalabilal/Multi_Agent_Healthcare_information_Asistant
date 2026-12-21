
from datetime import datetime
from enum import Enum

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
        return value.strip() or None if value else None

    @model_validator(mode="after")
    def require_at_least_one_input(self) -> "AnalysisRequest":
        if not (
            self.patient_id
            or self.xray_id
            or self.document_ids
            or self.medications
        ):
            raise ValueError("Provide at least one input to analyze.")
        return self


class AnalysisRunResponse(SchemaBase):
    run_id: str
    status: str


class AgentStatusItem(SchemaBase):
    agent_name: str
    status: str
    duration_seconds: float | None = None
    detail: str | None = None
    updated_at: str | None = None


class RunInputFile(SchemaBase):
    file_id: str
    filename: str
    kind: str


class PatientAnalysisRequest(SchemaBase):
    """Start an analysis for a patient. Files default to all of the patient's."""

    file_ids: list[str] | None = None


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
    completed_at: datetime | None = None
    input_files: list[RunInputFile] = Field(default_factory=list)
    agents: list[AgentStatusItem] = Field(default_factory=list)


class ChatRequest(SchemaBase):
    question: str = Field(min_length=1)
    patient_id: str | None = None


class MedicalQAInformationSource(str, Enum):
    """Information categories that may support a Medical Q&A answer."""

    PATIENT_RECORD = "patient_record"
    ANALYSIS_REPORT = "analysis_report"
    MEDICAL_KNOWLEDGE = "medical_knowledge"
    MODEL_OUTPUT = "model_output"


class MedicalQAOutput(SchemaBase):
    """Structured LLM output for a Medical Q&A response."""

    answer: str = Field(min_length=1)
    information_sources: list[MedicalQAInformationSource] = Field(
        default_factory=list
    )
    cited_source_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @field_validator("limitations", mode="before")
    @classmethod
    def normalize_limitations(cls, value):
        if value is None:
            return []

        if isinstance(value, str):
            lines = value.splitlines()
            return [
                line.strip().lstrip("-•* ").strip()
                for line in lines
                if line.strip()
            ]

        return value


class ChatResponse(SchemaBase):
    question: str
    answer: str | None = None
    information_sources: list[MedicalQAInformationSource] = Field(
        default_factory=list
    )
    cited_source_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    passages: list[RetrievedPassage] = Field(default_factory=list)
    sources: list[SourceReference] = Field(default_factory=list)
    patient_summary: str | None = None
    note: str
