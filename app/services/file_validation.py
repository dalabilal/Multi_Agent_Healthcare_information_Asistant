"""Validation of uploaded files before they are stored or analysed.

Hard problems (unsupported type, corrupted file, empty file) raise
``UploadRejected`` so the file is never stored. Everything else is returned
as a *warning* with a stable code. Only a few warnings are ``blocking`` for
analysis, and the user can resolve those (for example by confirming that a
document whose Patient ID differs really belongs to the selected patient).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat, UnidentifiedImageError

from shared.schemas import DocumentResult

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

PDF_TYPES = {"application/pdf"}
IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg"}

MIN_IMAGE_SIDE = 224  # the model works at 224x224; smaller is upscaled
MIN_CONTRAST_STD = 12.0  # 0-255 grey-level standard deviation
MIN_TEXT_CHARS = 20


class UploadRejected(Exception):
    """The file cannot be accepted at all."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class Warning_:
    code: str
    severity: str  # info | warning | blocking
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "blocking": self.severity == "blocking",
            "message": self.message,
        }


def detect_kind(filename: str | None, content_type: str | None) -> tuple[str, str]:
    """Return (kind, suffix) or reject unsupported types."""
    suffix = Path(filename or "").suffix.lower()

    if suffix == ".pdf":
        if content_type not in PDF_TYPES:
            raise UploadRejected(415, "Content type must be application/pdf.")
        return "document", ".pdf"

    if suffix in {".png", ".jpg", ".jpeg"}:
        if content_type not in IMAGE_TYPES:
            raise UploadRejected(415, "Only PNG and JPEG images are supported.")
        return "xray", IMAGE_TYPES[content_type]

    raise UploadRejected(
        415,
        "Unsupported file type. Upload a PDF report or a PNG/JPEG chest X-ray.",
    )


def check_magic(kind: str, content: bytes) -> None:
    """Reject files whose bytes do not match their declared type."""
    if kind == "document" and not content.startswith(b"%PDF-"):
        raise UploadRejected(422, "The uploaded file is not a valid PDF.")
    if kind == "xray":
        is_png = content.startswith(b"\x89PNG\r\n\x1a\n")
        is_jpeg = content.startswith(b"\xff\xd8\xff")
        if not (is_png or is_jpeg):
            raise UploadRejected(422, "The uploaded file is not a valid PNG or JPEG image.")


def validate_size(content: bytes) -> None:
    if not content:
        raise UploadRejected(400, "The uploaded file is empty.")
    if len(content) > MAX_FILE_SIZE:
        raise UploadRejected(413, "File size must not exceed 10 MB.")


