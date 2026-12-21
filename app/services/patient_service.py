
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from app.database.db import get_connection
from app.schemas.patient import PatientCreate, PatientUpdate
from app.services import timeline_service
from app.services.file_store import delete_upload
from shared.schemas import PatientProfile


class DuplicatePatientError(Exception):
    """A patient with the same name, age and sex already exists."""

    def __init__(self, existing_ids: list[str]):
        super().__init__("A matching patient already exists.")
        self.existing_ids = existing_ids


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_list(values: list[str] | None) -> list[str]:
    """Trim items, drop empty ones and remove case-insensitive duplicates."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for value in values or []:
        item = " ".join(str(value).split())
        if item and item.casefold() not in seen:
            seen.add(item.casefold())
            cleaned.append(item)
    return cleaned


def _generate_id(conn: sqlite3.Connection) -> str:
    while True:
        candidate = f"pat_{uuid.uuid4().hex[:12]}"
        if not conn.execute(
            "SELECT 1 FROM patients WHERE patient_id = ?", (candidate,)
        ).fetchone():
            return candidate


def find_possible_duplicates(
    conn: sqlite3.Connection, payload: PatientCreate
) -> list[str]:
    """Patients with identical name, age and sex (name required)."""
    if not payload.full_name:
        return []
    rows = conn.execute(
        "SELECT patient_id, profile_json FROM patients "
        "WHERE full_name = ? COLLATE NOCASE",
        (payload.full_name.strip(),),
    ).fetchall()
    matches = []
    for row in rows:
        profile = json.loads(row["profile_json"])
        if profile.get("age") == payload.age and (
            (profile.get("sex") or "").casefold() == (payload.sex or "").casefold()
        ):
            matches.append(row["patient_id"])
    return matches


def create_patient(
    payload: PatientCreate, *, allow_duplicate: bool = False
) -> PatientProfile:
    """Register a new patient with a freshly generated, permanent ID."""
    data = payload.model_dump()
    for field in ("medical_conditions", "medications", "allergies", "medical_history"):
        data[field] = clean_list(data[field])
    if data.get("full_name"):
        data["full_name"] = " ".join(data["full_name"].split())

    with get_connection() as conn:
        if not allow_duplicate:
            duplicates = find_possible_duplicates(conn, PatientCreate(**data))
            if duplicates:
                raise DuplicatePatientError(duplicates)

        patient = PatientProfile(patient_id=_generate_id(conn), **data)
        now = _now()
        conn.execute(
            "INSERT INTO patients (patient_id, profile_json, created_at, "
            "full_name, updated_at) VALUES (?, ?, ?, ?, ?)",
            (patient.patient_id, patient.model_dump_json(), now, patient.full_name, now),
        )
        timeline_service.add_event(
            conn,
            patient_id=patient.patient_id,
            event_type="patient_registered",
            title="Patient registered",
            event_date=now,
            source_type="patient",
            source_id=patient.patient_id,
            dedupe_key="registered",
        )
    return patient


def get_patient(patient_id: str) -> PatientProfile | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
    return PatientProfile.model_validate_json(row["profile_json"]) if row else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_patients(search: str | None = None) -> list[PatientProfile]:
    """All patients, newest first; optionally filtered by name or patient ID."""
    query = "SELECT profile_json FROM patients"
    params: list[str] = []
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        query += (
            " WHERE full_name LIKE ? ESCAPE '\\' COLLATE NOCASE"
            " OR patient_id LIKE ? ESCAPE '\\' COLLATE NOCASE"
        )
        params = [pattern, pattern]
    query += " ORDER BY created_at DESC, patient_id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [PatientProfile.model_validate_json(r["profile_json"]) for r in rows]


def update_patient(patient_id: str, payload: PatientUpdate) -> PatientProfile | None:
    """Edit profile fields. The patient ID is immutable."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
        if row is None:
            return None

        profile = PatientProfile.model_validate_json(row["profile_json"])
        changes = payload.model_dump(exclude_unset=True)
        for field in ("medical_conditions", "medications", "allergies", "medical_history"):
            if field in changes and changes[field] is not None:
                changes[field] = clean_list(changes[field])
            elif field in changes:
                del changes[field]
        profile = profile.model_copy(update=changes)
        PatientProfile.model_validate(profile.model_dump())  # re-validate

        save_profile(conn, profile)
        timeline_service.add_event(
            conn,
            patient_id=patient_id,
            event_type="profile_updated",
            title="Patient profile updated",
            description=", ".join(sorted(changes)) or None,
            source_type="patient",
            source_id=patient_id,
        )
    return profile


def save_profile(conn: sqlite3.Connection, profile: PatientProfile) -> None:
    """Persist a profile inside the caller's transaction."""
    conn.execute(
        "UPDATE patients SET profile_json = ?, full_name = ?, updated_at = ? "
        "WHERE patient_id = ?",
        (profile.model_dump_json(), profile.full_name, _now(), profile.patient_id),
    )


def delete_patient(patient_id: str) -> bool:
    """Delete a patient and everything that belongs to them.

    ``patient_files``, findings, changes and timeline rows cascade. Runs and
    reports predate the cascade rules, so they are removed explicitly (reports
    first, because they reference runs). Stored files are removed from disk
    only after the transaction has committed.
    """
    with get_connection() as conn:
        if not conn.execute(
            "SELECT 1 FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone():
            return False

        file_ids = [
            r["file_id"]
            for r in conn.execute(
                "SELECT file_id FROM patient_files WHERE patient_id = ?", (patient_id,)
            )
        ]
        run_ids = [
            r["run_id"]
            for r in conn.execute(
                "SELECT run_id FROM runs WHERE patient_id = ?", (patient_id,)
            )
        ]

        conn.execute("DELETE FROM reports WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM runs WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM patients WHERE patient_id = ?", (patient_id,))

    for file_id in file_ids:
        delete_upload(file_id)

    from app.services.artifact_store import delete_run_artifacts

    for run_id in run_ids:
        delete_run_artifacts(run_id)
    return True
