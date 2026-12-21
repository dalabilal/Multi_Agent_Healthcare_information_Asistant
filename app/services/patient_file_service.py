from __future__ import annotations

import hashlib
import json
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf

from app.database.db import get_connection
from app.services import file_validation as fv
from app.services import findings_service, timeline_service
from app.services.file_store import delete_upload, find_upload, save_upload
from app.services.patient_service import get_patient
from shared.schemas import DocumentResult

logger = logging.getLogger(__name__)


class FileError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row, include_extraction: bool = False) -> dict[str, Any]:
    validation = json.loads(row["validation_json"] or "{}")
    data = {
        "file_id": row["file_id"],
        "patient_id": row["patient_id"],
        "kind": row["kind"],
        "filename": row["original_filename"],
        "mime_type": row["mime_type"],
        "size_bytes": row["size_bytes"],
        "content_sha256": row["content_sha256"],
        "uploaded_at": row["uploaded_at"],
        "document_patient_id": row["doc_patient_id"],
        "identity_status": row["identity_status"],
        "identity_acknowledged_at": row["identity_ack_at"],
        "exam_date": row["exam_date"],
        "warnings": validation.get("warnings", []),
        "image_info": validation.get("image_info"),
        "duplicate_of": validation.get("duplicate_of"),
        "page_count": validation.get("page_count"),
    }
    if include_extraction:
        data["extraction"] = (
            json.loads(row["extraction_json"]) if row["extraction_json"] else None
        )
    return data


# ---------------------------------------------------------------- queries


def list_files(patient_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM patient_files WHERE patient_id = ? "
            "ORDER BY uploaded_at DESC, file_id",
            (patient_id,),
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_file(
    patient_id: str, file_id: str, include_extraction: bool = False
) -> dict[str, Any] | None:
    """The patient filter is mandatory: a file is never read across patients."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM patient_files WHERE patient_id = ? AND file_id = ?",
            (patient_id, file_id),
        ).fetchone()
    return _row_to_dict(row, include_extraction) if row else None


def file_path(patient_id: str, file_id: str) -> Path | None:
    if get_file(patient_id, file_id) is None:
        return None
    return find_upload(file_id)


# ----------------------------------------------------------------- upload


def add_file(
    patient_id: str,
    filename: str | None,
    content_type: str | None,
    content: bytes,
) -> dict[str, Any]:
    """Validate, store, extract and register one upload for a patient."""
    patient = get_patient(patient_id)
    if patient is None:
        raise FileError(404, "Patient not found.")

    try:
        kind, suffix = fv.detect_kind(filename, content_type)
        fv.validate_size(content)
        fv.check_magic(kind, content)
    except fv.UploadRejected as rejected:
        raise FileError(rejected.status_code, rejected.detail) from rejected

    digest = hashlib.sha256(content).hexdigest()
    safe_name = Path(filename or f"upload{suffix}").name[:200]

    document: DocumentResult | None = None
    image_info: dict[str, Any] | None = None
    warnings: list[fv.Warning_] = []
    identity_status = "not_verified"
    document_patient_id: str | None = None

    try:
        if kind == "xray":
            image_info, warnings = fv.inspect_image(content)
        else:
            document, ocr_warning = _extract_document(content)
            if ocr_warning:
                warnings.append(ocr_warning)
            doc_warnings, identity_status, document_patient_id = fv.document_warnings(
                document, patient.patient_id, patient.full_name
            )
            warnings.extend(doc_warnings)
    except fv.UploadRejected as rejected:
        raise FileError(rejected.status_code, rejected.detail) from rejected

    with get_connection() as conn:
        duplicate = conn.execute(
            "SELECT file_id, original_filename FROM patient_files "
            "WHERE patient_id = ? AND content_sha256 = ? ORDER BY uploaded_at LIMIT 1",
            (patient_id, digest),
        ).fetchone()

    duplicate_of = None
    if duplicate:
        duplicate_of = {"file_id": duplicate["file_id"], "filename": duplicate["original_filename"]}
        warnings.append(
            fv.Warning_(
                "duplicate_upload", "warning",
                f"An identical file ('{duplicate['original_filename']}') was "
                "already uploaded for this patient. Only the first copy is "
                "used in analyses.",
            )
        )

    file_id = save_upload(content, suffix)
    uploaded_at = _now()
    exam_date = document.exam_date if document else None

    validation = {
        "warnings": [w.to_dict() for w in warnings],
        "image_info": image_info,
        "duplicate_of": duplicate_of,
        "page_count": document.page_count if document else None,
    }

    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO patient_files (file_id, patient_id, kind, "
                "original_filename, stored_suffix, mime_type, size_bytes, "
                "content_sha256, uploaded_at, doc_patient_id, identity_status, "
                "exam_date, validation_json, extraction_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    file_id, patient_id, kind, safe_name, suffix, content_type,
                    len(content), digest, uploaded_at, document_patient_id,
                    identity_status, exam_date, json.dumps(validation),
                    document.model_dump_json() if document else None,
                ),
            )

            is_duplicate = duplicate_of is not None
            if kind == "document" and document is not None and not is_duplicate:
                findings_service.save_document_findings(
                    conn, patient_id, file_id, document, uploaded_at
                )

            timeline_service.add_event(
                conn,
                patient_id=patient_id,
                event_type="xray_uploaded" if kind == "xray" else "document_uploaded",
                title=f"{'X-ray image' if kind == 'xray' else 'Medical report'} uploaded",
                description=safe_name,
                event_date=uploaded_at,
                source_type="file", source_id=file_id, file_id=file_id,
            )

            if document is not None and not is_duplicate and document.lab_values:
                names = ", ".join(dict.fromkeys(l.name for l in document.lab_values))
                timeline_service.add_event(
                    conn,
                    patient_id=patient_id,
                    event_type="lab_results",
                    title=f"Laboratory results ({len(document.lab_values)} values)",
                    description=names,
                    event_date=document.exam_date or uploaded_at,
                    date_source="document_exam_date" if document.exam_date else "upload_date",
                    source_type="file", source_id=file_id, file_id=file_id,
                    dedupe_key=f"labs:{file_id}",
                )
    except Exception:
        delete_upload(file_id)
        raise

    return get_file(patient_id, file_id, include_extraction=True)  # type: ignore[return-value]


def _extract_document(content: bytes) -> tuple[DocumentResult, fv.Warning_ | None]:
    """Run text extraction (with OCR fallback) and information extraction."""
    from app.documents.information_extractor import extract_medical_information
    from app.documents.pdf_extractor import extract_pdf

    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(content)
            path = Path(handle.name)

        try:
            document = extract_pdf(str(path))
        except RuntimeError as error:
            # OCR engine missing: keep the file, but say so.
            with pymupdf.open(path) as pdf:
                pages = pdf.page_count
            document = DocumentResult(
                document_id="pending", filename=path.name, page_count=pages
            )
            return extract_medical_information(document), fv.Warning_(
                "ocr_unavailable", "blocking",
                f"{error} This PDF has no text layer and cannot be read.",
            )
        except ValueError as error:
            raise fv.UploadRejected(422, str(error)) from error
        except (pymupdf.FileDataError, RuntimeError, OSError) as error:
            raise fv.UploadRejected(
                422, "The PDF is corrupted or cannot be read."
            ) from error

        return extract_medical_information(document), None
    except pymupdf.FileDataError as error:
        raise fv.UploadRejected(422, "The PDF is corrupted or cannot be read.") from error
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


# ------------------------------------------------------ review / deletion


def acknowledge_identity(patient_id: str, file_id: str) -> dict[str, Any]:
    """The user confirms that a document with a different Patient ID is theirs."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT identity_status FROM patient_files WHERE patient_id = ? AND file_id = ?",
            (patient_id, file_id),
        ).fetchone()
        if row is None:
            raise FileError(404, "File not found for this patient.")
        if row["identity_status"] != "conflict":
            raise FileError(409, "This file has no unresolved Patient ID conflict.")
        conn.execute(
            "UPDATE patient_files SET identity_status = 'conflict_acknowledged', "
            "identity_ack_at = ? WHERE file_id = ?",
            (_now(), file_id),
        )
    return get_file(patient_id, file_id)  # type: ignore[return-value]


