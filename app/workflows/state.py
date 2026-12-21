import operator
from typing import Annotated, TypedDict

from shared.schemas import AgentOutput, PatientProfile


def merge_results(
    left: dict[str, AgentOutput], right: dict[str, AgentOutput]
) -> dict[str, AgentOutput]:
    """Reducer: combine per-agent results written by different nodes."""
    return {**left, **right}


class WorkflowState(TypedDict, total=False):
    """Shared LangGraph state passed between all agents."""

    # Inputs
    run_id: str
    patient_id: str | None
    patient_profile: PatientProfile | None
    xray_image_path: str | None
    document_paths: list[str]
    medications: list[str]
    question: str | None  
    artifact_dir: str | None
    xray_file_id: str | None
    xray_filename: str | None
    acknowledged_document_ids: list[str]

    # Per-agent results, keyed by agent name
    agent_results: Annotated[dict[str, AgentOutput], merge_results]

    # Agent tracking (nodes return lists; they are appended together)
    completed_agents: Annotated[list[str], operator.add]
    skipped_agents: Annotated[list[str], operator.add]
    failed_agents: Annotated[list[str], operator.add]


def initial_state(
    run_id: str,
    patient_id: str | None = None,
    patient_profile: PatientProfile | None = None,
    xray_image_path: str | None = None,
    document_paths: list[str] | None = None,
    medications: list[str] | None = None,
    question: str | None = None,
    artifact_dir: str | None = None,
    xray_file_id: str | None = None,
    xray_filename: str | None = None,
    acknowledged_document_ids: list[str] | None = None,
) -> WorkflowState:
    """Build a fresh state with empty tracking fields."""
    return WorkflowState(
        run_id=run_id,
        patient_id=patient_id,
        patient_profile=patient_profile,
        xray_image_path=xray_image_path,
        document_paths=document_paths or [],
        medications=medications or [],
        question=question,
        artifact_dir=artifact_dir,
        xray_file_id=xray_file_id,
        xray_filename=xray_filename,
        acknowledged_document_ids=acknowledged_document_ids or [],
        agent_results={},
        completed_agents=[],
        skipped_agents=[],
        failed_agents=[],
    )
