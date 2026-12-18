from shared.schemas import FinalReport
from app.database.db import get_connection


def get_latest_report_for_patient(
    patient_id: str,
) -> FinalReport | None:
    """Return the latest report belonging to a completed run for this patient."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT reports.report_json
            FROM reports
            INNER JOIN runs ON runs.run_id = reports.run_id
            WHERE reports.patient_id = ?
              AND runs.patient_id = ?
              AND runs.status = 'completed'
            ORDER BY reports.created_at DESC, reports.report_id DESC
            LIMIT 1
            """,
            (patient_id, patient_id),
        ).fetchone()

    if row is None:
        return None

    return FinalReport.model_validate_json(row["report_json"])
