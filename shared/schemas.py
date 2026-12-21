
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


class PipelineStage(SchemaBase):
    """One real step of the X-ray pipeline and how it actually ended.

    ``status`` is one of: completed, failed, skipped. A stage is never
    reported as completed unless the code for it actually ran.
    """

    key: str
    title: str
    status: str
    duration_seconds: float | None = Field(default=None, ge=0.0)
    message: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class XRayArtifact(SchemaBase):
    """A stored image produced during analysis (served by the API)."""

    kind: str  # original | heatmap | overlay
    name: str  # file name inside the run's artifact folder
    width: int | None = None
    height: int | None = None


class XRayExplainability(SchemaBase):
    """Grad-CAM output for one target label."""

    method: str = "Grad-CAM"
    target_layer: str | None = None
    target_label: str | None = None
    status: str = "completed"
    message: str | None = None
    artifacts: list[XRayArtifact] = Field(default_factory=list)
    note: str = (
        "Highlighted regions influenced the model's score for the target "
        "label. They do not independently identify or confirm a disease."
    )


class XRayResult(SchemaBase):
    """Raw model output for an X-ray; it is not a clinical diagnosis."""

    image_id: str
    model_name: str
    model_version: str | None = None
    labels: list[XRayLabelScore] = Field(default_factory=list)
    predicted_label: str | None = None
    status: AgentStatus = AgentStatus.COMPLETED
    limitations: list[str] = Field(default_factory=list)
    # Added for the visible explainability pipeline (all optional so older
    # stored reports still validate).
    file_id: str | None = None
    filename: str | None = None
    pipeline: list[PipelineStage] = Field(default_factory=list)
    explainability: XRayExplainability | None = None


class PageContent(SchemaBase):
    page_number: int = Field(ge=1)
    text: str


class ExtractedField(SchemaBase):
    """A field extracted from a document, with its page provenance."""

    value: str
    source_page: int = Field(ge=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False
    # Provenance and structure (optional; filled by the extractor).
    excerpt: str | None = None
    normalized: str | None = None  # e.g. active ingredient
    brand: str | None = None
    dose: str | None = None
    frequency: str | None = None
    route: str | None = None
    status: str | None = None  # medications: active | discontinued
    verification_status: str = "not_independently_verified"
    extraction_method: str = "rule_based"


class LabResult(SchemaBase):
    name: str
    value: str
    unit: str | None = None
    reference_range: str | None = None
    source_page: int | None = Field(default=None, ge=1)
    # Set only when the document itself states a reference range.
    flag: str | None = None  # low | high | normal
    excerpt: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False
    verification_status: str = "not_independently_verified"
    observed_date: str | None = None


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
    # Added by the improved extraction pipeline (all optional).
    patient_name: ExtractedField | None = None
    patient_age: ExtractedField | None = None
    patient_sex: ExtractedField | None = None
    allergies: list[ExtractedField] = Field(default_factory=list)
    medical_history: list[ExtractedField] = Field(default_factory=list)
    findings: list[ExtractedField] = Field(default_factory=list)
    exam_dates: list[ExtractedField] = Field(default_factory=list)
    exam_date: str | None = None  # ISO date chosen as the document date
    ignored_items: list[str] = Field(default_factory=list)
    ocr_used: bool = False
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    page_count: int | None = None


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


class EvaluationStatus(str, Enum):
    """Explicit result of evaluating one medication pair."""

    INTERACTION_FOUND = "interaction_found"
    NO_INTERACTION_FOUND = "no_interaction_found"
    NOT_EVALUATED = "not_evaluated"


class DrugInteraction(SchemaBase):
    drug_a: str
    drug_b: str
    # True only when a record exists. Never False: a missing record does not
    # prove that a combination is safe.
    interaction_found: bool | None = None
    severity: str | None = None
    description: str | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    evaluation_status: str = "not_evaluated"
    drug_a_input: str | None = None
    drug_b_input: str | None = None
    reason: str | None = None
    dataset: str | None = None


class AgentOutput(SchemaBase):
    """Standard result envelope returned by each agent."""

    agent_name: str
    status: AgentStatus
    result: dict[str, Any] | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    error: str | None = None
    execution_time_seconds: float | None = Field(default=None, ge=0.0)


class ReportInputFile(SchemaBase):
    file_id: str
    filename: str
    kind: str
    identity_status: str | None = None
    uploaded_at: str | None = None


class ChangeRecord(SchemaBase):
    """A detected difference with the patient's earlier information."""

    change_id: str | None = None
    category: str
    change_type: str
    subject: str
    message: str
    previous: dict[str, Any] | None = None
    current: dict[str, Any] | None = None
    status: str = "pending"
    file_id: str | None = None


class FinalReport(SchemaBase):
    """Structured final report assembled from agent outputs."""

    report_id: str
    patient_id: str | None = None
    run_id: str | None = None
    patient_profile: PatientProfile | None = None
    input_files: list[ReportInputFile] = Field(default_factory=list)
    changes: list[ChangeRecord] = Field(default_factory=list)
    alerts: list[str] = Field(default_factory=list)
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
