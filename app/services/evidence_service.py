"""Evidence Explorer: list sourced findings and render the cited page."""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from app.services import findings_service, patient_file_service

# Findings that are not backed by a document page.
_NO_PAGE_TYPES = {"xray_prediction", "drug_interaction"}


def list_evidence(
    patient_id: str, category: str | None = None, verification: str | None = None
) -> list[dict[str, Any]]:
    items = findings_service.list_findings(patient_id, category=category)
    if verification:
        items = [i for i in items if i["verification_status"] == verification]
    for item in items:
        item["can_view_source"] = bool(item["file_id"]) and item["category"] not in _NO_PAGE_TYPES
        item["source_kind"] = (
            "model_output" if item["category"] == "xray_prediction"
            else "dataset" if item["category"] == "drug_interaction"
            else "document" if item["file_id"] else "profile"
        )
    return items


def _search_terms(text: str) -> list[str]:
    """Candidate phrases to highlight, longest first."""
    text = re.sub(r"\s+", " ", text).strip()
    terms = [text[:120]] if text else []
    terms += [t for t in re.split(r"[:;,]\s*", text) if len(t) >= 3]
    return list(dict.fromkeys(sorted(terms, key=len, reverse=True)))


def render_page_png(
    patient_id: str, file_id: str, page_number: int,
    highlight: str | None = None, zoom: float = 1.6,
) -> tuple[bytes, int]:
    """Render one PDF page as PNG, highlighting ``highlight`` when it is found.

    Returns (png bytes, number of highlighted matches).
    """
    path = patient_file_service.file_path(patient_id, file_id)
    if path is None or path.suffix.lower() != ".pdf":
        raise LookupError("Document not found for this patient.")

    with pymupdf.open(path) as document:
        if not 1 <= page_number <= document.page_count:
            raise LookupError("Page not found.")
        page = document[page_number - 1]

        matches = 0
        if highlight:
            for term in _search_terms(highlight):
                rects = page.search_for(term)
                if rects:
                    for rect in rects:
                        page.add_highlight_annot(rect)
                    matches = len(rects)
                    break

        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pixmap.tobytes("png"), matches
