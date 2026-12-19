
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SchemaBase(BaseModel):
    """Common configuration for all API/data schemas."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class AgentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"


class SourceType(str, Enum):
    DOCUMENT = "document"
    MEDICAL_KNOWLEDGE = "medical_knowledge"
    DRUG_DATABASE = "drug_database"
    MODEL_OUTPUT = "model_output"


class SourceReference(SchemaBase):
    """Where a finding or evidence item came from."""

    source_type: SourceType
    source_id: str
    page_number: int | None = Field(default=None, ge=1)
    excerpt: str | None = None


class XRayLabelScore(SchemaBase):
    """One model label and its associated score."""

    label: str
    score: float = Field(ge=0.0, le=1.0)


class XRayResult(SchemaBase):
    """Raw model output for an X-ray; it is not a clinical diagnosis."""

    image_id: str
    model_name: str
    model_version: str | None = None
    labels: list[XRayLabelScore] = Field(default_factory=list)
    predicted_label: str | None = None
    status: AgentStatus = AgentStatus.COMPLETED
    limitations: list[str] = Field(default_factory=list)


class PageContent(SchemaBase):
    page_number: int = Field(ge=1)
    text: str


class ExtractedField(SchemaBase):
    """A field extracted from a document, with its page provenance."""

    value: str
    source_page: int = Field(ge=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False


class LabResult(SchemaBase):
    name: str
    value: str
    unit: str | None = None
    reference_range: str | None = None
    source_page: int | None = Field(default=None, ge=1)


class DocumentResult(SchemaBase):
    document_id: str
    filename: str
    extracted_text: str = ""
    pages: list[PageContent] = Field(default_factory=list)
    patient_id: ExtractedField | None = None
    medications: list[ExtractedField] = Field(default_factory=list)
    conditions: list[ExtractedField] = Field(default_factory=list)
    lab_values: list[LabResult] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list)
    status: AgentStatus = AgentStatus.COMPLETED


class PatientProfile(SchemaBase):
    """Patient context supplied by the user or normalized from records."""

    patient_id: str
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    age: int | None = Field(default=None, ge=0, le=130)
    sex: str | None = None
    medical_conditions: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    lab_results: list[LabResult] = Field(default_factory=list)
    medical_history: list[str] = Field(default_factory=list)


class EvidenceItem(SchemaBase):
    claim: str
    explanation: str | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    is_supported: bool = False


class DrugInteraction(SchemaBase):
    drug_a: str
    drug_b: str
    interaction_found: bool | None = None
    severity: str | None = None
    description: str | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    evaluation_status: str = "not_evaluated"


class AgentOutput(SchemaBase):
    """Standard result envelope returned by each agent."""

    agent_name: str
    status: AgentStatus
    result: dict[str, Any] | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    error: str | None = None
    execution_time_seconds: float | None = Field(default=None, ge=0.0)


class FinalReport(SchemaBase):
    """Structured final report assembled from agent outputs."""

    report_id: str
    patient_id: str | None = None
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    patient_summary: str = ""
    report_summary: str = ""

    xray_results: list[XRayResult] = Field(default_factory=list)
    document_findings: list[DocumentResult] = Field(default_factory=list)
    medical_evidence: list[EvidenceItem] = Field(default_factory=list)
    drug_interactions: list[DrugInteraction] = Field(default_factory=list)
    agent_statuses: list[AgentOutput] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    disclaimer: str = (
        "This output is for research and educational decision support only. "
        "It is not a medical diagnosis or a substitute for professional care."
    )
