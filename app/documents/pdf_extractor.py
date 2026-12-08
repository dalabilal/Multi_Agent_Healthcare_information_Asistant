
import io
import os
import shutil
from pathlib import Path

import pymupdf
import pytesseract
from PIL import Image

from app.documents.text_cleaner import clean_text
from shared.schemas import DocumentResult, PageContent


def configure_tesseract():
    """Configure the Tesseract executable path."""

    custom_path = os.getenv("TESSERACT_CMD")

    if custom_path and Path(custom_path).exists():
        pytesseract.pytesseract.tesseract_cmd = custom_path
        return

    if shutil.which("tesseract"):
        return

    windows_path = Path(
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )

    if windows_path.exists():
        pytesseract.pytesseract.tesseract_cmd = str(windows_path)


def extract_scanned_page(page) -> str:
    """Extract text from a scanned PDF page using OCR."""

    configure_tesseract()

    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(2, 2),
        alpha=False,
    )

    image_bytes = pixmap.tobytes("png")

    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            return pytesseract.image_to_string(
                image,
                lang="eng+ara",
            )

    except pytesseract.TesseractNotFoundError as error:
        raise RuntimeError(
            "Tesseract OCR was not found. "
            "Please install Tesseract and configure its path."
        ) from error


def extract_pdf(pdf_path: str) -> DocumentResult:
    """Extract and clean PDF text while preserving page numbers."""

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(
            f"PDF file not found: {path.name}"
        )

    if path.suffix.lower() != ".pdf":
        raise ValueError("Only PDF files are supported.")

    pages = []

    with pymupdf.open(path) as document:
        if document.is_encrypted:
            raise ValueError(
                "Encrypted PDFs are not supported."
            )

        for page_number, page in enumerate(document, start=1):
            raw_text = page.get_text("text")
            cleaned_text = clean_text(raw_text)

            # Use OCR if the page contains no extractable text.
            if not cleaned_text:
                raw_text = extract_scanned_page(page)
                cleaned_text = clean_text(raw_text)

            pages.append(
                PageContent(
                    page_number=page_number,
                    text=cleaned_text,
                )
            )

    extracted_text = "\n\n".join(
        page.text for page in pages if page.text
    )

    return DocumentResult(
        document_id=path.stem,
        filename=path.name,
        extracted_text=extracted_text,
        pages=pages,
    )
