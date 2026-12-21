"""Patient Case Overview built only from saved data and analysis results."""

from __future__ import annotations

from typing import Any

from app.database.db import get_connection
from app.drugs.normalizer import parse_medication
from app.services import (
    analysis_service,
    change_detection,
    findings_service,
    patient_file_service,
)
from app.services.patient_context import get_latest_report_for_patient
from app.services.patient_service import get_patient, get_patient_record


def _latest_labs(patient_id: str) -> list[dict[str, Any]]:
    labs = findings_service.list_findings(patient_id, category="lab_result")
    by_name: dict[str, list[dict[str, Any]]] = {}
    for lab in labs:
        by_name.setdefault(lab["label"], []).append(lab)

    out = []
    for name, items in sorted(by_name.items()):
        items.sort(key=lambda i: (i["observed_date"] or "", i["created_at"]), reverse=True)
        latest = items[0]
        previous = next(
            (i for i in items[1:] if i["file_id"] != latest["file_id"]), None
        )
        entry = {
            "name": name,
            "value": latest["details"].get("value"),
            "unit": latest["details"].get("unit"),
            # A range is shown only when the document itself provided it.
            "reference_range": latest["details"].get("reference_range"),
            "flag": latest["details"].get("flag"),
            "date": latest["observed_date"],
            "date_source": latest["date_source"],
            "filename": latest["filename"], "file_id": latest["file_id"],
            "page": latest["page_number"], "finding_id": latest["finding_id"],
            "previous": None,
        }
        if previous:
            change = change_detection.compare_lab(previous, latest, latest["file_id"])
            entry["previous"] = {**(change["previous"] or {}), "comparison": change["change_type"],
                                 "message": change["message"],
                                 "difference": (change["current"] or {}).get("difference")}
        out.append(entry)
    return out


def get_overview(patient_id: str) -> dict[str, Any] | None:
    profile = get_patient(patient_id)
    if profile is None:
        return None

    files = patient_file_service.list_files(patient_id)
    meds = findings_service.list_findings(patient_id, category="medication")
    saved_ingredients = {
        parse_medication(m).ingredient or m.casefold() for m in profile.medications
    }

    doc_meds = []
    for m in meds:
        ingredient = m["details"].get("ingredient") or m["label"].casefold()
        status = m["details"].get("status", "active")
        doc_meds.append({
            "label": m["label"], "ingredient": ingredient, "status": status,
            "dose": m["details"].get("dose"), "frequency": m["details"].get("frequency"),
            "date": m["observed_date"], "filename": m["filename"], "file_id": m["file_id"],
            "page": m["page_number"], "finding_id": m["finding_id"],
            "in_saved_profile": ingredient in saved_ingredients,
            "verification_status": m["verification_status"],
            # Never assume a documented medication is still taken.
            "basis": "Mentioned in a document; not confirmed as current"
            if status == "active" else "Documented as stopped/discontinued (historical)",
        })

    conditions_docs = findings_service.list_findings(patient_id, category="condition")
    allergies_docs = findings_service.list_findings(patient_id, category="allergy")
    saved_cond = {c.casefold() for c in profile.medical_conditions}

    latest_xray = None
    preds = findings_service.list_findings(patient_id, category="xray_prediction")
    if preds:
        run_id = preds[0]["run_id"]
        top = [p for p in preds if p["run_id"] == run_id]
        top.sort(key=lambda p: -float(p["normalized_value"] or 0))
        latest_xray = {
            "run_id": run_id, "file_id": top[0]["file_id"], "filename": top[0]["filename"],
            "date": top[0]["observed_date"],
            "top_scores": [{"label": p["label"], "score": float(p["normalized_value"] or 0)}
                           for p in top[:3]],
            "note": "Model scores are not diagnoses or calibrated probabilities.",
        }

    report = get_latest_report_for_patient(patient_id)
    drug_alerts = {"report_id": None, "found": [], "not_evaluated": 0, "no_interaction_found": 0}
    if report:
        drug_alerts["report_id"] = report.report_id
        for d in report.drug_interactions:
            if d.evaluation_status == "interaction_found":
                drug_alerts["found"].append(d.model_dump(mode="json"))
            elif d.evaluation_status == "not_evaluated":
                drug_alerts["not_evaluated"] += 1
            elif d.evaluation_status == "no_interaction_found":
                drug_alerts["no_interaction_found"] += 1

    changes = change_detection.list_changes(patient_id)
    pending = [c for c in changes if c["status"] == "pending"]
    uncertain = [
        f for cat in ("medication", "condition", "lab_result", "allergy")
        for f in findings_service.list_findings(patient_id, category=cat)
        if f["verification_status"] != "verified_from_source"
    ]
    identity_issues = [
        {"file_id": f["file_id"], "filename": f["filename"], "status": f["identity_status"]}
        for f in files if f["kind"] == "document" and f["identity_status"] != "verified"
    ]

    return {
        "patient": (
            get_patient_record(patient_id) or profile
        ).model_dump(mode="json"),
        "file_counts": {
            "documents": sum(f["kind"] == "document" for f in files),
            "xrays": sum(f["kind"] == "xray" for f in files),
        },
        "medications": {
            "current_saved": profile.medications,
            "mentioned_in_documents": [m for m in doc_meds if m["status"] == "active"],
            "historical": [m for m in doc_meds if m["status"] == "discontinued"],
            "note": "'Current' means the saved profile. Medications found in documents "
                    "are not assumed active until you confirm them.",
        },
        "allergies": {
            "saved": profile.allergies,
            "mentioned_in_documents": [
                {"label": a["label"], "filename": a["filename"], "page": a["page_number"],
                 "in_saved_profile": a["label"].casefold() in {x.casefold() for x in profile.allergies}}
                for a in allergies_docs
            ],
        },
        "conditions": {
            "saved": profile.medical_conditions,
            "mentioned_in_documents": [
                {"label": c["label"], "filename": c["filename"], "page": c["page_number"],
                 "date": c["observed_date"], "uncertain": c["verification_status"] != "verified_from_source",
                 "in_saved_profile": c["label"].casefold() in saved_cond}
                for c in conditions_docs
            ],
        },
        "medical_history": profile.medical_history,
        "latest_labs": _latest_labs(patient_id),
        "latest_xray": latest_xray,
        "drug_interactions": drug_alerts,
        "recent_changes": changes[:10],
        "analyses": analysis_service.get_patient_runs(patient_id)[:5],
        "pending_reviews": {
            "pending_changes": len(pending),
            "uncertain_findings": len(uncertain),
            "identity_not_verified": identity_issues,
        },
    }
