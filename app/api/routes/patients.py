import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

from app.database.db import get_connection
from app.schemas.patient import PatientCreate
from shared.schemas import PatientProfile

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("", response_model=PatientProfile, status_code=status.HTTP_201_CREATED)
def create_patient(payload: PatientCreate) -> PatientProfile:
    patient = PatientProfile(
        patient_id=f"pat_{uuid.uuid4().hex[:12]}",
        **payload.model_dump(),
    )
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO patients (patient_id, profile_json, created_at) VALUES (?, ?, ?)",
            (
                patient.patient_id,
                patient.model_dump_json(),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    return patient


@router.get("/{patient_id}", response_model=PatientProfile)
def get_patient(patient_id: str) -> PatientProfile:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return PatientProfile.model_validate_json(row["profile_json"])
