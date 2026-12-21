"""Compare newly extracted information with the patient's earlier records.

Nothing here changes the patient profile. Differences are stored as
*proposals* (``detected_changes``) that the user accepts or dismisses.
A changed value never produces a diagnosis; it is only reported as a change.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.db import get_connection
from app.drugs.normalizer import parse_medication
from app.services import timeline_service
from app.services.patient_service import clean_list, save_profile
from shared.schemas import PatientProfile


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _num(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _change(category, change_type, subject, message, previous=None, current=None,
            file_id=None, status="pending") -> dict[str, Any]:
    return {
        "category": category, "change_type": change_type, "subject": subject,
        "message": message, "previous": previous, "current": current,
        "file_id": file_id, "status": status,
    }


# ----------------------------------------------------------- medications


def _profile_medications(profile: PatientProfile) -> dict[str, dict[str, Any]]:
    meds: dict[str, dict[str, Any]] = {}
    for text in profile.medications:
        parsed = parse_medication(text)
        if parsed.is_medication and parsed.ingredient:
            meds.setdefault(
                parsed.ingredient,
                {"ingredient": parsed.ingredient, "dose": parsed.dose,
                 "frequency": parsed.frequency, "original": text},
            )
    return meds


def reconcile_medications(
    profile: PatientProfile,
    document_meds: list[dict[str, Any]],
    file_id: str | None,
    prior_documents: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Medication reconciliation of one document.

    The baseline is the saved profile, plus the latest earlier document
    mention of any medication the profile does not list (so a dose change
    between two reports is found even if the profile was never updated).
    """
    changes: list[dict[str, Any]] = []
    saved = _profile_medications(profile)
    for ingredient, prior in (prior_documents or {}).items():
        saved.setdefault(ingredient, {**prior, "basis": "earlier document"})

    by_ingredient: dict[str, list[dict[str, Any]]] = {}
    for med in document_meds:
        ingredient = med.get("ingredient") or med.get("normalized")
        if ingredient:
            by_ingredient.setdefault(ingredient, []).append(med)

    for ingredient, entries in by_ingredient.items():
        active = [m for m in entries if (m.get("status") or "active") == "active"]
        stopped = [m for m in entries if m.get("status") == "discontinued"]
        cur = {k: (active or entries)[0].get(k) for k in ("original", "dose", "frequency", "route")}

        # Duplicate active ingredient written two ways (e.g. brand + generic).
        distinct = {(m.get("dose"), m.get("frequency")) for m in active}
        if len(active) > 1 and len(distinct) == 1:
            changes.append(_change(
                "medication", "duplicate_ingredient", ingredient,
                f"{ingredient} is listed {len(active)} times in this document "
                "(possibly as brand and generic names).",
                current={"entries": [m.get("original") for m in active]}, file_id=file_id))
        elif len(distinct) > 1:
            changes.append(_change(
                "medication", "conflicting_information", ingredient,
                f"The document lists {ingredient} with different doses or "
                "frequencies. Review which is correct.",
                current={"entries": [m.get("original") for m in active]}, file_id=file_id))

        if stopped and ingredient in saved:
            changes.append(_change(
                "medication", "possible_discontinued", ingredient,
                f"The document marks {ingredient} as stopped/discontinued, but it is "
                "in the saved medication list.",
                previous=saved[ingredient], current=cur, file_id=file_id))
            continue
        if stopped and not active:
            continue

        if ingredient not in saved:
            changes.append(_change(
                "medication", "new_medication", ingredient,
                f"{ingredient} is mentioned in the document but is not in the saved "
                "medication list.", current=cur, file_id=file_id))
            continue

        prev = saved[ingredient]
        if (cur["dose"] and prev["dose"] and cur["dose"] != prev["dose"]) or (
            cur["frequency"] and prev["frequency"] and cur["frequency"] != prev["frequency"]
        ):
            changes.append(_change(
                "medication", "dose_change", ingredient,
                f"{ingredient}: saved "
                f"'{' '.join(x for x in (prev['dose'], prev['frequency']) if x) or 'no dose recorded'}'"
                f" vs document "
                f"'{' '.join(x for x in (cur['dose'], cur['frequency']) if x) or 'no dose recorded'}'.",
                previous=prev, current=cur, file_id=file_id))
        else:
            changes.append(_change(
                "medication", "previously_recorded", ingredient,
                f"{ingredient} was already recorded.", previous=prev, current=cur,
                file_id=file_id, status="informational"))

    # Saved medications that a document with a medication list does not mention.
    if by_ingredient:
        for ingredient, prev in saved.items():
            if ingredient not in by_ingredient:
                changes.append(_change(
                    "medication", "possible_discontinued", ingredient,
                    f"{ingredient} is in the saved list but not in this document's "
                    "medication list. It may have been discontinued, or the list may "
                    "be incomplete.", previous=prev, file_id=file_id))
    return changes


# ------------------------------------------------------------------ labs


