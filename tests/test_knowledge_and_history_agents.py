import sys
import types

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from app.agents.medical_knowledge_agent import run_medical_knowledge_agent
from app.agents.patient_history_agent import run_patient_history_agent
from app.rag import retriever
from app.rag.chunking import chunk_documents
from app.rag.document_loader import load_documents
from app.rag.vector_store import build_index
from app.schemas.knowledge import RetrievedPassage
from app.workflows import graph
from app.workflows.state import initial_state
from shared.schemas import AgentOutput, AgentStatus, SourceType

EMBEDDINGS = DeterministicFakeEmbedding(size=64)


def make_passage(**overrides):
    values = {
        "text": "Pneumonia is an infection of the lungs.",
        "source_id": "pneumonia",
        "title": "Pneumonia",
        "source_name": "MedlinePlus",
        "source_url": "https://medlineplus.gov/ency/article/000145.htm",
        "chunk_index": 0,
        "distance": 0.4,
    }
    return RetrievedPassage(**{**values, **overrides})


# ---------- retriever ----------


def test_retriever_returns_passages_with_sources(tmp_path):
    build_index(chunk_documents(load_documents()), EMBEDDINGS, str(tmp_path))

    passages = retriever.retrieve_passages(
        "pneumonia",
        k=3,
        embeddings=EMBEDDINGS,
        persist_directory=str(tmp_path),
    )

    assert len(passages) == 3
    for passage in passages:
        assert passage.text
        assert passage.source_id
        assert passage.source_url.startswith("https://")


def test_retriever_returns_nothing_when_knowledge_base_is_empty(tmp_path):
    passages = retriever.retrieve_passages(
        "pneumonia",
        embeddings=EMBEDDINGS,
        persist_directory=str(tmp_path),
    )

    assert passages == []


# ---------- medical knowledge agent ----------


def test_knowledge_agent_returns_passages_with_source_references(monkeypatch):
    monkeypatch.setattr(
        retriever, "retrieve_passages", lambda query, k=3: [make_passage()]
    )

    output = run_medical_knowledge_agent("What is pneumonia?")

    assert output.status == AgentStatus.COMPLETED
    assert output.result["passages"][0]["source_url"].startswith("https://")
    assert output.sources[0].source_type == SourceType.MEDICAL_KNOWLEDGE
    assert output.sources[0].source_id == "pneumonia"


def test_knowledge_agent_invents_no_sources_when_nothing_is_found(monkeypatch):
    monkeypatch.setattr(retriever, "retrieve_passages", lambda query, k=3: [])

    output = run_medical_knowledge_agent("unrelated question")

    assert output.status == AgentStatus.COMPLETED
    assert output.result["passages"] == []
    assert output.sources == []


def test_knowledge_agent_records_failure(monkeypatch):
    def broken(query, k=3):
        raise RuntimeError("vector store unavailable")

    monkeypatch.setattr(retriever, "retrieve_passages", broken)

    output = run_medical_knowledge_agent("What is pneumonia?")

    assert output.status == AgentStatus.FAILED
    assert "vector store unavailable" in output.error


# ---------- patient history agent ----------

PROFILE = {
    "patient_id": "pat_1",
    "age": 60,
    "medications": ["Aspirin"],
    "medical_conditions": ["hypertension"],
}

DOCUMENT = {
    "document_id": "doc_1",
    "patient_id": {
        "value": "pat_1",
        "source_page": 1,
        "confidence": 0.95,
        "is_uncertain": False,
    },
    "medications": [
        {"value": "aspirin", "source_page": 1},
        {"value": "Metformin", "source_page": 2, "is_uncertain": True},
    ],
    "conditions": [{"value": "type 2 diabetes", "source_page": 1}],
    "lab_values": [
        {"name": "HbA1c", "value": "7.1", "unit": "%", "source_page": 2}
    ],
}


def test_history_agent_merges_profile_with_document_data():
    output = run_patient_history_agent(PROFILE, [DOCUMENT])

    merged = output.result["patient_profile"]
    assert output.status == AgentStatus.COMPLETED
    assert merged["patient_id"] == "pat_1"
    assert merged["medications"] == ["Aspirin", "Metformin"]
    assert merged["medical_conditions"] == ["hypertension", "type 2 diabetes"]
    assert merged["lab_results"][0]["name"] == "HbA1c"

