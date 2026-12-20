
import re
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
from app.workflows import graph
from shared.schemas import AgentOutput, AgentStatus
from app.schemas.analysis import (
    MedicalQAInformationSource,
    MedicalQAOutput,
)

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

DOCUMENT = {
    "document_id": "doc_1",
    "filename": "report.pdf",
    "extracted_text": "Medications: Metformin",
    "pages": [{"page_number": 1, "text": "Medications: Metformin"}],
    "medications": [{"value": "Metformin", "source_page": 1}],
    "conditions": [],
    "lab_values": [],
    "uncertain_fields": [],
    "status": "completed",
}


def fake_xray_result():
    return {
        "image_id": "img_1",
        "model_name": "DenseNet121",
        "labels": [{"label": "Pneumonia", "score": 0.4}],
        "limitations": ["Model scores are not diagnoses."],
    }


def create_sample_pdf():
    """Create a valid PDF for upload integration tests."""

    document = pymupdf.open()

    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Patient Report\nMedications: Metformin 500mg",
    )

    pdf_bytes = document.tobytes()
    document.close()

    return pdf_bytes


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    monkeypatch.setattr(
        retriever, "retrieve_passages", lambda query, k=3: [PASSAGE]
    )
    monkeypatch.setattr(
        graph,
        "run_document_agent",
        lambda paths: AgentOutput(
            agent_name="document_agent",
            status=AgentStatus.COMPLETED,
            result={"documents": [DOCUMENT]},
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(
            run_xray_agent=lambda path: AgentOutput(
                agent_name="xray_agent",
                status=AgentStatus.COMPLETED,
                result=fake_xray_result(),
            )
        ),
    )

    with TestClient(app) as test_client:
        yield test_client


def create_patient(client):
    return client.post(
        "/patients", json={"age": 60, "medications": ["Aspirin"]}
    ).json()["patient_id"]


def start_run(client, **body):
    return client.post("/analysis/run", json=body)


# ---------- POST /analysis/run and GET status ----------


def test_run_completes_and_report_is_retrievable(client):
    patient_id = create_patient(client)

    response = start_run(
        client,
        patient_id=patient_id,
        medications=["Warfarin", "Aspirin 100 mg"],
        question="What is pneumonia?",
    )

    assert response.status_code == 202
    run_id = response.json()["run_id"]

    status = client.get(f"/analysis/{run_id}/status").json()
    assert status["status"] == "completed"
    assert status["patient_id"] == patient_id
    assert "drug_interaction_agent" in status["completed_agents"]
    assert "xray_agent" in status["skipped_agents"]
    assert status["failed_agents"] == []

    report = client.get(f"/reports/{status['report_id']}").json()
    assert report["patient_id"] == patient_id
    assert report["drug_interactions"][0]["interaction_found"] is True
    assert report["medical_evidence"]
    assert report["disclaimer"]


def test_run_with_uploaded_files_uses_ids_not_paths(client):
    xray_id = save_upload(b"fake image", ".png")
    document_id = save_upload(b"%PDF-1.4 fake", ".pdf")

    response = start_run(
        client, xray_id=xray_id, document_ids=[document_id]
    )

    run_id = response.json()["run_id"]
    status = client.get(f"/analysis/{run_id}/status").json()
    report_text = client.get(f"/reports/{status['report_id']}").text

    assert status["status"] == "completed"
    assert {"xray_agent", "document_agent"} <= set(status["completed_agents"])
    assert settings.upload_dir not in response.text
    assert settings.upload_dir not in report_text


def test_upload_files_then_run_full_workflow(client):
    # Step 1: Upload a real PDF through the API.
    pdf_response = client.post(
        "/documents/upload",
        files={
            "file": (
                "medical_report.pdf",
                create_sample_pdf(),
                "application/pdf",
            )
        },
    )

    assert pdf_response.status_code == 200

    document_id = pdf_response.json()["document_id"]
    assert re.fullmatch(r"[0-9a-f]{32}", document_id)

    # Step 2: Upload an X-ray image through the API.
    image_bytes = b"\x89PNG\r\n\x1a\nfake-xray-content"

    xray_response = client.post(
        "/xray/upload",
        files={
            "file": (
                "chest_xray.png",
                image_bytes,
                "image/png",
            )
        },
    )

    assert xray_response.status_code == 200

    xray_id = xray_response.json()["xray_id"]
    assert re.fullmatch(r"[0-9a-f]{32}", xray_id)

    # Step 3: Verify that both files were stored.
    from app.services.file_store import resolve_upload

    document_path = resolve_upload(document_id, {".pdf"})
    xray_path = resolve_upload(xray_id, {".png"})

    assert document_path is not None
    assert document_path.exists()
    assert xray_path is not None
    assert xray_path.exists()
    assert xray_path.read_bytes() == image_bytes

    # Step 4: Start the workflow using the returned IDs.
    response = start_run(
        client,
        xray_id=xray_id,
        document_ids=[document_id],
        medications=["Metformin 500mg"],
        question="Summarize the uploaded medical information.",
    )

    assert response.status_code == 202

    run_id = response.json()["run_id"]

    # Step 5: Check the final workflow status.
    status_response = client.get(
        f"/analysis/{run_id}/status"
    )

    assert status_response.status_code == 200

    status = status_response.json()

    assert status["status"] == "completed"
    assert status["failed_agents"] == []
    assert "xray_agent" in status["completed_agents"]
    assert "document_agent" in status["completed_agents"]

    # Step 6: Verify that the final report is available.
    assert status["report_id"] is not None

    report_response = client.get(
        f"/reports/{status['report_id']}"
    )

    assert report_response.status_code == 200
    assert report_response.json()["report_id"] == status["report_id"]

    # Internal file paths must not leak into API responses.
    assert settings.upload_dir not in report_response.text


def test_agent_failure_gives_a_safe_partial_report_without_paths(
    client, monkeypatch
):
    xray_id = save_upload(b"fake image", ".png")

    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(
            run_xray_agent=lambda path: AgentOutput(
                agent_name="xray_agent",
                status=AgentStatus.FAILED,
                error=f"cannot read {path}",
            )
        ),
    )

    response = start_run(client, xray_id=xray_id, medications=["warfarin"])

    status = client.get(
        f"/analysis/{response.json()['run_id']}/status"
    ).json()
    report_text = client.get(f"/reports/{status['report_id']}").text

    assert status["status"] == "completed"
    assert status["failed_agents"] == ["xray_agent"]
    assert settings.upload_dir not in report_text
    assert xray_id in report_text


