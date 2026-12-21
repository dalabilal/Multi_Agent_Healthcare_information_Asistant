"""Persisted, source-linked findings (the basis of the Evidence Explorer).

A finding is one fact with its provenance: file, page, excerpt, confidence
and a verification status. Findings are append-only; a later analysis never
rewrites an earlier finding.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.db import get_connection
from shared.schemas import DocumentResult, XRayResult

# Verification statuses shown to the user.
VERIFIED = "verified_from_source"
UNCERTAIN = "extracted_with_uncertainty"
UNVERIFIED = "not_independently_verified"
MODEL_PREDICTION = "model_prediction"
NOT_EVALUATED = "not_evaluated"

VERIFICATION_LABELS = {
    VERIFIED: "Verified from source",
    UNCERTAIN: "Extracted with uncertainty",
    UNVERIFIED: "Not independently verified",
    MODEL_PREDICTION: "Model prediction",
    NOT_EVALUATED: "Not evaluated",
}

CATEGORIES = {
    "medication",
    "condition",
    "allergy",
    "medical_history",
    "lab_result",
    "clinical_finding",
    "exam_date",
    "xray_prediction",
    "drug_interaction",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_finding(
    conn: sqlite3.Connection,
    *,
    patient_id: str,
    category: str,
    label: str,
    file_id: str | None = None,
    run_id: str | None = None,
    normalized_value: str | None = None,
    details: dict[str, Any] | None = None,
    page_number: int | None = None,
    excerpt: str | None = None,
    confidence: float | None = None,
    verification_status: str = UNVERIFIED,
    observed_date: str | None = None,
    date_source: str | None = None,
) -> str:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown finding category: {category}")
    finding_id = f"fnd_{uuid.uuid4().hex[:12]}"
    conn.execute(
        "INSERT INTO extracted_findings (finding_id, patient_id, file_id, run_id, "
        "category, label, normalized_value, details_json, page_number, excerpt, "
        "confidence, verification_status, observed_date, date_source, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            finding_id, patient_id, file_id, run_id, category, label,
            normalized_value, json.dumps(details or {}, ensure_ascii=False),
            page_number, excerpt, confidence, verification_status,
            observed_date, date_source, _now(),
        ),
    )
    return finding_id


def save_document_findings(
    conn: sqlite3.Connection,
    patient_id: str,
    file_id: str,
    document: DocumentResult,
    fallback_date: str,
) -> int:
    """Store every extracted item of one document. Returns the row count."""
    observed = document.exam_date or fallback_date[:10]
    source = "document_exam_date" if document.exam_date else "upload_date"
    count = 0

    def put(**kwargs: Any) -> None:
        nonlocal count
        add_finding(
            conn, patient_id=patient_id, file_id=file_id,
            observed_date=observed, date_source=source, **kwargs,
        )
        count += 1

    for item in document.medications:
        put(
            category="medication", label=item.value,
            normalized_value=item.normalized,
            details={
                "ingredient": item.normalized, "brand": item.brand,
                "dose": item.dose, "frequency": item.frequency,
                "route": item.route, "status": item.status or "active",
                "original": item.value,
            },
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    for item in document.conditions:
        put(
            category="condition", label=item.value, normalized_value=item.value.lower(),
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    for item in document.allergies:
        put(
            category="allergy", label=item.value,
            normalized_value=item.normalized or item.value.lower(),
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    for item in document.medical_history:
        put(
            category="medical_history", label=item.value,
            normalized_value=item.value.lower(),
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    for item in document.findings:
        put(
            category="clinical_finding", label=item.value,
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    for lab in document.lab_values:
        put(
            category="lab_result", label=lab.name, normalized_value=lab.value,
            details={
                "value": lab.value, "unit": lab.unit,
                "reference_range": lab.reference_range, "flag": lab.flag,
            },
            page_number=lab.source_page, excerpt=lab.excerpt,
            confidence=lab.confidence, verification_status=lab.verification_status,
        )

    for item in document.exam_dates:
        put(
            category="exam_date", label=item.value, normalized_value=item.value,
            details={"label": item.normalized},
            page_number=item.source_page, excerpt=item.excerpt,
            confidence=item.confidence, verification_status=item.verification_status,
        )

    return count


def save_xray_findings(
    conn: sqlite3.Connection,
    patient_id: str,
    run_id: str,
    file_id: str | None,
    xray: XRayResult,
    top_n: int = 5,
) -> None:
    """Top model scores are stored as *model predictions*, never as facts."""
    top = sorted(xray.labels, key=lambda item: item.score, reverse=True)[:top_n]
    for item in top:
        add_finding(
            conn, patient_id=patient_id, file_id=file_id, run_id=run_id,
            category="xray_prediction", label=item.label,
            normalized_value=f"{item.score:.4f}",
            details={
                "score": item.score, "model": xray.model_name,
                "model_version": xray.model_version,
            },
            excerpt=(
                f"{xray.model_name} model output for {item.label}: "
                f"{item.score * 100:.1f}% (not a diagnosis)"
            ),
            verification_status=MODEL_PREDICTION,
            observed_date=_now()[:10], date_source="analysis_date",
        )


def save_interaction_findings(
    conn: sqlite3.Connection,
    patient_id: str,
    run_id: str,
    interactions: list[dict[str, Any]],
) -> None:
    for item in interactions:
        status = item.get("evaluation_status")
        found = status == "interaction_found"
        add_finding(
            conn, patient_id=patient_id, run_id=run_id, category="drug_interaction",
            label=f"{item['drug_a']} + {item['drug_b']}",
            normalized_value=status,
            details={
                "evaluation_status": status, "severity": item.get("severity"),
                "description": item.get("description"),
                "sources": item.get("sources", []),
            },
            excerpt=item.get("description"),
            verification_status=VERIFIED if found else NOT_EVALUATED if status == "not_evaluated" else UNVERIFIED,
            observed_date=_now()[:10], date_source="analysis_date",
        )


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    status = row["verification_status"]
    return {
        "finding_id": row["finding_id"],
        "patient_id": row["patient_id"],
        "file_id": row["file_id"],
        "filename": row["original_filename"] if "original_filename" in row.keys() else None,
        "run_id": row["run_id"],
        "category": row["category"],
        "label": row["label"],
        "normalized_value": row["normalized_value"],
        "details": json.loads(row["details_json"] or "{}"),
        "page_number": row["page_number"],
        "excerpt": row["excerpt"],
        "confidence": row["confidence"],
        "verification_status": status,
        "verification_label": VERIFICATION_LABELS.get(status, status),
        "observed_date": row["observed_date"],
        "date_source": row["date_source"],
        "created_at": row["created_at"],
    }


def list_findings(
    patient_id: str,
    category: str | None = None,
    file_id: str | None = None,
    run_id: str | None = None,
    include_unreviewed: bool = False,
) -> list[dict[str, Any]]:
    """Findings of ONE patient (the patient filter is not optional).

    Findings from a document whose Patient ID conflicts with the selected
    patient are hidden until the user reviews it (acknowledges or removes it).
    """
    query = (
        "SELECT e.*, f.original_filename FROM extracted_findings e "
        "LEFT JOIN patient_files f ON f.file_id = e.file_id "
        "WHERE e.patient_id = ?"
    )
    params: list[Any] = [patient_id]
    if not include_unreviewed:
        query += " AND (f.identity_status IS NULL OR f.identity_status != 'conflict')"
    if category:
        query += " AND e.category = ?"
        params.append(category)
    if file_id:
        query += " AND e.file_id = ?"
        params.append(file_id)
    if run_id:
        query += " AND e.run_id = ?"
        params.append(run_id)
    query += " ORDER BY e.observed_date DESC, e.created_at DESC, e.finding_id"

    with get_connection() as conn:
        return [_row_to_dict(r) for r in conn.execute(query, params)]


def get_finding(patient_id: str, finding_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT e.*, f.original_filename FROM extracted_findings e "
            "LEFT JOIN patient_files f ON f.file_id = e.file_id "
            "WHERE e.patient_id = ? AND e.finding_id = ?",
            (patient_id, finding_id),
        ).fetchone()
    return _row_to_dict(row) if row else None