def delete_file(patient_id: str, file_id: str) -> None:
    """Remove a file that has never been used in an analysis."""
    with get_connection() as conn:
        if not conn.execute(
            "SELECT 1 FROM patient_files WHERE patient_id = ? AND file_id = ?",
            (patient_id, file_id),
        ).fetchone():
            raise FileError(404, "File not found for this patient.")
        used = conn.execute(
            "SELECT 1 FROM run_files WHERE file_id = ? LIMIT 1", (file_id,)
        ).fetchone()
        if used:
            raise FileError(
                409,
                "This file is part of an analysis and cannot be removed, "
                "because that would change the saved analysis history.",
            )
        conn.execute("DELETE FROM timeline_events WHERE file_id = ?", (file_id,))
        conn.execute("DELETE FROM patient_files WHERE file_id = ?", (file_id,))
    delete_upload(file_id)


# ------------------------------------------------- pre-analysis validation


def select_files_for_analysis(
    patient_id: str, file_ids: list[str] | None
) -> dict[str, Any]:
    """Decide which files go into an analysis and what needs review.

    * default: every file of the patient;
    * exact duplicates of an earlier upload are left out;
    * files with an unresolved Patient ID conflict or an unreadable document
      are *blocking*: the analysis must not start until the user resolves them.
    """
    files = list_files(patient_id)
    by_id = {f["file_id"]: f for f in files}

    if file_ids is not None:
        unknown = [fid for fid in file_ids if fid not in by_id]
        if unknown:
            raise FileError(404, f"File not found for this patient: {unknown[0]}")
        chosen = [by_id[fid] for fid in dict.fromkeys(file_ids)]
    else:
        chosen = list(reversed(files))  # oldest first

    selected: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    blocking: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    warnings: list[dict[str, Any]] = []

    for item in chosen:
        for warning in item["warnings"]:
            warnings.append({**warning, "file_id": item["file_id"], "filename": item["filename"]})

        if item["identity_status"] == "conflict":
            blocking.append(
                {
                    "file_id": item["file_id"], "filename": item["filename"],
                    "code": "patient_id_conflict",
                    "message": next(
                        (w["message"] for w in item["warnings"] if w["code"] == "patient_id_conflict"),
                        "Patient ID conflict.",
                    ),
                }
            )
            continue

        unresolved = [
            w for w in item["warnings"]
            if w["blocking"] and w["code"] != "patient_id_conflict"
        ]
        if unresolved:
            blocking.append(
                {
                    "file_id": item["file_id"], "filename": item["filename"],
                    "code": unresolved[0]["code"], "message": unresolved[0]["message"],
                }
            )
            continue

        if item["content_sha256"] in seen_hashes or (
            item["duplicate_of"] and item["duplicate_of"]["file_id"] != item["file_id"]
        ):
            skipped.append({**item, "skip_reason": "Duplicate of an earlier upload."})
            continue

        seen_hashes.add(item["content_sha256"])
        selected.append(item)

    return {
        "selected": selected,
        "skipped": skipped,
        "blocking": blocking,
        "warnings": warnings,
        "can_proceed": not blocking and bool(selected),
    }
