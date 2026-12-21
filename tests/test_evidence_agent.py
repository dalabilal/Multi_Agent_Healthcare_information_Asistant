
import sys
import types

import pytest

from app.agents.drug_interaction_agent import run_drug_interaction_agent
from app.agents.evidence_agent import run_evidence_agent
from app.agents.patient_history_agent import run_patient_history_agent
from app.rag import retriever
from app.rag.document_loader import load_documents
from app.schemas.knowledge import RetrievedPassage
from app.workflows import graph
from app.workflows.state import initial_state
from shared.schemas import AgentOutput, AgentStatus, SourceType


def knowledge_output(passages):
    return AgentOutput(
        agent_name="medical_knowledge_agent",
        status=AgentStatus.COMPLETED,
        result={"passages": passages},
    )


def real_passage(source_id="pneumonia"):
    document = next(
        d for d in load_documents() if d.metadata["source_id"] == source_id
    )
    return {
        "text": document.page_content[:150],
        "source_id": source_id,
        "title": document.metadata["title"],
        "source_name": document.metadata["source_name"],
        "source_url": document.metadata["source_url"],
        "chunk_index": 0,
        "distance": 0.3,
    }


DOCUMENT_OUTPUT = AgentOutput(
    agent_name="document_agent",
    status=AgentStatus.COMPLETED,
    result={
        "documents": [
            {
                "document_id": "doc_1",
                "patient_id": {
                    "value": "pat_1",
                    "source_page": 1,
                    "confidence": 0.95,
                    "is_uncertain": False,
                },
                "pages": [
                    {
                        "page_number": 1,
                        "text": (
                            "Patient ID: pat_1. "
                            "Medications: Metformin 500 mg. HbA1c 7.1 %"
                        ),
                    }
                ],
                "medications": [{"value": "Metformin", "source_page": 1}],
                "conditions": [],
                "lab_values": [
                    {"name": "HbA1c", "value": "7.1", "source_page": 1}
                ],
            }
        ]
    },
)


def history_output(documents=None):
    return run_patient_history_agent(
        {"patient_id": "pat_1"},
        documents or DOCUMENT_OUTPUT.result["documents"],
    )


# ---------- medical knowledge claims ----------


def test_real_passage_is_supported_with_its_source():
    output = run_evidence_agent(
        {"medical_knowledge_agent": knowledge_output([real_passage()])}
    )

    item = output.result["evidence"][0]
    assert item["is_supported"] is True
    assert item["sources"][0]["source_id"] == "pneumonia"
    assert output.result["unsupported_claims"] == []


def test_passage_with_altered_text_is_flagged_without_sources():
    passage = {**real_passage(), "text": "Pneumonia is always harmless."}

    output = run_evidence_agent(
        {"medical_knowledge_agent": knowledge_output([passage])}
    )

    item = output.result["evidence"][0]
    assert item["is_supported"] is False
    assert item["sources"] == []
    assert output.sources == []


def test_passage_with_invented_source_is_flagged():
    passage = {**real_passage(), "source_id": "made-up-source"}

    output = run_evidence_agent(
        {"medical_knowledge_agent": knowledge_output([passage])}
    )

    assert output.result["evidence"][0]["is_supported"] is False
    assert output.result["supported_claims"] == 0


# ---------- drug interaction claims ----------


def test_found_interaction_is_supported_by_the_dataset():
    drugs = run_drug_interaction_agent(["warfarin", "aspirin"])

    output = run_evidence_agent({"drug_interaction_agent": drugs})

    item = output.result["evidence"][0]
    assert item["is_supported"] is True
    assert item["sources"][0]["source_type"] == SourceType.DRUG_DATABASE


def test_tampered_interaction_is_flagged():
    drugs = run_drug_interaction_agent(["warfarin", "aspirin"])
    drugs.result["interactions"][0]["description"] = "These are completely safe."

    output = run_evidence_agent({"drug_interaction_agent": drugs})

    assert output.result["evidence"][0]["is_supported"] is False


def test_pairs_without_a_record_are_not_treated_as_claims():
    drugs = run_drug_interaction_agent(["lisinopril", "aspirin"])

    output = run_evidence_agent({"drug_interaction_agent": drugs})

    assert output.result["total_claims"] == 0


# ---------- document facts ----------


def test_document_facts_found_on_the_cited_page_are_supported():
    output = run_evidence_agent(
        {
            "patient_history_agent": history_output(),
            "document_agent": DOCUMENT_OUTPUT,
        }
    )

    # Patient ID, medication, and lab value are all verified against page 1.
    assert output.result["total_claims"] == 3
    assert output.result["supported_claims"] == 3
    assert output.result["unsupported_claims"] == []


def test_document_fact_missing_from_the_page_is_flagged():
    documents = [
        {
            **DOCUMENT_OUTPUT.result["documents"][0],
            "medications": [{"value": "Warfarin", "source_page": 1}],
            "lab_values": [],
        }
    ]

    output = run_evidence_agent(
        {
            "patient_history_agent": history_output(documents),
            "document_agent": DOCUMENT_OUTPUT,
        }
    )

    # Patient ID is supported, but Warfarin is absent from the cited page.
    assert output.result["supported_claims"] == 1
    assert len(output.result["unsupported_claims"]) == 1
    assert "not found" in output.result["unsupported_claims"][0]["explanation"]


# ---------- general ----------


def test_no_claims_returns_empty_evidence():
    output = run_evidence_agent({})

    assert output.status == AgentStatus.COMPLETED
    assert output.result["evidence"] == []


def test_failed_agents_are_ignored():
    failed = AgentOutput(
        agent_name="medical_knowledge_agent",
        status=AgentStatus.FAILED,
        error="boom",
    )

    output = run_evidence_agent({"medical_knowledge_agent": failed})

    assert output.result["total_claims"] == 0


# ---------- inside the workflow ----------


@pytest.fixture()
def workflow_stubs(monkeypatch):
    monkeypatch.setattr(
        graph, "run_document_agent", lambda paths: DOCUMENT_OUTPUT
    )
    monkeypatch.setattr(
        retriever,
        "retrieve_passages",
        lambda query, k=3: [RetrievedPassage(**real_passage())],
    )
    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(run_xray_agent=lambda path, **kw: None),
    )


def test_evidence_agent_runs_once_after_all_agents_including_history(
    workflow_stubs,
):
    result = graph.app_workflow.invoke(
        initial_state(
            run_id="day7",
            patient_profile={"patient_id": "pat_1"},
            document_paths=["report.pdf"],
            medications=["warfarin", "aspirin"],
            question="What is pneumonia?",
        )
    )

    evidence = result["agent_results"]["evidence_agent"]
    claims = " ".join(item["claim"] for item in evidence.result["evidence"])

    assert result["completed_agents"].count("evidence_agent") == 1
    assert "Document doc_1" in claims
    assert "warfarin and aspirin" in claims
    assert evidence.result["unsupported_claims"] == []


def test_evidence_agent_runs_once_when_history_has_no_documents(workflow_stubs):
    result = graph.app_workflow.invoke(
        initial_state(
            run_id="day7-no-docs",
            patient_profile={"patient_id": "pat_1"},
            medications=["warfarin", "aspirin"],
        )
    )

    assert result["completed_agents"].count("evidence_agent") == 1


def test_evidence_agent_does_not_run_when_no_agent_runs(workflow_stubs):
    result = graph.app_workflow.invoke(initial_state(run_id="empty"))

    assert "evidence_agent" not in result["completed_agents"]
