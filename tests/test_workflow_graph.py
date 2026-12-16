
from app.workflows import graph
from app.workflows.state import initial_state
from shared.schemas import AgentOutput, AgentStatus


def test_workflow_document_agent_success(monkeypatch):
    fake_output = AgentOutput(
        agent_name="document_agent",
        status=AgentStatus.COMPLETED,
        result={"documents": [], "total_documents": 1},
        sources=[],
    )

    monkeypatch.setattr(
        graph,
        "run_document_agent",
        lambda paths: fake_output,
    )

    state = initial_state(
        run_id="test-success",
        document_paths=["sample.pdf"],
    )

    result = graph.app_workflow.invoke(state)

    assert "document_agent" in result["completed_agents"]
    assert "document_agent" not in result["skipped_agents"]
    assert result["failed_agents"] == []
    assert (
        result["agent_results"]["document_agent"].status
        == AgentStatus.COMPLETED
    )


def test_workflow_skips_agent_without_documents():
    state = initial_state(
        run_id="test-skip",
        document_paths=[],
    )

    result = graph.app_workflow.invoke(state)

    assert "document_agent" not in result["completed_agents"]
    assert "document_agent" in result["skipped_agents"]
    assert result["failed_agents"] == []
    assert (
        result["agent_results"]["document_agent"].status
        == AgentStatus.SKIPPED
    )


def test_workflow_document_agent_failure(monkeypatch):
    fake_output = AgentOutput(
        agent_name="document_agent",
        status=AgentStatus.FAILED,
        result={"documents": [], "total_documents": 0},
        sources=[],
        error="PDF extraction failed",
    )

    monkeypatch.setattr(
        graph,
        "run_document_agent",
        lambda paths: fake_output,
    )

    state = initial_state(
        run_id="test-failure",
        document_paths=["bad.pdf"],
    )

    result = graph.app_workflow.invoke(state)

    assert "document_agent" not in result["completed_agents"]
    assert "document_agent" not in result["skipped_agents"]
    assert result["failed_agents"] == ["document_agent"]
    assert (
        result["agent_results"]["document_agent"].status
        == AgentStatus.FAILED
    )
