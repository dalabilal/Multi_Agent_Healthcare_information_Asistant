from collections.abc import Callable

from app.workflows.state import WorkflowState
from shared.schemas import AgentOutput, AgentStatus

# Input each agent needs, with the reason reported when it is missing.
AGENT_INPUTS: dict[str, tuple[Callable[[WorkflowState], bool], str]] = {
    "xray_agent": (
        lambda state: bool(state.get("xray_image_path")),
        "No X-ray image provided.",
    ),
    "document_agent": (
        lambda state: bool(state.get("document_paths")),
        "No medical documents provided.",
    ),
    "patient_history_agent": (
        lambda state: state.get("patient_profile") is not None
        or bool(state.get("document_paths")),
        "No patient profile or medical documents provided.",
    ),
    "medical_knowledge_agent": (
        lambda state: bool(state.get("question")),
        "No question provided.",
    ),
    "drug_interaction_agent": (
        lambda state: bool(state.get("medications")),
        "No medication list provided.",
    ),
}


def plan_agents(state: WorkflowState) -> tuple[list[str], list[str]]:
    """Split the agents into those that can run and those with missing input."""
    to_run: list[str] = []
    to_skip: list[str] = []

    for agent_name, (has_input, _) in AGENT_INPUTS.items():
        (to_run if has_input(state) else to_skip).append(agent_name)

    return to_run, to_skip


def skipped_output(agent_name: str) -> AgentOutput:
    """Build the SKIPPED output recorded for an agent with missing input."""
    _, reason = AGENT_INPUTS[agent_name]

    return AgentOutput(
        agent_name=agent_name,
        status=AgentStatus.SKIPPED,
        result={"reason": reason, "evaluation_status": "not_evaluated"},
    )
