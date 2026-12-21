
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agents.report_agent import run_report_agent
from app.config import settings
from app.database.db import get_connection
from app.services import (
    artifact_store,
    change_detection,
    findings_service,
    run_progress,
    timeline_service,
)
from app.workflows import graph
from app.workflows.state import WorkflowState, initial_state
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    ChangeRecord,
    ReportInputFile,
    DocumentResult,
    DrugInteraction,
    EvidenceItem,
    FinalReport,
    PatientProfile,
    XRayResult,
)

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- database helpers ----------


def get_patient(patient_id: str) -> PatientProfile | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT profile_json FROM patients WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()

    return PatientProfile.model_validate_json(row["profile_json"]) if row else None


def create_run(patient_id: str | None, file_ids: list[str] | None = None) -> str:
    """Create a NEW run (never reuses or overwrites an earlier one)."""
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    now = _now()

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO runs (run_id, patient_id, status, state_json, "
            "created_at, updated_at, started_at) VALUES (?, ?, 'pending', '{}', ?, ?, ?)",
            (run_id, patient_id, now, now, now),
        )
        for file_id in file_ids or []:
            conn.execute(
                "INSERT INTO run_files (run_id, file_id) VALUES (?, ?)",
                (run_id, file_id),
            )

    return run_id


def update_run(
    run_id: str,
    status: str,
    details: dict[str, Any] | None = None,
) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, state_json = ?, updated_at = ?, "
            "completed_at = CASE WHEN ? IN ('completed', 'failed') THEN ? "
            "ELSE completed_at END WHERE run_id = ?",
            (status, json.dumps(details or {}), _now(), status, _now(), run_id),
        )