def compare_lab(prev: dict[str, Any], cur: dict[str, Any], file_id: str | None) -> dict[str, Any]:
    name = cur["label"]
    pd_, cd = prev["details"], cur["details"]
    pv, cv = _num(pd_.get("value")), _num(cd.get("value"))
    previous = {"value": pd_.get("value"), "unit": pd_.get("unit"),
                "date": prev["observed_date"], "filename": prev.get("filename"),
                "finding_id": prev["finding_id"]}
    current = {"value": cd.get("value"), "unit": cd.get("unit"),
               "date": cur["observed_date"], "filename": cur.get("filename"),
               "finding_id": cur["finding_id"],
               "reference_range": cd.get("reference_range"), "flag": cd.get("flag")}

    if pv is None or cv is None:
        return _change("lab", "not_comparable", name,
                       f"{name}: values are not numeric and cannot be compared.",
                       previous, current, file_id, "informational")
    if (pd_.get("unit") or "").lower() != (cd.get("unit") or "").lower():
        return _change("lab", "not_comparable", name,
                       f"{name}: units differ ({pd_.get('unit') or 'none'} vs "
                       f"{cd.get('unit') or 'none'}); not compared.",
                       previous, current, file_id, "informational")

    diff = round(cv - pv, 6)
    current["difference"] = diff
    if diff == 0:
        return _change("lab", "unchanged", name, f"{name} is unchanged ({cv:g}).",
                       previous, current, file_id, "informational")
    return _change("lab", "lab_value_changed", name,
                   f"{name} changed from {pv:g} to {cv:g} {cd.get('unit') or ''} "
                   f"({'+' if diff > 0 else ''}{diff:g}).".replace("  ", " "),
                   previous, current, file_id, "informational")


def _findings(conn, patient_id, category, file_id=None):
    from app.services.findings_service import _row_to_dict
    q = ("SELECT e.*, f.original_filename FROM extracted_findings e "
         "LEFT JOIN patient_files f ON f.file_id = e.file_id "
         "WHERE e.patient_id = ? AND e.category = ?")
    p: list[Any] = [patient_id, category]
    if file_id:
        q += " AND e.file_id = ?"; p.append(file_id)
    return [_row_to_dict(r) for r in conn.execute(q + " ORDER BY e.observed_date, e.created_at", p)]


def detect_for_file(conn: sqlite3.Connection, profile: PatientProfile, file_id: str) -> list[dict[str, Any]]:
    """All differences between one file and what was known before it."""
    pid = profile.patient_id
    new = {c: _findings(conn, pid, c, file_id) for c in
           ("medication", "condition", "allergy", "lab_result")}
    changes: list[dict[str, Any]] = []

    this_date = (new["medication"][0]["observed_date"] if new["medication"] else None) or "9999"
    prior: dict[str, dict[str, Any]] = {}
    earlier = [
        f for f in _findings(conn, pid, "medication")
        if f["file_id"] != file_id and (f["observed_date"] or "") <= this_date
    ]
    for f in sorted(earlier, key=lambda x: (x["observed_date"] or "", x["created_at"])):
        ingredient = f["details"].get("ingredient")
        if not ingredient:
            continue
        if f["details"].get("status") == "discontinued":
            prior.pop(ingredient, None)
        else:
            prior[ingredient] = {
                "ingredient": ingredient, "dose": f["details"].get("dose"),
                "frequency": f["details"].get("frequency"), "original": f["label"],
                "filename": f.get("filename"),
            }
    changes += reconcile_medications(
        profile, [{**f["details"], "original": f["label"]} for f in new["medication"]],
        file_id, prior)

    known_conditions = {c.casefold() for c in profile.medical_conditions}
    for f in _findings(conn, pid, "condition"):
        if f["file_id"] != file_id:
            known_conditions.add(f["label"].casefold())
    for f in new["condition"]:
        if f["label"].casefold() in known_conditions:
            changes.append(_change("condition", "previously_recorded", f["label"],
                f"{f['label']} was already recorded.", file_id=file_id, status="informational"))
        else:
            changes.append(_change("condition", "new_finding", f["label"],
                f"New condition mentioned: {f['label']}"
                + (" (uncertain wording)" if f["verification_status"] == "extracted_with_uncertainty" else "")
                + ".", current={"date": f["observed_date"], "page": f["page_number"]},
                file_id=file_id))

    known_allergies = {a.casefold() for a in profile.allergies}
    for f in new["allergy"]:
        if f["normalized_value"] != "nkda" and f["label"].casefold() not in known_allergies:
            changes.append(_change("allergy", "new_finding", f["label"],
                f"New allergy mentioned: {f['label']}.", file_id=file_id))
        elif f["normalized_value"] == "nkda" and profile.allergies:
            changes.append(_change("allergy", "conflicting_information", "allergies",
                "The document states no known allergies but allergies are saved.",
                previous={"allergies": profile.allergies}, file_id=file_id))

    # Labs: compare with the most recent earlier value for the same test.
    others = [f for f in _findings(conn, pid, "lab_result") if f["file_id"] != file_id]
    for lab in new["lab_result"]:
        candidates = [o for o in others if o["label"] == lab["label"]]
        candidates.sort(key=lambda o: (o["observed_date"] or "", o["created_at"]))
        if candidates:
            changes.append(compare_lab(candidates[-1], lab, file_id))
        else:
            changes.append(_change("lab", "new_finding", lab["label"],
                f"First recorded {lab['label']}: {lab['details'].get('value')} "
                f"{lab['details'].get('unit') or ''}".strip() + ".",
                current={"value": lab["details"].get("value"),
                         "unit": lab["details"].get("unit"), "date": lab["observed_date"]},
                file_id=file_id, status="informational"))
    return changes