def inspect_image(content: bytes) -> tuple[dict[str, Any], list[Warning_]]:
    """Decode an image and report format, size and quality limitations."""
    try:
        with Image.open(io.BytesIO(content)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            width, height = image.size
            info: dict[str, Any] = {
                "format": image.format,
                "mode": image.mode,
                "width": width,
                "height": height,
            }
            grey = image.convert("L")
            stddev = float(ImageStat.Stat(grey).stddev[0])
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise UploadRejected(422, "The image is corrupted or cannot be read.") from error

    info["contrast_stddev"] = round(stddev, 2)
    warnings: list[Warning_] = []

    if min(width, height) < MIN_IMAGE_SIDE:
        warnings.append(
            Warning_(
                "low_resolution", "warning",
                f"The image is small ({width}x{height}px). The model works at "
                f"{MIN_IMAGE_SIDE}x{MIN_IMAGE_SIDE}px, so detail may be lost.",
            )
        )
    if stddev < MIN_CONTRAST_STD:
        warnings.append(
            Warning_(
                "low_contrast", "warning",
                "The image has very low contrast (it may be blank, over- or "
                "under-exposed). Model output may be unreliable.",
            )
        )
    if image_is_colour(content):
        warnings.append(
            Warning_(
                "colour_image", "info",
                "The image is a colour image. It will be converted to grayscale "
                "for the model; chest X-rays are normally grayscale.",
            )
        )
    return info, warnings


def image_is_colour(content: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.mode in ("L", "LA", "1", "I", "I;16", "F"):
                return False
            rgb = image.convert("RGB").resize((64, 64))
            pixels = list(rgb.getdata())
            return any(
                max(abs(r - g), abs(g - b), abs(r - b)) > 12 for r, g, b in pixels
            )
    except Exception:
        return False


def _norm_name(value: str) -> list[str]:
    return sorted(re.findall(r"[^\W\d_]+", value.casefold(), re.UNICODE))


def document_warnings(
    document: DocumentResult,
    selected_patient_id: str,
    selected_patient_name: str | None,
) -> tuple[list[Warning_], str, str | None]:
    """Validate extracted content against the selected patient.

    Returns (warnings, identity_status, document_patient_id).
    """
    warnings: list[Warning_] = []
    text_chars = len((document.extracted_text or "").strip())

    if text_chars < MIN_TEXT_CHARS:
        warnings.append(
            Warning_(
                "unreadable_pdf", "blocking",
                "No readable text could be extracted from this PDF (even with "
                "OCR). It cannot be analysed. Upload a clearer copy.",
            )
        )

    if document.ocr_used:
        warnings.append(
            Warning_(
                "ocr_used", "info",
                "Some pages were scanned images and were read with OCR. OCR can "
                "misread values; check extracted data against the original.",
            )
        )
        if document.ocr_confidence is not None and document.ocr_confidence < 0.6:
            warnings.append(
                Warning_(
                    "low_ocr_confidence", "warning",
                    f"OCR confidence is low ({document.ocr_confidence * 100:.0f}%). "
                    "Extracted values may be wrong.",
                )
            )

    if text_chars >= MIN_TEXT_CHARS and not document.exam_date:
        warnings.append(
            Warning_(
                "missing_exam_date", "warning",
                "No examination date was found. The upload date will be used on "
                "the timeline and values cannot be ordered by clinical date.",
            )
        )

    # ---- patient identity ----
    identity_status = "not_verified"
    document_patient_id = document.patient_id.value if document.patient_id else None

    if document_patient_id:
        if document_patient_id.strip().casefold() == selected_patient_id.casefold():
            identity_status = "verified"
        else:
            identity_status = "conflict"
            warnings.append(
                Warning_(
                    "patient_id_conflict", "blocking",
                    f"This document contains Patient ID '{document_patient_id}', "
                    f"which differs from the selected patient ('{selected_patient_id}'). "
                    "It will not be analysed until you review it and either "
                    "confirm it belongs to this patient or remove it.",
                )
            )
    else:
        warnings.append(
            Warning_(
                "patient_id_missing", "info",
                "The document has no Patient ID. It was linked to the selected "
                "patient, but its identity is not independently verified.",
            )
        )

    document_name = document.patient_name.value if document.patient_name else None
    if document_name and selected_patient_name:
        if _norm_name(document_name) != _norm_name(selected_patient_name):
            warnings.append(
                Warning_(
                    "patient_name_mismatch", "warning",
                    f"The name in the document ('{document_name}') differs from "
                    f"the selected patient ('{selected_patient_name}'). Check that "
                    "this is the right patient.",
                )
            )
    if not document_patient_id and not document_name and text_chars >= MIN_TEXT_CHARS:
        warnings.append(
            Warning_(
                "missing_patient_identity", "warning",
                "The document contains no patient name or ID, so it cannot be "
                "matched to the patient by content.",
            )
        )

    has_clinical_data = any(
        [
            document.medications, document.conditions, document.lab_values,
            document.allergies, document.medical_history, document.findings,
        ]
    )
    if text_chars >= MIN_TEXT_CHARS and not has_clinical_data:
        warnings.append(
            Warning_(
                "no_clinical_data", "warning",
                "No medications, conditions, laboratory values, allergies or "
                "findings could be extracted. Required information may be missing.",
            )
        )

    return warnings, identity_status, document_patient_id