def test_workflow_crash_marks_run_failed_without_details(client, monkeypatch):
    def broken(state):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(graph.app_workflow, "invoke", broken)

    response = start_run(client, medications=["aspirin"])

    status = client.get(
        f"/analysis/{response.json()['run_id']}/status"
    ).json()
    assert status["status"] == "failed"
    assert status["report_id"] is None
    assert "secret" not in status["error"]


def test_run_rejects_unknown_ids_and_empty_requests(client):
    assert start_run(client, patient_id="pat_missing").status_code == 404
    assert start_run(client, xray_id="0" * 32).status_code == 404
    assert start_run(client, xray_id="../../etc/passwd").status_code == 404
    assert start_run(client, document_ids=["0" * 32]).status_code == 404
    assert start_run(client).status_code == 422
    assert start_run(client, question="   ").status_code == 422


def test_run_rejects_wrong_file_type_for_the_id(client):
    pdf_id = save_upload(b"%PDF-1.4 fake", ".pdf")

    assert start_run(client, xray_id=pdf_id).status_code == 404


def test_unknown_run_and_report_return_404(client):
    assert client.get("/analysis/run_missing/status").status_code == 404
    assert client.get("/reports/missing").status_code == 404


# ---------- POST /chat ----------


def test_chat_returns_verified_passages_with_sources(client):
    response = client.post("/chat", json={"question": "What is pneumonia?"})

    body = response.json()
    assert response.status_code == 200
    assert body["passages"][0]["source_id"] == "pneumonia"
    assert body["sources"][0]["source_id"] == "pneumonia"
    assert body["patient_summary"] is None


