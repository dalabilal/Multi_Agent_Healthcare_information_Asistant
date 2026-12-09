
from langgraph.graph import StateGraph, START, END

from app.agents.document_agent import run_document_agent
from app.workflows.state import WorkflowState
from shared.schemas import AgentOutput, AgentStatus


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

    workflow.add_node("document_agent", document_agent_node)

    workflow.add_edge(START, "document_agent")
    workflow.add_edge("document_agent", END)

    return workflow.compile()


app_workflow = build_workflow()
