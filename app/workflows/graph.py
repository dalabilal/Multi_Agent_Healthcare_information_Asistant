
from langgraph.graph import StateGraph, START, END

from app.agents.document_agent import run_document_agent
from app.services.run_progress import record_agent
from app.workflows.state import WorkflowState
from shared.schemas import AgentOutput, AgentStatus

from app.workflows.nodes import (
    drug_interaction_agent_node,
    evidence_agent_node,
    patient_history_agent_node,
    route_after_supervisor,
    supervisor_node,
    xray_agent_node,
)

def document_agent_node(state: WorkflowState) -> dict:
    document_paths = state.get("document_paths", [])

    # Skip the agent if no PDF files were provided
    if not document_paths:
        output = AgentOutput(
            agent_name="document_agent",
            status=AgentStatus.SKIPPED,
            result={"documents": [], "total_documents": 0},
            sources=[],
        )

        return {
            "agent_results": {"document_agent": output},
            "skipped_agents": ["document_agent"],
        }

    # Run the Document Agent
    output = run_document_agent(document_paths)
    record_agent(
        state.get("run_id"), "document_agent", output.status.value,
        output.execution_time_seconds, output.error,
    )

    if output.status == AgentStatus.FAILED:
        return {
            "agent_results": {"document_agent": output},
            "failed_agents": ["document_agent"],
        }

    return {
        "agent_results": {"document_agent": output},
        "completed_agents": ["document_agent"],
    }


def build_workflow():
    workflow = StateGraph(WorkflowState)

    agent_nodes = {
        "xray_agent": xray_agent_node,
        "document_agent": document_agent_node,
        "patient_history_agent": patient_history_agent_node,
        "drug_interaction_agent": drug_interaction_agent_node,
    }

    workflow.add_node("supervisor", supervisor_node)
    for name, node in agent_nodes.items():
        workflow.add_node(name, node)

    # The evidence agent waits until every selected agent has finished.
    workflow.add_node("evidence_agent", evidence_agent_node, defer=True)

    workflow.add_edge(START, "supervisor")
    workflow.add_conditional_edges(
        "supervisor", route_after_supervisor, [*agent_nodes, END]
    )
    for name in agent_nodes:
        if name != "document_agent":
            workflow.add_edge(name, "evidence_agent")
    workflow.add_edge("evidence_agent", END)

    # Patient history and drug interactions both use the extracted documents.
    workflow.add_edge("document_agent", "patient_history_agent")
    workflow.add_edge("document_agent", "drug_interaction_agent")

    return workflow.compile()


app_workflow = build_workflow()