def test_chat_includes_patient_context(client):
    patient_id = create_patient(client)

    response = client.post(
        "/chat",
        json={"question": "What is pneumonia?", "patient_id": patient_id},
    )

    assert patient_id in response.json()["patient_summary"]


def test_chat_passes_latest_patient_report_to_medical_qa(client, monkeypatch):
    from app.api.routes import chat as chat_route

    patient_id = create_patient(client)

    # Create two completed reports through the real analysis workflow.
    first_run = start_run(
        client,
        patient_id=patient_id,
        medications=["Aspirin"],
    )
    assert first_run.status_code == 202

    second_run = start_run(
        client,
        patient_id=patient_id,
        medications=["Warfarin"],
    )
    assert second_run.status_code == 202

    second_status = client.get(
        f"/analysis/{second_run.json()['run_id']}/status"
    ).json()

    latest_report_id = second_status["report_id"]

    captured = {}

    def fake_generate_medical_answer(
        question,
        passages,
        patient_context=None,
        report_context=None,
    ):
        captured["question"] = question
        captured["passages"] = passages
        captured["patient_context"] = patient_context
        captured["report_context"] = report_context
        return MedicalQAOutput(
            answer="Test answer.",
            information_sources=[
                MedicalQAInformationSource.PATIENT_RECORD,
                MedicalQAInformationSource.ANALYSIS_REPORT,
            ],
            cited_source_ids=[],
            limitations=[],
        )

    monkeypatch.setattr(
        chat_route,
        "generate_medical_answer",
         fake_generate_medical_answer,
    )

    response = client.post(
        "/chat",
        json={
            "question": "What is pneumonia?",
            "patient_id": patient_id,
        },
    )

    assert response.status_code == 200
    assert captured["question"] == "What is pneumonia?"
    assert patient_id in captured["patient_context"]
    assert latest_report_id in captured["report_context"]
    assert captured["passages"]

def test_chat_drops_passages_that_fail_verification(client, monkeypatch):
    fake = PASSAGE.model_copy(update={"text": "Pneumonia is harmless."})
    monkeypatch.setattr(retriever, "retrieve_passages", lambda q, k=3: [fake])

    body = client.post("/chat", json={"question": "pneumonia?"}).json()

    assert body["passages"] == []
    assert body["sources"] == []
    assert "No supporting passage" in body["note"]


def test_chat_handles_errors(client, monkeypatch):
    assert client.post("/chat", json={"question": ""}).status_code == 422
    assert (
        client.post(
            "/chat", json={"question": "x", "patient_id": "pat_missing"}
        ).status_code
        == 404
    )

    def broken(query, k=3):
        raise RuntimeError("vector store down")

    monkeypatch.setattr(retriever, "retrieve_passages", broken)
    response = client.post("/chat", json={"question": "pneumonia?"})

    assert response.status_code == 503
    assert "vector store" not in response.text


# ---------- CORS ----------


@pytest.mark.parametrize(
    "origin", ["http://localhost:3000", "http://localhost:5173"]
)
def test_cors_allows_the_react_dashboard(client, origin):

    preflight = client.options(
        "/analysis/run",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    normal = client.get("/health", headers={"Origin": origin})

    assert preflight.headers["access-control-allow-origin"] == origin
    assert normal.headers["access-control-allow-origin"] == origin


def test_cors_blocks_other_origins(client):
    response = client.get("/health", headers={"Origin": "http://evil.example"})

    assert "access-control-allow-origin" not in response.headers
