import sys
import types

import pytest

from app.rag import retriever
from app.workflows import graph
from app.workflows.state import initial_state
from shared.schemas import AgentOutput, AgentStatus

ALL_AGENTS = {
    "xray_agent",
    "document_agent",
    "patient_history_agent",
    "medical_knowledge_agent",
    "drug_interaction_agent",
}


@pytest.fixture()
def fake_agents(monkeypatch):
    """Replace the X-ray and document agents so no model or PDF is needed."""

    def fake_xray(image_path):
        return AgentOutput(agent_name="xray_agent", status=AgentStatus.COMPLETED)

    def fake_document(paths):
        return AgentOutput(
            agent_name="document_agent", status=AgentStatus.COMPLETED
        )

    fake_module = types.SimpleNamespace(run_xray_agent=fake_xray)
    monkeypatch.setitem(sys.modules, "app.agents.xray_agent", fake_module)
    monkeypatch.setattr(graph, "run_document_agent", fake_document)
    monkeypatch.setattr(retriever, "retrieve_passages", lambda query, k=3: [])


def test_complete_input_runs_every_agent(fake_agents):
    state = initial_state(
        run_id="full",
        patient_profile={"patient_id": "p1"},
        xray_image_path="xray.png",
        document_paths=["report.pdf"],
        medications=["aspirin", "warfarin"],
        question="Is this safe?",
    )

    result = graph.app_workflow.invoke(state)

    assert set(result["completed_agents"]) == ALL_AGENTS | {"evidence_agent"}
    assert result["skipped_agents"] == []
    assert result["failed_agents"] == []


def test_no_xray_skips_xray_agent(fake_agents):
    result = graph.app_workflow.invoke(
        initial_state(run_id="no-xray", medications=["aspirin"])
    )

    assert "xray_agent" in result["skipped_agents"]
    assert "xray_agent" not in result["completed_agents"]
    assert result["agent_results"]["xray_agent"].status == AgentStatus.SKIPPED
    assert "drug_interaction_agent" in result["completed_agents"]


def test_no_medications_skips_drug_interaction_agent(fake_agents):
    result = graph.app_workflow.invoke(
        initial_state(run_id="no-meds", xray_image_path="xray.png")
    )

    assert "drug_interaction_agent" in result["skipped_agents"]
    assert "xray_agent" in result["completed_agents"]


def test_no_input_skips_every_agent(fake_agents):
    result = graph.app_workflow.invoke(initial_state(run_id="empty"))

    assert set(result["skipped_agents"]) == ALL_AGENTS
    assert result["completed_agents"] == []
    assert result["failed_agents"] == []


def test_xray_failure_is_recorded_and_other_agents_still_run(
    monkeypatch, fake_agents
):
    def failing_xray(image_path):
        return AgentOutput(
            agent_name="xray_agent",
            status=AgentStatus.FAILED,
            error="invalid image",
        )

    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(run_xray_agent=failing_xray),
    )

    result = graph.app_workflow.invoke(
        initial_state(
            run_id="xray-fail",
            xray_image_path="bad.png",
            medications=["aspirin"],
        )
    )

    assert result["failed_agents"] == ["xray_agent"]
    assert "drug_interaction_agent" in result["completed_agents"]
