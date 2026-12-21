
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


def _ocr_language() -> str:
    """Use English+Arabic when both language packs exist, else English."""
    configure_tesseract()
    try:
        available = set(pytesseract.get_languages(config=""))
    except Exception:
        return "eng"
    return "eng+ara" if {"eng", "ara"} <= available else "eng"


def extract_scanned_page_with_confidence(page) -> tuple[str, float | None]:
    """OCR one page and return (text, mean word confidence 0-1 or None)."""

    configure_tesseract()

    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
    image_bytes = pixmap.tobytes("png")

    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            language = _ocr_language()
            text = pytesseract.image_to_string(image, lang=language)
            data = pytesseract.image_to_data(
                image, lang=language, output_type=pytesseract.Output.DICT
            )
    except pytesseract.TesseractNotFoundError as error:
        raise RuntimeError(
            "Tesseract OCR was not found. "
            "Please install Tesseract and configure its path."
        ) from error

    confidences = [
        float(c) for c, word in zip(data.get("conf", []), data.get("text", []))
        if str(word).strip() and float(c) >= 0
    ]
    mean = (sum(confidences) / len(confidences) / 100.0) if confidences else None
    return text, mean


def extract_scanned_page(page) -> str:
    """Extract text from a scanned PDF page using OCR."""
    return extract_scanned_page_with_confidence(page)[0]


def extract_pdf(pdf_path: str) -> DocumentResult:
    """Extract and clean PDF text while preserving page numbers.

    Pages without a text layer are read with OCR. ``ocr_used`` and the mean
    OCR confidence are recorded so downstream consumers can treat OCR output
    as less reliable than a digital text layer.
    """

    path = Path(pdf_path)

    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {path.name}")

    if path.suffix.lower() != ".pdf":
        raise ValueError("Only PDF files are supported.")

    pages = []
    ocr_confidences: list[float] = []
    ocr_pages = 0

    with pymupdf.open(path) as document:
        if document.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")

        page_count = document.page_count

        for page_number, page in enumerate(document, start=1):
            raw_text = page.get_text("text")
            cleaned_text = clean_text(raw_text)

            # Use OCR if the page contains no extractable text.
            if not cleaned_text:
                raw_text, confidence = extract_scanned_page_with_confidence(page)
                cleaned_text = clean_text(raw_text)
                ocr_pages += 1
                if confidence is not None:
                    ocr_confidences.append(confidence)

            pages.append(PageContent(page_number=page_number, text=cleaned_text))

    extracted_text = "\n\n".join(page.text for page in pages if page.text)

    return DocumentResult(
        document_id=path.stem,
        filename=path.name,
        extracted_text=extracted_text,
        pages=pages,
        ocr_used=ocr_pages > 0,
        ocr_confidence=(
            sum(ocr_confidences) / len(ocr_confidences) if ocr_confidences else None
        ),
        page_count=page_count,
    )
