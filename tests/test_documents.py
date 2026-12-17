
import re

import pytest
import pymupdf

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.documents.pdf_extractor import extract_pdf
from app.documents.text_cleaner import clean_text
from app.services.file_store import resolve_upload


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_path",
        str(tmp_path / "test.db"),
    )
    monkeypatch.setattr(
        settings,
        "upload_dir",
        str(tmp_path / "uploads"),
    )

    with TestClient(app) as test_client:
        yield test_client


def create_sample_pdf() -> bytes:
    """Create a two-page PDF for testing."""

    document = pymupdf.open()

    page1 = document.new_page()
    page1.insert_text((72, 72), "Patient Report\nHemoglobin: 13.5 g/dL")

    page2 = document.new_page()
    page2.insert_text((72, 72), "Medical History\nNo known allergies.")

    pdf_bytes = document.tobytes()
    document.close()

    return pdf_bytes


# Text cleaner tests

def test_clean_text_removes_extra_spaces():
    text = "  Patient   Report  \n\n\n Hemoglobin: 13.5  "

    result = clean_text(text)

    assert result == "Patient Report\n\nHemoglobin: 13.5"


def test_clean_text_handles_empty_input():
    assert clean_text("") == ""


# PDF extractor tests

def test_extract_pdf_returns_document_result(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(create_sample_pdf())

    result = extract_pdf(str(pdf_path))

    assert result.filename == "sample.pdf"
    assert len(result.pages) == 2
    assert result.pages[0].page_number == 1
    assert result.pages[1].page_number == 2
    assert "Hemoglobin" in result.pages[0].text
    assert "No known allergies" in result.pages[1].text
    assert result.status.value == "completed"


def test_extract_pdf_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_pdf(str(tmp_path / "missing.pdf"))


def test_extract_pdf_rejects_non_pdf_file(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("Sample text")

    with pytest.raises(ValueError, match="Only PDF"):
        extract_pdf(str(file_path))


def test_extract_pdf_rejects_corrupt_pdf(tmp_path):
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"This is not a valid PDF")

    with pytest.raises(pymupdf.FileDataError):
        extract_pdf(str(pdf_path))


# Document upload API tests

def test_upload_pdf_successfully(client):
    pdf_bytes = create_sample_pdf()

    response = client.post(
        "/documents/upload",
        files={
            "file": (
                "sample.pdf",
                pdf_bytes,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["filename"] == "sample.pdf"
    assert len(data["pages"]) == 2
    assert data["pages"][0]["page_number"] == 1
    assert data["pages"][1]["page_number"] == 2
    assert "Hemoglobin" in data["extracted_text"]

    document_id = data["document_id"]

    assert re.fullmatch(r"[0-9a-f]{32}", document_id)

    saved_path = resolve_upload(
        document_id,
        {".pdf"},
    )

    assert saved_path is not None
    assert saved_path.exists()
    assert saved_path.read_bytes() == pdf_bytes


def test_upload_rejects_non_pdf_file(client):
    response = client.post(
        "/documents/upload",
        files={
            "file": ("sample.txt", b"Sample text", "text/plain")
        },
    )

    assert response.status_code == 415


def test_upload_rejects_empty_file(client):
    response = client.post(
        "/documents/upload",
        files={
            "file": ("empty.pdf", b"", "application/pdf")
        },
    )

    assert response.status_code == 400


def test_upload_rejects_invalid_pdf_content(client):
    response = client.post(
        "/documents/upload",
        files={
            "file": (
                "invalid.pdf",
                b"This is not a PDF",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422


def test_upload_rejects_oversized_file(client):
    oversized_content = b"%PDF-" + (
        b"x" * (10 * 1024 * 1024)
    )

    response = client.post(
        "/documents/upload",
        files={
            "file": (
                "large.pdf",
                oversized_content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413


def test_extract_pdf_uses_ocr_for_scanned_pages(tmp_path):
    source = pymupdf.open()
    page = source.new_page()
    page.insert_text(
        (72, 100),
        "OCR TEST REPORT",
        fontsize=30,
    )
    page.insert_text(
        (72, 160),
        "Hemoglobin: 13.5 g/dL",
        fontsize=24,
    )

    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(3, 3),
        alpha=False,
    )

    scanned = pymupdf.open()
    scanned_page = scanned.new_page(
        width=page.rect.width,
        height=page.rect.height,
    )
    scanned_page.insert_image(
        scanned_page.rect,
        stream=pixmap.tobytes("png"),
    )

    pdf_path = tmp_path / "scanned_test.pdf"
    scanned.save(pdf_path)

    source.close()
    scanned.close()

    result = extract_pdf(str(pdf_path))

    assert len(result.pages) == 1
    assert result.pages[0].page_number == 1
    assert "OCR TEST REPORT" in result.pages[0].text
    assert "Hemoglobin" in result.pages[0].text
