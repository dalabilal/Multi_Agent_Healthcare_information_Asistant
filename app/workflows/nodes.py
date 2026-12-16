from collections.abc import Callable
from typing import Any

from langgraph.graph import END

from app.agents.supervisor import plan_agents, skipped_output
from app.workflows.state import WorkflowState
from shared.schemas import AgentOutput, AgentStatus


def agent_update(output: AgentOutput) -> dict[str, Any]:
    """Convert an agent output into a state update with status tracking."""
    update: dict[str, Any] = {"agent_results": {output.agent_name: output}}

    if output.status == AgentStatus.FAILED:
        update["failed_agents"] = [output.agent_name]
    elif output.status == AgentStatus.SKIPPED:
        update["skipped_agents"] = [output.agent_name]
    else:
        update["completed_agents"] = [output.agent_name]

    return update


def supervisor_node(state: WorkflowState) -> dict[str, Any]:
    """Record the agents that are skipped because their input is missing."""
    _, to_skip = plan_agents(state)

    update: dict[str, Any] = {"agent_results": {}, "skipped_agents": []}

    for agent_name in to_skip:
        update["agent_results"][agent_name] = skipped_output(agent_name)
        update["skipped_agents"].append(agent_name)

    return update


def route_after_supervisor(state: WorkflowState) -> list[str]:
    """Conditional routing: only run agents that have their input."""
    to_run, _ = plan_agents(state)

    # With documents, the patient history agent runs after the document agent
    # (see graph.py) so it can merge the extracted data.
    if "document_agent" in to_run:
        to_run = [name for name in to_run if name != "patient_history_agent"]

    return to_run or [END]


def xray_agent_node(state: WorkflowState) -> dict[str, Any]:
    # Import here to avoid loading the ML model when the workflow is imported.
    from app.agents.xray_agent import run_xray_agent

    return agent_update(run_xray_agent(state["xray_image_path"]))


def make_placeholder_node(
    agent_name: str,
) -> Callable[[WorkflowState], dict[str, Any]]:
    """Create a temporary node for an agent that is not implemented yet."""

    def placeholder_node(state: WorkflowState) -> dict[str, Any]:
        return agent_update(
            AgentOutput(
                agent_name=agent_name,
                status=AgentStatus.COMPLETED,
                result={"placeholder": True},
            )
        )

    placeholder_node.__name__ = f"{agent_name}_node"
    return placeholder_node


def patient_history_agent_node(state: WorkflowState) -> dict[str, Any]:
    from app.agents.patient_history_agent import run_patient_history_agent

    document_output = state.get("agent_results", {}).get("document_agent")
    documents = (
        document_output.result.get("documents", [])
        if document_output and document_output.result
        else []
    )

    return agent_update(
        run_patient_history_agent(
            state.get("patient_profile"),
            documents,
            patient_id=state.get("patient_id"),
        )
    )


def medical_knowledge_agent_node(state: WorkflowState) -> dict[str, Any]:
    # Import here so the vector store is only loaded when the agent runs.
    from app.agents.medical_knowledge_agent import run_medical_knowledge_agent

    return agent_update(run_medical_knowledge_agent(state["question"]))


drug_interaction_agent_node = make_placeholder_node("drug_interaction_agent")