def store_changes(
    conn: sqlite3.Connection, patient_id: str, run_id: str | None,
    changes: list[dict[str, Any]], file_names: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    stored = []
    for ch in changes:
        change_id = f"chg_{uuid.uuid4().hex[:12]}"
        conn.execute(
            "INSERT INTO detected_changes (change_id, patient_id, run_id, file_id, "
            "category, change_type, subject, previous_json, current_json, message, "
            "status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (change_id, patient_id, run_id, ch["file_id"], ch["category"],
             ch["change_type"], ch["subject"],
             json.dumps(ch["previous"]) if ch["previous"] is not None else None,
             json.dumps(ch["current"]) if ch["current"] is not None else None,
             ch["message"], ch["status"], _now()))
        stored.append({**ch, "change_id": change_id})

        if ch["category"] == "medication" and ch["change_type"] in {
                "new_medication", "dose_change", "possible_discontinued"}:
            timeline_service.add_event(
                conn, patient_id=patient_id, event_type="medication_change",
                title=f"Medication: {ch['change_type'].replace('_', ' ')} – {ch['subject']}",
                description=ch["message"], source_type="change", source_id=change_id,
                run_id=run_id, file_id=ch["file_id"], dedupe_key=f"chg:{change_id}")
        elif ch["category"] in {"condition", "allergy"} and ch["change_type"] == "new_finding":
            timeline_service.add_event(
                conn, patient_id=patient_id, event_type="condition_new",
                title=f"New {ch['category']} in document: {ch['subject']}",
                description=ch["message"], date_source="document_exam_date",
                event_date=(ch.get("current") or {}).get("date"),
                source_type="change", source_id=change_id, run_id=run_id,
                file_id=ch["file_id"], dedupe_key=f"chg:{change_id}")
    return stored


def list_changes(patient_id: str, status: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
    q = ("SELECT c.*, f.original_filename FROM detected_changes c "
         "LEFT JOIN patient_files f ON f.file_id = c.file_id WHERE c.patient_id = ?")
    p: list[Any] = [patient_id]
    if status:
        q += " AND c.status = ?"; p.append(status)
    if run_id:
        q += " AND c.run_id = ?"; p.append(run_id)
    q += " ORDER BY c.created_at DESC, c.change_id"
    with get_connection() as conn:
        rows = conn.execute(q, p).fetchall()
    return [{
        "change_id": r["change_id"], "run_id": r["run_id"], "file_id": r["file_id"],
        "filename": r["original_filename"], "category": r["category"],
        "change_type": r["change_type"], "subject": r["subject"], "message": r["message"],
        "previous": json.loads(r["previous_json"]) if r["previous_json"] else None,
        "current": json.loads(r["current_json"]) if r["current_json"] else None,
        "status": r["status"], "created_at": r["created_at"], "resolved_at": r["resolved_at"],
    } for r in rows]


def resolve_change(patient_id: str, change_id: str, action: str) -> dict[str, Any] | None:
    """Accept (apply to the profile) or dismiss a proposed change."""
    if action not in {"accept", "dismiss"}:
        raise ValueError("action must be 'accept' or 'dismiss'")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM detected_changes WHERE patient_id = ? AND change_id = ?",
            (patient_id, change_id)).fetchone()
        if row is None:
            return None
        if row["status"] != "pending":
            raise ValueError("This change has already been resolved or is informational.")

        if action == "accept":
            prow = conn.execute("SELECT profile_json FROM patients WHERE patient_id = ?",
                                (patient_id,)).fetchone()
            profile = PatientProfile.model_validate_json(prow["profile_json"])
            cur = json.loads(row["current_json"] or "{}")
            kind, subject = row["change_type"], row["subject"]
            if row["category"] == "medication":
                meds = [m for m in profile.medications
                        if (parse_medication(m).ingredient or m.casefold()) != subject]
                if kind in {"new_medication", "dose_change"}:
                    meds.append(cur.get("original") or subject)
                profile.medications = clean_list(meds)
            elif row["category"] == "condition" and kind == "new_finding":
                profile.medical_conditions = clean_list(profile.medical_conditions + [subject])
            elif row["category"] == "allergy" and kind == "new_finding":
                profile.allergies = clean_list(profile.allergies + [subject])
            save_profile(conn, profile)

        status = "accepted" if action == "accept" else "dismissed"
        conn.execute("UPDATE detected_changes SET status = ?, resolved_at = ? WHERE change_id = ?",
                     (status, _now(), change_id))
        timeline_service.add_event(
            conn, patient_id=patient_id, event_type="change_resolved",
            title=f"Change {status}: {row['subject']}", description=row["message"],
            source_type="change", source_id=change_id)
    return next(c for c in list_changes(patient_id) if c["change_id"] == change_id)
