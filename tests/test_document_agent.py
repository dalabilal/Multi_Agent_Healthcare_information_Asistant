
import pytest

from app.agents import document_agent
from shared.schemas import (
    AgentStatus,
    DocumentResult,
    PageContent,
)


def create_test_document():
    return DocumentResult(
        document_id="test-001",
        filename="sample.pdf",
        extracted_text="Hemoglobin: 13.5 g/dL",
        pages=[
            PageContent(
                page_number=1,
                text="Hemoglobin: 13.5 g/dL",
            )
        ],
    )


def test_document_agent_success(monkeypatch):
    document = create_test_document()

    monkeypatch.setattr(
        document_agent,
        "extract_pdf",
        lambda path: document,
    )

    monkeypatch.setattr(
        document_agent,
        "extract_medical_information",
        lambda doc: doc,
    )

    result = document_agent.run_document_agent(["sample.pdf"])

    assert result.agent_name == "document_agent"
    assert result.status == AgentStatus.COMPLETED
    assert result.error is None
    assert result.result["total_documents"] == 1
    assert len(result.sources) == 1


def test_document_agent_partial_failure(monkeypatch):
    document = create_test_document()

    def fake_extract_pdf(path):
        if path == "bad.pdf":
            raise ValueError("Invalid PDF")
        return document

    monkeypatch.setattr(
        document_agent,
        "extract_pdf",
        fake_extract_pdf,
    )

    monkeypatch.setattr(
        document_agent,
        "extract_medical_information",
        lambda doc: doc,
    )

    result = document_agent.run_document_agent(
        ["good.pdf", "bad.pdf"]
    )

    assert result.status == AgentStatus.COMPLETED
    assert result.result["total_documents"] == 1
    assert len(result.result["failed_documents"]) == 1
    assert result.error is not None


def test_document_agent_all_failures(monkeypatch):
    def fake_extract_pdf(path):
        raise ValueError("Invalid PDF")

    monkeypatch.setattr(
        document_agent,
        "extract_pdf",
        fake_extract_pdf,
    )

    result = document_agent.run_document_agent(["bad.pdf"])

    assert result.status == AgentStatus.FAILED
    assert result.result["total_documents"] == 0
    assert result.error is not None

def test_document_agent_with_corrupt_pdf(tmp_path):
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"This is not a valid PDF")

    result = document_agent.run_document_agent(
        [str(corrupt_pdf)]
    )

    assert result.status == AgentStatus.FAILED
    assert result.result["total_documents"] == 0
    assert len(result.result["failed_documents"]) == 1
    assert "corrupt.pdf" in result.error