def test_history_agent_merges_document_without_patient_id_when_patient_selected():
    document = {
        **DOCUMENT,
        "patient_id": None,
        "medications": [{"value": "Metformin", "source_page": 1}],
    }

    output = run_patient_history_agent(PROFILE, [document])

    merged = output.result["patient_profile"]

    assert output.status == AgentStatus.COMPLETED
    assert merged["patient_id"] == "pat_1"
    assert "Metformin" in merged["medications"]

    warning = output.result["uncertain_items"][0]
    assert warning["field"] == "patient_id"
    assert warning["document_id"] == "doc_1"
    assert "not independently verified" in warning["reason"]


def test_history_agent_merges_document_with_matching_patient_id():
    output = run_patient_history_agent(PROFILE, [DOCUMENT])

    merged = output.result["patient_profile"]

    assert merged["patient_id"] == "pat_1"
    assert "Metformin" in merged["medications"]
    assert not any(
        item["field"] == "patient_id"
        for item in output.result["uncertain_items"]
    )


def test_history_agent_rejects_document_with_different_patient_id():
    document = {
        **DOCUMENT,
        "patient_id": {
            "value": "pat_2",
            "source_page": 1,
            "confidence": 0.95,
            "is_uncertain": False,
        },
        "medications": [{"value": "Warfarin", "source_page": 1}],
        "conditions": [{"value": "diabetes", "source_page": 1}],
        "lab_values": [],
    }

    output = run_patient_history_agent(PROFILE, [document])

    merged = output.result["patient_profile"]

    assert merged["patient_id"] == "pat_1"
    assert "Warfarin" not in merged["medications"]
    assert "diabetes" not in merged["medical_conditions"]

    warning = output.result["uncertain_items"][0]
    assert warning["field"] == "patient_id"
    assert warning["value"] == "pat_2"
    assert "does not match" in warning["reason"]

    
def test_history_agent_references_document_pages_and_flags_uncertain():
    output = run_patient_history_agent(PROFILE, [DOCUMENT])

    assert all(s.source_type == SourceType.DOCUMENT for s in output.sources)
    assert {(s.source_id, s.page_number) for s in output.sources} >= {
        ("doc_1", 1),
        ("doc_1", 2),
    }
    assert output.result["uncertain_items"] == [
        {
            "field": "medications",
            "value": "Metformin",
            "document_id": "doc_1",
            "page_number": 2,
        }
    ]


def test_history_agent_works_with_profile_only():
    output = run_patient_history_agent(PROFILE, [])

    assert output.result["patient_profile"]["medications"] == ["Aspirin"]
    assert output.sources == []


def test_history_agent_works_with_documents_only():
    output = run_patient_history_agent(None, [DOCUMENT], patient_id="pat_1")

    assert output.result["patient_profile"]["patient_id"] == "pat_1"
    assert "Metformin" in output.result["patient_profile"]["medications"]


def test_history_agent_fails_on_invalid_profile():
    output = run_patient_history_agent({"patient_id": "pat_1", "age": 999})

    assert output.status == AgentStatus.FAILED


# ---------- inside the workflow ----------


def test_workflow_history_agent_uses_document_agent_output(monkeypatch):
    def fake_document(paths):
        return AgentOutput(
            agent_name="document_agent",
            status=AgentStatus.COMPLETED,
            result={"documents": [DOCUMENT]},
        )

    monkeypatch.setattr(graph, "run_document_agent", fake_document)
    monkeypatch.setattr(
        retriever, "retrieve_passages", lambda query, k=3: [make_passage()]
    )
    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(run_xray_agent=lambda path: None),
    )

    result = graph.app_workflow.invoke(
        initial_state(
            run_id="day5",
            patient_profile=PROFILE,
            document_paths=["report.pdf"],
            question="What is pneumonia?",
        )
    )

    history = result["agent_results"]["patient_history_agent"]
    knowledge = result["agent_results"]["medical_knowledge_agent"]

    assert "Metformin" in history.result["patient_profile"]["medications"]
    assert knowledge.sources[0].source_id == "pneumonia"
    assert {"patient_history_agent", "medical_knowledge_agent"} <= set(
        result["completed_agents"]
    )
