
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from app.database.db import get_connection
from app.schemas.patient import PatientCreate, PatientResponse, PatientUpdate
from app.services import timeline_service
from app.services.file_store import delete_upload
from shared.schemas import PatientProfile


class DuplicatePatientError(Exception):
    """A patient with the same name, age and sex already exists."""

    def __init__(self, existing_ids: list[str]):
        super().__init__("A matching patient already exists.")
        self.existing_ids = existing_ids


class IdentityExistsError(Exception):
    """Another patient already has this identity number."""

    def __init__(self, existing_id: str):
        super().__init__("A patient with this identity number already exists.")
        self.existing_id = existing_id


class InvalidIdentityError(ValueError):
    """The identity number has an impossible format."""


# ----------------------------------------------------------- identity number
# The identity number is optional and unique, but it is NOT the primary key:
# it can be missing (newborn, unknown emergency patient), typed wrongly and
# corrected later, and it is sensitive. It lives in its own columns and never
# in profile_json, so reports, the PDF and the LLM never see it.

_NATIONAL_ID = re.compile(r"\d{5,12}")
_PASSPORT = re.compile(r"[A-Z0-9]{5,20}")


def normalize_identity(id_type: str | None, value: str | None) -> tuple[str | None, str | None]:
    """Return (id_type, normalized number), or (None, None) when there is none."""
    raw = re.sub(r"[\s\-./]", "", value or "")
    if not raw:
        return None, None
    id_type = id_type or "national_id"
    if id_type == "national_id":
        if not _NATIONAL_ID.fullmatch(raw):
            raise InvalidIdentityError("A national ID must contain 5 to 12 digits.")
        return id_type, raw
    raw = raw.upper()
    if not _PASSPORT.fullmatch(raw):
        raise InvalidIdentityError("A passport number must contain 5 to 20 letters or digits.")
    return id_type, raw


def mask_identity(value: str | None) -> str | None:
    """Show only the last 4 characters (the last 2 for very short numbers)."""
    if not value:
        return None
    keep = 4 if len(value) > 6 else 2
    return "•" * (len(value) - keep) + value[-keep:]


def _identity_owner(
    conn: sqlite3.Connection, id_type: str, number: str, exclude: str | None = None
) -> str | None:
    row = conn.execute(
        "SELECT patient_id FROM patients WHERE id_type = ? AND national_id = ? "
        "AND patient_id IS NOT ?",
        (id_type, number, exclude),
    ).fetchone()
    return row["patient_id"] if row else None


def to_response(
    profile: PatientProfile, id_type: str | None, number: str | None
) -> PatientResponse:
    return PatientResponse(
        **profile.model_dump(),
        id_type=id_type if number else None,
        national_id_masked=mask_identity(number),
    )


def get_patient_record(patient_id: str) -> PatientResponse | None:
    """The patient for API responses (identity number masked)."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json, id_type, national_id FROM patients WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
    if row is None:
        return None
    return to_response(
        PatientProfile.model_validate_json(row["profile_json"]), row["id_type"], row["national_id"]
    )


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
) -> PatientResponse:
    """Register a new patient with a freshly generated, permanent ID."""
    data = payload.model_dump()
    id_type, number = normalize_identity(data.pop("id_type"), data.pop("national_id"))
    for field in ("medical_conditions", "medications", "allergies", "medical_history"):
        data[field] = clean_list(data[field])
    if data.get("full_name"):
        data["full_name"] = " ".join(data["full_name"].split())

    with get_connection() as conn:
        # A matching identity number is a certain duplicate: it cannot be overridden.
        if number and (owner := _identity_owner(conn, id_type, number)):
            raise IdentityExistsError(owner)
        if not allow_duplicate:
            duplicates = find_possible_duplicates(conn, PatientCreate(**data))
            if duplicates:
                raise DuplicatePatientError(duplicates)

        patient = PatientProfile(patient_id=_generate_id(conn), **data)
        now = _now()
        try:
            conn.execute(
                "INSERT INTO patients (patient_id, profile_json, created_at, "
                "full_name, updated_at, id_type, national_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (patient.patient_id, patient.model_dump_json(), now, patient.full_name, now,
                 id_type, number),
            )
        except sqlite3.IntegrityError:  # saved by someone else a moment ago
            raise IdentityExistsError(_identity_owner(conn, id_type, number) or "")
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
    return to_response(patient, id_type, number)


def get_patient(patient_id: str) -> PatientProfile | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
    return PatientProfile.model_validate_json(row["profile_json"]) if row else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_patients(search: str | None = None) -> list[PatientResponse]:
    """All patients, newest first; optionally filtered by name or patient ID.

    An identity number matches only when it is typed in full (no partial
    matching, so numbers cannot be guessed digit by digit).
    """
    query = "SELECT profile_json, id_type, national_id FROM patients"
    params: list[str] = []
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        number = re.sub(r"[\s\-./]", "", search).upper()
        query += (
            " WHERE full_name LIKE ? ESCAPE '\\' COLLATE NOCASE"
            " OR patient_id LIKE ? ESCAPE '\\' COLLATE NOCASE"
            " OR national_id = ?"
        )
        params = [pattern, pattern, number]
    query += " ORDER BY created_at DESC, patient_id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [
        to_response(PatientProfile.model_validate_json(r["profile_json"]), r["id_type"], r["national_id"])
        for r in rows
    ]


def update_patient(patient_id: str, payload: PatientUpdate) -> PatientResponse | None:
    """Edit profile fields. The patient ID is immutable."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json, id_type, national_id FROM patients WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
        if row is None:
            return None

        profile = PatientProfile.model_validate_json(row["profile_json"])
        changes = payload.model_dump(exclude_unset=True)
        id_type, number = row["id_type"], row["national_id"]
        identity_changed = "national_id" in changes or "id_type" in changes
        if identity_changed:
            new_type = changes.pop("id_type", None) or id_type
            if "national_id" in changes:
                id_type, number = normalize_identity(new_type, changes.pop("national_id"))
            elif number:  # only the type changed: re-check the stored number
                id_type, number = normalize_identity(new_type, number)
            if number and (owner := _identity_owner(conn, id_type, number, exclude=patient_id)):
                raise IdentityExistsError(owner)
            conn.execute(
                "UPDATE patients SET id_type = ?, national_id = ? WHERE patient_id = ?",
                (id_type if number else None, number, patient_id),
            )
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
            description=", ".join(
                sorted([*changes, *(["identity number"] if identity_changed else [])])
            ) or None,
            source_type="patient",
            source_id=patient_id,
        )
    return to_response(profile, id_type, number)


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
