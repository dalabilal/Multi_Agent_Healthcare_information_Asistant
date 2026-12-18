
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.agents.report_agent import run_report_agent
from app.database.db import get_connection
from app.workflows import graph
from app.workflows.state import WorkflowState, initial_state
from shared.schemas import (
    AgentOutput,
    AgentStatus,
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


def create_run(patient_id: str | None) -> str:
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    now = _now()

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO runs (run_id, patient_id, status, state_json, "
            "created_at, updated_at) VALUES (?, ?, 'pending', '{}', ?, ?)",
            (run_id, patient_id, now, now),
        )

    return run_id


def update_run(
    run_id: str,
    status: str,
    details: dict[str, Any] | None = None,
) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, state_json = ?, updated_at = ? "
            "WHERE run_id = ?",
            (status, json.dumps(details or {}), _now(), run_id),
        )


def get_run(run_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()

    if row is None:
        return None

    details = json.loads(row["state_json"] or "{}")
    return {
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

def get_patient_runs(patient_id: str) -> list[dict[str, Any]]:
    """Return all analysis runs belonging to a patient, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM runs "
            "WHERE patient_id = ? "
            "ORDER BY created_at DESC, run_id DESC",
            (patient_id,),
        ).fetchall()

    runs = []

    for row in rows:
        details = json.loads(row["state_json"] or "{}")

        runs.append(
            {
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
        )

    return runs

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
) -> tuple[list[DocumentResult], int]:
    """
    Keep only documents whose extracted patient ID matches the active patient.

    When no patient is selected, documents can be reported independently.
    """
    active_patient_id = (
        patient.patient_id
        if patient and patient.patient_id.lower() != "unknown"
        else None
    )

    accepted: list[DocumentResult] = []
    excluded_count = 0

    for item in documents:
        document = DocumentResult.model_validate(item)

        if active_patient_id is None:
            accepted.append(document)
            continue

        extracted_id = document.patient_id
        document_patient_id = extracted_id.value if extracted_id else None

        if (
            document_patient_id
            and document_patient_id.strip().lower()
            == active_patient_id.strip().lower()
        ):
            accepted.append(document)
        else:
            excluded_count += 1
            logger.warning(
                "Excluding document %s from patient %s report: "
                "missing or mismatched Patient ID.",
                document.document_id,
                active_patient_id,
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


def build_report(
    state: WorkflowState,
    patient: PatientProfile | None,
    uploaded_paths: list[Path],
) -> FinalReport:
    """Assemble a patient-safe final report from workflow agent results."""

    results = {
        name: _hide_paths(output, uploaded_paths)
        for name, output in state.get("agent_results", {}).items()
    }

    def completed(name: str) -> dict[str, Any] | None:
        output = results.get(name)

        if output and output.status == AgentStatus.COMPLETED:
            return output.result

        return None

    profile = patient
    history = completed("patient_history_agent")

    if history:
        profile = PatientProfile.model_validate(
            history["patient_profile"]
        )

    xray = completed("xray_agent")
    documents = completed("document_agent")
    evidence = completed("evidence_agent")
    drugs = completed("drug_interaction_agent")

    raw_documents = (documents or {}).get("documents", [])

    safe_documents, excluded_document_count = (
        _filter_documents_for_patient(raw_documents, profile)
    )

    # Sanitize document_agent inside agent_statuses as well.
    # Otherwise excluded documents could still appear in the final report.
    document_agent_output = results.get("document_agent")

    if document_agent_output and document_agent_output.result is not None:
        sanitized_result = {
            **document_agent_output.result,
            "documents": [
                document.model_dump(mode="json")
                for document in safe_documents
            ],
        }

        results["document_agent"] = document_agent_output.model_copy(
            update={"result": sanitized_result}
        )

    report_output = run_report_agent(
        patient_profile=profile,
        xray_results=[XRayResult.model_validate(xray)] if xray else [],
        document_findings=safe_documents,
        medical_evidence=[
            EvidenceItem.model_validate(item)
            for item in (evidence or {}).get("evidence", [])
        ],
        drug_interactions=[
            DrugInteraction.model_validate(item)
            for item in (drugs or {}).get("interactions", [])
        ],
        agent_statuses=list(results.values()),
    )

    if report_output.status == AgentStatus.FAILED:
        raise RuntimeError(report_output.error)

    report = FinalReport.model_validate(report_output.result)

    if excluded_document_count:
        report.limitations.append(
            f"{excluded_document_count} uploaded document(s) were excluded "
            "because their Patient ID was missing or did not match the "
            "active patient. Their contents were not included in this report."
        )

    return report


def execute_run(
    run_id: str,
    patient: PatientProfile | None,
    xray_path: Path | None,
    document_paths: list[Path],
    medications: list[str],
    question: str | None,
) -> None:
    """Run the workflow in the background and store the report and status."""
    logger.info("Run %s started", run_id)
    update_run(run_id, "running")

    try:
        state = graph.app_workflow.invoke(
            initial_state(
                run_id=run_id,
                patient_id=patient.patient_id if patient else None,
                patient_profile=patient,
                xray_image_path=str(xray_path) if xray_path else None,
                document_paths=[str(path) for path in document_paths],
                medications=medications,
                question=question,
            )
        )

        uploaded = (
            ([xray_path] if xray_path else [])
            + document_paths
        )

        report = build_report(state, patient, uploaded)
        save_report(report, run_id)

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
