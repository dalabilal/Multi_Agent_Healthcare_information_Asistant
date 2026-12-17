"""The minimum test scenarios from the project plan, run through the API."""

import sys
import types

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.rag import retriever
from app.rag.document_loader import load_documents
from app.schemas.knowledge import RetrievedPassage
from app.services.file_store import save_upload
from shared.schemas import AgentOutput, AgentStatus

_PNEUMONIA = next(
    d for d in load_documents() if d.metadata["source_id"] == "pneumonia"
)
PASSAGE = RetrievedPassage(
    text=_PNEUMONIA.page_content[:150],
    source_id="pneumonia",
    title=_PNEUMONIA.metadata["title"],
    source_name=_PNEUMONIA.metadata["source_name"],
    source_url=_PNEUMONIA.metadata["source_url"],
    chunk_index=0,
    distance=0.3,
)

ALL_AGENTS = {
    "xray_agent",
    "document_agent",
    "patient_history_agent",
    "medical_knowledge_agent",
    "drug_interaction_agent",
    "evidence_agent",
}
MEDICATIONS = ["Warfarin", "Aspirin 100 mg"]
QUESTION = "What is pneumonia?"


def xray_ok(path):
    return AgentOutput(
        agent_name="xray_agent",
        status=AgentStatus.COMPLETED,
        result={
            "image_id": "img_1",
            "model_name": "DenseNet121",
            "labels": [{"label": "Pneumonia", "score": 0.4}],
            "limitations": ["Model scores are not diagnoses."],
        },
    )


def use_xray_agent(monkeypatch, function):
    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(run_xray_agent=function),
    )


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(
        retriever, "retrieve_passages", lambda query, k=3: [PASSAGE]
    )
    use_xray_agent(monkeypatch, xray_ok)

    with TestClient(app) as test_client:
        yield test_client


def make_pdf_bytes(text="Medications: Metformin 500 mg") -> bytes:
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def analyze(client, **body):
    """Start a run and return (status, report or None)."""
    response = client.post("/analysis/run", json=body)
    assert response.status_code == 202, response.text

    status = client.get(f"/analysis/{response.json()['run_id']}/status").json()
    report = None
    if status["report_id"]:
        report = client.get(f"/reports/{status['report_id']}").json()

    return status, report


def agent_status(report, name):
    return next(a for a in report["agent_statuses"] if a["agent_name"] == name)


# ---------- complete input ----------


def test_complete_input_runs_every_agent(client):
    xray_id = save_upload(b"fake image", ".png")
    pdf_id = save_upload(make_pdf_bytes(), ".pdf")

    status, report = analyze(
        client,
        xray_id=xray_id,
        document_ids=[pdf_id],
        medications=MEDICATIONS,
        question=QUESTION,
    )

    assert status["status"] == "completed"
    assert set(status["completed_agents"]) == ALL_AGENTS
    assert status["skipped_agents"] == []
    assert status["failed_agents"] == []
    assert report["xray_results"]
    assert report["document_findings"]
    assert report["drug_interactions"][0]["interaction_found"] is True
    assert report["medical_evidence"]
    assert report["disclaimer"]


# ---------- missing inputs ----------


def test_no_xray_skips_the_xray_agent(client):
    pdf_id = save_upload(make_pdf_bytes(), ".pdf")

    status, report = analyze(
        client, document_ids=[pdf_id], medications=MEDICATIONS, question=QUESTION
    )

    assert "xray_agent" in status["skipped_agents"]
    assert "document_agent" in status["completed_agents"]
    assert report["xray_results"] == []


def test_no_pdf_skips_the_document_agent(client):
    xray_id = save_upload(b"fake image", ".png")

    status, report = analyze(
        client, xray_id=xray_id, medications=MEDICATIONS, question=QUESTION
    )

    assert "document_agent" in status["skipped_agents"]
    assert "xray_agent" in status["completed_agents"]
    assert report["document_findings"] == []


def test_no_medications_marks_interaction_checking_not_evaluated(client):
    status, report = analyze(client, question=QUESTION)

    drug_status = agent_status(report, "drug_interaction_agent")
    assert "drug_interaction_agent" in status["skipped_agents"]
    assert drug_status["status"] == "skipped"
    assert drug_status["result"]["evaluation_status"] == "not_evaluated"
    assert report["drug_interactions"] == []


# ---------- invalid files ----------


def test_invalid_uploads_return_clear_validation_errors(client):
    wrong_type = client.post(
        "/documents/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    fake_pdf = client.post(
        "/documents/upload",
        files={"file": ("fake.pdf", b"not really a pdf", "application/pdf")},
    )
    empty_pdf = client.post(
        "/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    wrong_image = client.post(
        "/xray/analyze",
        files={"file": ("scan.txt", b"hello", "text/plain")},
    )

    assert wrong_type.status_code == 415
    assert fake_pdf.status_code == 422
    assert empty_pdf.status_code == 400
    assert wrong_image.status_code == 415
    for response in (wrong_type, fake_pdf, empty_pdf, wrong_image):
        assert response.json()["detail"]


def test_analysis_rejects_unknown_or_wrong_type_file_ids(client):
    pdf_id = save_upload(make_pdf_bytes(), ".pdf")

    for body in (
        {"xray_id": "0" * 32},
        {"xray_id": pdf_id},
        {"document_ids": ["0" * 32]},
    ):
        response = client.post("/analysis/run", json=body)

        assert response.status_code == 404
        assert response.json()["detail"]


# ---------- no RAG evidence ----------


def test_no_rag_evidence_does_not_invent_citations(client, monkeypatch):
    monkeypatch.setattr(retriever, "retrieve_passages", lambda query, k=3: [])

    status, report = analyze(client, question=QUESTION)
    chat = client.post("/chat", json={"question": QUESTION}).json()

    assert status["status"] == "completed"
    assert "medical_knowledge_agent" in status["completed_agents"]
    assert report["medical_evidence"] == []
    assert chat["passages"] == []
    assert chat["sources"] == []
    assert "No supporting passage" in chat["note"]


# ---------- agent failure ----------


def test_agent_failures_give_a_safe_partial_report(client, monkeypatch):
    use_xray_agent(
        monkeypatch,
        lambda path: AgentOutput(
            agent_name="xray_agent",
            status=AgentStatus.FAILED,
            error="invalid image",
        ),
    )

    def broken_retrieval(query, k=3):
        raise RuntimeError("vector store down")

    monkeypatch.setattr(retriever, "retrieve_passages", broken_retrieval)

    xray_id = save_upload(b"fake image", ".png")
    corrupt_pdf_id = save_upload(b"%PDF-1.4 corrupt", ".pdf")

    status, report = analyze(
        client,
        xray_id=xray_id,
        document_ids=[corrupt_pdf_id],
        medications=MEDICATIONS,
        question=QUESTION,
    )

    assert status["status"] == "completed"
    assert set(status["failed_agents"]) == {
        "xray_agent",
        "document_agent",
        "medical_knowledge_agent",
    }
    # The agents that did not fail still contribute to the report.
    assert report["drug_interactions"][0]["interaction_found"] is True
    assert report["disclaimer"]
    assert agent_status(report, "xray_agent")["error"] == "invalid image"
    assert settings.upload_dir not in str(report)