def _run_row(row, include_detail: bool = False) -> dict[str, Any]:
    details = json.loads(row["state_json"] or "{}")
    data = {
        "run_id": row["run_id"],
        "patient_id": row["patient_id"],
        "status": row["status"],
        "report_id": details.get("report_id"),
        "completed_agents": details.get("completed_agents", []),
        "skipped_agents": details.get("skipped_agents", []),
        "failed_agents": details.get("failed_agents", []),
        "error": details.get("error"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    with get_connection() as conn:
        files = conn.execute(
            "SELECT f.file_id, f.original_filename AS filename, f.kind "
            "FROM run_files r JOIN patient_files f ON f.file_id = r.file_id "
            "WHERE r.run_id = ? ORDER BY f.uploaded_at",
            (row["run_id"],),
        ).fetchall()
    data["input_files"] = [dict(f) for f in files]
    data["agents"] = run_progress.list_agents(row["run_id"])
    data["completed_at"] = row["completed_at"] if "completed_at" in row.keys() else None
    return data


def get_run(run_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()

    return _run_row(row) if row else None


def get_patient_runs(patient_id: str) -> list[dict[str, Any]]:
    """Return all analysis runs belonging to a patient, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM runs WHERE patient_id = ? "
            "ORDER BY created_at DESC, run_id DESC",
            (patient_id,),
        ).fetchall()

    return [_run_row(row) for row in rows]


def save_report(report: FinalReport, run_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO reports (report_id, run_id, patient_id, report_json, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (
                report.report_id,
                run_id,
                report.patient_id,
                report.model_dump_json(),
                _now(),
            ),
        )


def get_report(report_id: str) -> FinalReport | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT report_json FROM reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()

    return FinalReport.model_validate_json(row["report_json"]) if row else None


# ---------- report data protection ----------


def _filter_documents_for_patient(
    documents: list[dict[str, Any]],
    patient: PatientProfile | None,
    acknowledged_ids: set[str] | None = None,
) -> tuple[list[DocumentResult], int]:
    """
    Keep documents that may safely be associated with the selected patient.

    * No Patient ID in the document -> kept (linked to the selected patient;
      identity is simply "not independently verified").
    * Matching ID -> kept.
    * Different ID -> excluded unless the user explicitly acknowledged it.

    A value found in a document never changes which patient is selected.
    """
    active_patient_id = (
        patient.patient_id
        if patient and patient.patient_id.lower() != "unknown"
        else None
    )
    acknowledged_ids = acknowledged_ids or set()

    accepted: list[DocumentResult] = []
    excluded_count = 0

    for item in documents:
        document = DocumentResult.model_validate(item)
        extracted_id = document.patient_id
        document_patient_id = extracted_id.value if extracted_id else None

        if (
            active_patient_id is None
            or not document_patient_id
            or document_patient_id.strip().lower() == active_patient_id.strip().lower()
            or document.document_id in acknowledged_ids
        ):
            accepted.append(document)
        else:
            excluded_count += 1
            logger.warning(
                "Excluding document %s from patient %s report: mismatched Patient ID.",
                document.document_id, active_patient_id,
            )

    return accepted, excluded_count


# ---------- running the workflow ----------


def _redact(value: Any, paths: list[Path]) -> Any:
    """Replace server file paths in every text value with the file ID."""
    if isinstance(value, str):
        for path in paths:
            value = value.replace(str(path), path.stem)
            value = value.replace(path.as_posix(), path.stem)
        return value

    if isinstance(value, list):
        return [_redact(item, paths) for item in value]

    if isinstance(value, dict):
        return {
            key: _redact(item, paths)
            for key, item in value.items()
        }

    return value


def _hide_paths(output: AgentOutput, paths: list[Path]) -> AgentOutput:
    """Remove server file paths from an agent output before it is reported."""
    return AgentOutput.model_validate(
        _redact(output.model_dump(mode="json"), paths)
    )


def _alerts(
    report_drugs: list[DrugInteraction],
    files: list[dict[str, Any]],
    changes: list[dict[str, Any]],
) -> list[str]:
    alerts: list[str] = []
    found = [d for d in report_drugs if d.evaluation_status == "interaction_found"]
    if found:
        alerts.append(
            f"{len(found)} documented drug interaction(s) found in the dataset "
            "(review with a clinician)."
        )
    unevaluated = [d for d in report_drugs if d.evaluation_status == "not_evaluated"]
    if unevaluated:
        alerts.append(
            f"{len(unevaluated)} medication pair(s) could not be evaluated because "
            "a medication is missing from the dataset. This is not proof of safety."
        )
    acknowledged = [f for f in files if f.get("identity_status") == "conflict_acknowledged"]
    if acknowledged:
        alerts.append(
            f"{len(acknowledged)} document(s) have a Patient ID that differs from the "
            "selected patient and were included after manual confirmation."
        )
    pending = [c for c in changes if c.get("status") == "pending"]
    if pending:
        alerts.append(
            f"{len(pending)} detected change(s) are awaiting review "
            "(nothing was changed in the saved profile)."
        )
    return alerts


def build_report(
    state: WorkflowState,
    patient: PatientProfile | None,
    uploaded_paths: list[Path],
    file_records: list[dict[str, Any]] | None = None,
    acknowledged_ids: set[str] | None = None,
    run_id: str | None = None,
    changes: list[dict[str, Any]] | None = None,
) -> FinalReport:
    """Assemble a patient-safe final report from workflow agent results."""

    file_records = file_records or []
    names = {f["file_id"]: f["filename"] for f in file_records}

    results = {
        name: _hide_paths(output, uploaded_paths)
        for name, output in state.get("agent_results", {}).items()
    }

    def completed(name: str) -> dict[str, Any] | None:
        output = results.get(name)

        if output and output.status == AgentStatus.COMPLETED:
            return output.result

        return None

    # The report shows the SAVED profile. Facts found in documents are listed
    # separately as extracted information; they never silently rewrite it.
    profile = patient
    history = completed("patient_history_agent")

    if history and patient is None:
        profile = PatientProfile.model_validate(history["patient_profile"])

    xray = completed("xray_agent")
    documents = completed("document_agent")
    evidence = completed("evidence_agent")
    drugs = completed("drug_interaction_agent")

    raw_documents = (documents or {}).get("documents", [])
    for item in raw_documents:  # show the original file name, not the stored one
        item["filename"] = names.get(item["document_id"], item["filename"])

    safe_documents, excluded_document_count = _filter_documents_for_patient(
        raw_documents, profile, acknowledged_ids
    )

    # Sanitize document_agent inside agent_statuses as well.
    document_agent_output = results.get("document_agent")

    if document_agent_output and document_agent_output.result is not None:
        sanitized_result = {
            **document_agent_output.result,
            "documents": [
                document.model_dump(mode="json") for document in safe_documents
            ],
        }
        results["document_agent"] = document_agent_output.model_copy(
            update={"result": sanitized_result}
        )

    xray_model = XRayResult.model_validate(xray) if xray else None
    if xray_model and file_records:
        record = next((f for f in file_records if f["kind"] == "xray"), None)
        if record:
            xray_model.filename = record["filename"]
            xray_model.file_id = record["file_id"]

    drug_models = [
        DrugInteraction.model_validate(item)
        for item in (drugs or {}).get("interactions", [])
    ]

    report_output = run_report_agent(
        patient_profile=profile,
        xray_results=[xray_model] if xray_model else [],
        document_findings=safe_documents,
        medical_evidence=[
            EvidenceItem.model_validate(item)
            for item in (evidence or {}).get("evidence", [])
        ],
        drug_interactions=drug_models,
        agent_statuses=list(results.values()),
    )

    if report_output.status == AgentStatus.FAILED:
        raise RuntimeError(report_output.error)

    report = FinalReport.model_validate(report_output.result)
    report.run_id = run_id
    report.patient_profile = profile
    report.input_files = [
        ReportInputFile(
            file_id=f["file_id"], filename=f["filename"], kind=f["kind"],
            identity_status=f.get("identity_status"), uploaded_at=f.get("uploaded_at"),
        )
        for f in file_records
    ]
    report.changes = [
        ChangeRecord(
            change_id=c.get("change_id"), category=c["category"],
            change_type=c["change_type"], subject=c["subject"], message=c["message"],
            previous=c.get("previous"), current=c.get("current"),
            status=c.get("status", "pending"), file_id=c.get("file_id"),
        )
        for c in (changes or [])
    ]
    report.alerts = _alerts(drug_models, file_records, changes or [])

    if excluded_document_count:
        report.limitations.append(
            f"{excluded_document_count} uploaded document(s) were excluded "
            "because their Patient ID did not match the selected patient and "
            "was not confirmed by the user. Their contents were not included."
        )
    if any(f.get("identity_status") == "not_verified" and f["kind"] == "document"
           for f in file_records):
        report.limitations.append(
            "Some documents contain no Patient ID; they were linked to the selected "
            "patient but their identity is not independently verified."
        )
    counts = (drugs or {}).get("counts") or {}
    if drugs:
        report.limitations.append(
            "Drug interactions: " + (drugs.get("coverage_note") or "")
        )
        if counts.get("not_evaluated"):
            report.limitations.append(
                f"{counts['not_evaluated']} medication pair(s) were not evaluated "
                "because one or both medications are missing from the dataset."
            )

    return report


def _earlier_analyzed_file_ids(conn, patient_id: str, run_id: str) -> set[str]:
    rows = conn.execute(
        "SELECT DISTINCT rf.file_id FROM run_files rf JOIN runs r ON r.run_id = rf.run_id "
        "WHERE r.patient_id = ? AND r.run_id != ? AND r.status = 'completed'",
        (patient_id, run_id),
    ).fetchall()
    return {r["file_id"] for r in rows}


def execute_run(
    run_id: str,
    patient: PatientProfile | None,
    xray_path: Path | None,
    document_paths: list[Path],
    medications: list[str],
    question: str | None = None,
    file_records: list[dict[str, Any]] | None = None,
    acknowledged_ids: set[str] | None = None,
) -> None:
    """Run the workflow in the background and store the report and status."""
    logger.info("Run %s started", run_id)
    update_run(run_id, "running")
    file_records = file_records or []
    acknowledged_ids = acknowledged_ids or set()

    try:
        xray_record = next((f for f in file_records if f["kind"] == "xray"), None)
        state = graph.app_workflow.invoke(
            initial_state(
                run_id=run_id,
                patient_id=patient.patient_id if patient else None,
                patient_profile=patient,
                xray_image_path=str(xray_path) if xray_path else None,
                document_paths=[str(path) for path in document_paths],
                medications=medications,
                question=question,
                artifact_dir=str(artifact_store.run_dir(run_id, create=True)),
                xray_file_id=xray_record["file_id"] if xray_record else None,
                xray_filename=xray_record["filename"] if xray_record else None,
                acknowledged_document_ids=sorted(acknowledged_ids),
            )
        )

        uploaded = ([xray_path] if xray_path else []) + document_paths

        # Differences against what was known BEFORE these files (proposals only).
        changes: list[dict[str, Any]] = []
        if patient is not None and file_records:
            with get_connection() as conn:
                earlier = _earlier_analyzed_file_ids(conn, patient.patient_id, run_id)
                for record in file_records:
                    if record["kind"] == "document" and record["file_id"] not in earlier:
                        changes += change_detection.detect_for_file(
                            conn, patient, record["file_id"]
                        )

        # Saved before the report so the report can list them with their IDs.
        report_started = __import__("time").perf_counter()
        report = build_report(
            state, patient, uploaded, file_records, acknowledged_ids, run_id,
            [{**c, "change_id": None} for c in changes],
        )
        run_progress.record_agent(
            run_id, "report_agent", "completed",
            __import__("time").perf_counter() - report_started,
        )

        with get_connection() as conn:
            conn.execute(
                "INSERT INTO reports (report_id, run_id, patient_id, report_json, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (report.report_id, run_id, report.patient_id,
                 report.model_dump_json(), _now()),
            )

            if patient is not None:
                pid = patient.patient_id
                stored = change_detection.store_changes(conn, pid, run_id, changes)
                # Re-save the report with the stored change IDs.
                for record, change in zip(report.changes, stored):
                    record.change_id = change["change_id"]
                conn.execute(
                    "UPDATE reports SET report_json = ? WHERE report_id = ?",
                    (report.model_dump_json(), report.report_id),
                )

                for xr in report.xray_results:
                    findings_service.save_xray_findings(
                        conn, pid, run_id, xr.file_id, xr
                    )
                    top = max(xr.labels, key=lambda l: l.score).label if xr.labels else None
                    timeline_service.add_event(
                        conn, patient_id=pid, event_type="xray_analyzed",
                        title="X-ray analyzed by model",
                        description=(
                            f"Highest model score: {top} (model output, not a diagnosis)"
                            if top else None
                        ),
                        source_type="run", source_id=run_id, run_id=run_id,
                        file_id=xr.file_id, dedupe_key=f"xray:{run_id}",
                    )
                findings_service.save_interaction_findings(
                    conn, pid, run_id,
                    [d.model_dump(mode="json") for d in report.drug_interactions],
                )
                timeline_service.add_event(
                    conn, patient_id=pid, event_type="analysis_run",
                    title="Analysis completed",
                    description=f"{len(file_records)} file(s) analyzed",
                    source_type="run", source_id=run_id, run_id=run_id,
                    dedupe_key=f"run:{run_id}",
                )
                timeline_service.add_event(
                    conn, patient_id=pid, event_type="report_generated",
                    title="Report generated", source_type="report",
                    source_id=report.report_id, run_id=run_id,
                    report_id=report.report_id, dedupe_key=f"report:{report.report_id}",
                )

        update_run(
            run_id,
            "completed",
            {
                "report_id": report.report_id,
                "completed_agents": state.get("completed_agents", []),
                "skipped_agents": state.get("skipped_agents", []),
                "failed_agents": state.get("failed_agents", []),
            },
        )

        logger.info(
            "Run %s completed (completed=%s, skipped=%s, failed=%s)",
            run_id,
            state.get("completed_agents", []),
            state.get("skipped_agents", []),
            state.get("failed_agents", []),
        )

    except Exception:
        logger.exception("Run %s failed", run_id)
        update_run(
            run_id,
            "failed",
            {"error": "The analysis could not be completed."},
        )
