from typing import Any

from langgraph.graph import END

from app.agents.supervisor import plan_agents, skipped_output
from app.workflows.state import WorkflowState
from shared.schemas import AgentOutput, AgentStatus


def agent_update(output: AgentOutput, run_id: str | None = None) -> dict[str, Any]:
    """Convert an agent output into a state update with status tracking.

    The real status is also persisted immediately so the UI can show live,
    non-simulated progress.
    """
    from app.services.run_progress import record_agent

    record_agent(
        run_id, output.agent_name, output.status.value,
        output.execution_time_seconds, output.error,
    )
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
        from app.services.run_progress import record_agent

        record_agent(
            state.get("run_id"), agent_name, "skipped", None,
            update["agent_results"][agent_name].result["reason"],
        )

    return update


def route_after_supervisor(state: WorkflowState) -> list[str]:
    """Conditional routing: only run agents that have their input."""
    to_run, _ = plan_agents(state)

    # With documents, the patient history and drug interaction agents run
    # after the document agent (see graph.py) because they use its output.
    if "document_agent" in to_run:
        to_run = [
            name for name in to_run
            if name not in {"patient_history_agent", "drug_interaction_agent"}
        ]

    return to_run or [END]


def xray_agent_node(state: WorkflowState) -> dict[str, Any]:
    # Import here to avoid loading the ML model when the workflow is imported.
    from app.agents.xray_agent import run_xray_agent

    return agent_update(
        run_xray_agent(
            state["xray_image_path"],
            file_id=state.get("xray_file_id"),
            filename=state.get("xray_filename"),
            artifact_dir=state.get("artifact_dir"),
        ),
        state.get("run_id"),
    )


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
            acknowledged_document_ids=set(state.get("acknowledged_document_ids", [])),
        ),
        state.get("run_id"),
    )


def drug_interaction_agent_node(state: WorkflowState) -> dict[str, Any]:
    from app.agents.drug_interaction_agent import run_drug_interaction_agent

    # Profile medications plus active medications mentioned in the documents.
    medications = list(state.get("medications", []))
    document_output = state.get("agent_results", {}).get("document_agent")
    if document_output and document_output.result:
        for document in document_output.result.get("documents", []):
            for item in document.get("medications", []):
                if item.get("status") != "discontinued":
                    medications.append(item["value"])

    return agent_update(
        run_drug_interaction_agent(medications), state.get("run_id")
    )


def evidence_agent_node(state: WorkflowState) -> dict[str, Any]:
    from app.agents.evidence_agent import run_evidence_agent

    return agent_update(
        run_evidence_agent(state.get("agent_results", {})), state.get("run_id")
    )
