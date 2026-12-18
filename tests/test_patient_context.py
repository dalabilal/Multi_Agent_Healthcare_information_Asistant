from app.config import settings
from app.database.db import init_db, get_connection
from app.services.patient_context import get_latest_report_for_patient
from shared.schemas import FinalReport, PatientProfile


def seed_patient(patient_id: str):
    patient = PatientProfile(
        patient_id=patient_id,
        age=60,
        medications=["Aspirin"],
    )

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO patients (patient_id, profile_json, created_at)
            VALUES (?, ?, ?)
            """,
            (patient_id, patient.model_dump_json(), "2026-12-18T00:00:00"),
        )


def seed_report(
    patient_id: str,
    report_id: str,
    run_id: str,
    status: str,
    created_at: str,
):
    report = FinalReport(
        report_id=report_id,
        patient_id=patient_id,
        patient_summary=f"Summary for {report_id}",
    )

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO runs (
                run_id, patient_id, status, state_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                patient_id,
                status,
                "{}",
                created_at,
                created_at,
            ),
        )

        conn.execute(
            """
            INSERT INTO reports (
                report_id, run_id, patient_id, report_json, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                report_id,
                run_id,
                patient_id,
                report.model_dump_json(),
                created_at,
            ),
        )


def setup_database(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_path",
        str(tmp_path / "patient_context_test.db"),
    )
    init_db()


def test_returns_latest_completed_report_for_patient(tmp_path, monkeypatch):
    setup_database(tmp_path, monkeypatch)
    seed_patient("patient_1")

    seed_report(
        "patient_1", "report_old", "run_old",
        "completed", "2026-12-16T10:00:00",
    )
    seed_report(
        "patient_1", "report_latest", "run_latest",
        "completed", "2026-12-18T10:00:00",
    )
    seed_report(
        "patient_1", "report_running", "run_running",
        "running", "2026-12-19T10:00:00",
    )

    report = get_latest_report_for_patient("patient_1")

    assert report is not None
    assert report.report_id == "report_latest"


def test_does_not_return_another_patients_report(tmp_path, monkeypatch):
    setup_database(tmp_path, monkeypatch)
    seed_patient("patient_1")
    seed_patient("patient_2")

    seed_report(
        "patient_2", "report_patient_2", "run_patient_2",
        "completed", "2026-12-18T10:00:00",
    )

    report = get_latest_report_for_patient("patient_1")

    assert report is None


def test_returns_none_when_patient_has_no_completed_report(
    tmp_path, monkeypatch
):
    setup_database(tmp_path, monkeypatch)
    seed_patient("patient_1")

    seed_report(
        "patient_1", "report_running", "run_running",
        "running", "2026-12-18T10:00:00",
    )

    report = get_latest_report_for_patient("patient_1")

    assert report is None