
import tempfile
from pathlib import Path

import pymupdf
from fastapi import APIRouter, File, HTTPException, UploadFile

from app.documents.pdf_extractor import extract_pdf
from app.services.file_store import save_upload
from shared.schemas import DocumentResult


router = APIRouter(prefix="/documents", tags=["documents"])

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


@router.post("/upload", response_model=DocumentResult)
def upload_document(file: UploadFile = File(...)) -> DocumentResult:
    """Upload a PDF, store it, and extract its text page by page."""

    if not file.filename or Path(file.filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=415,
            detail="Only PDF files are supported.",
        )

    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail="Content type must be application/pdf.",
        )

    file_bytes = file.file.read(MAX_FILE_SIZE + 1)

    if not file_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="PDF size must not exceed 10 MB.",
        )

    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=422,
            detail="The uploaded file is not a valid PDF.",
        )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".pdf",
            delete=False,
        ) as temp_file:
            temp_file.write(file_bytes)
            temp_path = Path(temp_file.name)

        result = extract_pdf(str(temp_path))

        # Store the original PDF so the workflow can access it later.
        document_id = save_upload(file_bytes, ".pdf")

        result.filename = Path(file.filename).name
        result.document_id = document_id

        return result

    except (ValueError, pymupdf.FileDataError):
        raise HTTPException(
            status_code=422,
            detail="Unable to extract text from this PDF.",
        )

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
