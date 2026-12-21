from fastapi import (
    APIRouter, BackgroundTasks, File, HTTPException, Query, Response, UploadFile, status,
)
from pydantic import BaseModel, Field, field_validator

from app.schemas.analysis import PatientAnalysisRequest, RunStatusResponse
from app.schemas.patient import PatientCreate, PatientResponse, PatientUpdate
from app.services import (
    analysis_service,
    change_detection,
    evidence_service,
    overview_service,
    patient_file_service as files,
    patient_service,
    smart_chat,
    timeline_service,
)
from app.services.file_store import find_upload
from app.services.patient_service import (
    DuplicatePatientError,
    IdentityExistsError,
    InvalidIdentityError,
)
from shared.schemas import PatientProfile

router = APIRouter(prefix="/patients", tags=["patients"])


def _require_patient(patient_id: str) -> PatientProfile:
    patient = patient_service.get_patient(patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


# ------------------------------------------------------------ patients


def _identity_error(error: Exception) -> HTTPException:
    if isinstance(error, IdentityExistsError):
        return HTTPException(
            status_code=409,
            detail={
                "code": "identity_exists",
                "message": "A patient with this identity number already exists.",
                "existing_patient_id": error.existing_id,
            },
        )
    return HTTPException(status_code=422, detail={"code": "invalid_identity", "message": str(error)})


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def create_patient(
    payload: PatientCreate,
    confirm_duplicate: bool = Query(False, description="Create even if a patient with the same name, age and sex exists."),
) -> PatientResponse:
    """Register a patient. The permanent patient_id is generated here, once.

    An identity number (national ID / passport) is optional; when given it must
    be unique, and ``confirm_duplicate`` cannot override that.
    """
    try:
        return patient_service.create_patient(payload, allow_duplicate=confirm_duplicate)
    except (IdentityExistsError, InvalidIdentityError) as error:
        raise _identity_error(error)
    except DuplicatePatientError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "possible_duplicate",
                "message": "A patient with the same name, age and sex already exists.",
                "existing_patient_ids": error.existing_ids,
            },
        )


@router.get("", response_model=list[PatientResponse])
def list_patients(
    search: str | None = Query(
        None, description="Name or patient ID (partial match), or a full identity number."
    ),
) -> list[PatientResponse]:
    return patient_service.list_patients(search)


@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: str) -> PatientResponse:
    patient = patient_service.get_patient_record(patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


@router.patch("/{patient_id}", response_model=PatientResponse)
def update_patient(patient_id: str, payload: PatientUpdate) -> PatientResponse:
    try:
        updated = patient_service.update_patient(patient_id, payload)
    except (IdentityExistsError, InvalidIdentityError) as error:
        raise _identity_error(error)
    if updated is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return updated


@router.delete("/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_patient(patient_id: str) -> Response:
    if not patient_service.delete_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return Response(status_code=204)


# --------------------------------------------------------------- files


def _file_call(fn, *args):
    try:
        return fn(*args)
    except files.FileError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)


@router.post("/{patient_id}/files", status_code=status.HTTP_201_CREATED)
def upload_patient_file(patient_id: str, file: UploadFile = File(...)) -> dict:
    """Upload a PDF report or chest X-ray INTO this patient's profile.

    The file is linked to ``patient_id`` from the URL. A Patient ID inside the
    document is only compared with it (and may raise a warning).
    """
    content = file.file.read(files.fv.MAX_FILE_SIZE + 1)
    return _file_call(files.add_file, patient_id, file.filename, file.content_type, content)


@router.get("/{patient_id}/files")
def list_patient_files(patient_id: str) -> list[dict]:
    _require_patient(patient_id)
    return files.list_files(patient_id)


@router.get("/{patient_id}/files/{file_id}")
def get_patient_file(patient_id: str, file_id: str) -> dict:
    item = files.get_file(patient_id, file_id, include_extraction=True)
    if item is None:
        raise HTTPException(status_code=404, detail="File not found for this patient.")
    return item


@router.get("/{patient_id}/files/{file_id}/content")
def get_patient_file_content(patient_id: str, file_id: str) -> Response:
    item = files.get_file(patient_id, file_id)
    path = files.file_path(patient_id, file_id)
    if item is None or path is None:
        raise HTTPException(status_code=404, detail="File not found for this patient.")
    return Response(
        content=path.read_bytes(),
        media_type=item["mime_type"] or "application/octet-stream",
        headers={"Content-Disposition": "inline"},
    )


@router.get("/{patient_id}/files/{file_id}/pages/{page}/image")
def get_document_page_image(
    patient_id: str, file_id: str, page: int, highlight: str | None = None
) -> Response:
    """The cited page as an image, with the cited text highlighted if found."""
    try:
        png, matches = evidence_service.render_page_png(patient_id, file_id, page, highlight)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error))
    return Response(content=png, media_type="image/png", headers={"X-Highlight-Matches": str(matches)})


@router.post("/{patient_id}/files/{file_id}/acknowledge-identity")
def acknowledge_identity(patient_id: str, file_id: str) -> dict:
    return _file_call(files.acknowledge_identity, patient_id, file_id)


@router.delete("/{patient_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_patient_file(patient_id: str, file_id: str) -> Response:
    _file_call(files.delete_file, patient_id, file_id)
    return Response(status_code=204)


class ValidateRequest(BaseModel):
    file_ids: list[str] | None = None


@router.post("/{patient_id}/validate")
def validate_before_analysis(patient_id: str, payload: ValidateRequest | None = None) -> dict:
    """Pre-analysis review: warnings, blocking problems and what will be used."""
    _require_patient(patient_id)
    result = _file_call(files.select_files_for_analysis, patient_id,
                        payload.file_ids if payload else None)
    return {
        "can_proceed": result["can_proceed"],
        "blocking": result["blocking"],
        "warnings": result["warnings"],
        "files_to_analyze": [{"file_id": f["file_id"], "filename": f["filename"], "kind": f["kind"]}
                             for f in result["selected"]],
        "skipped": [{"file_id": f["file_id"], "filename": f["filename"], "reason": f["skip_reason"]}
                    for f in result["skipped"]],
    }


# ------------------------------------------------------------ analyses


@router.post("/{patient_id}/analyses", status_code=status.HTTP_202_ACCEPTED)
def start_patient_analysis(
    patient_id: str, background_tasks: BackgroundTasks,
    payload: PatientAnalysisRequest | None = None,
) -> dict:
    """Analyze the patient's stored files as a NEW run (history is never overwritten)."""
    patient = _require_patient(patient_id)
    selection = _file_call(files.select_files_for_analysis, patient_id,
                           payload.file_ids if payload else None)

    if selection["blocking"]:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "blocking_files",
                "message": "Some files need review before analysis can start.",
                "blocking": selection["blocking"],
            },
        )

    documents = [f for f in selection["selected"] if f["kind"] == "document"]
    xrays = [f for f in selection["selected"] if f["kind"] == "xray"]
    xray = xrays[0] if xrays else None  # list is newest-first for ties; see below
    if xrays:
        xray = max(xrays, key=lambda f: f["uploaded_at"])

    if not documents and xray is None and not patient.medications:
        raise HTTPException(
            status_code=422,
            detail="Nothing to analyze: upload a report or X-ray, or add medications to the profile.",
        )

    chosen = documents + ([xray] if xray else [])
    notes = [f"Only the most recent X-ray was analyzed ({xray['filename']})."] if len(xrays) > 1 else []

    run_id = analysis_service.create_run(patient_id, [f["file_id"] for f in chosen])
    background_tasks.add_task(
        analysis_service.execute_run,
        run_id,
        patient,
        find_upload(xray["file_id"]) if xray else None,
        [find_upload(f["file_id"]) for f in documents],
        list(patient.medications),
        None,
        chosen,
        {f["file_id"] for f in chosen if f["identity_status"] == "conflict_acknowledged"},
    )
    return {"run_id": run_id, "status": "pending", "patient_id": patient_id,
            "file_ids": [f["file_id"] for f in chosen], "notes": notes,
            "skipped": [{"file_id": f["file_id"], "filename": f["filename"], "reason": f["skip_reason"]}
                        for f in selection["skipped"]]}


@router.get("/{patient_id}/analyses", response_model=list[RunStatusResponse])
def get_patient_analyses(patient_id: str) -> list[RunStatusResponse]:
    _require_patient(patient_id)
    return [RunStatusResponse(**run) for run in analysis_service.get_patient_runs(patient_id)]


@router.get("/{patient_id}/analyses/{run_id}")
def get_patient_analysis(patient_id: str, run_id: str) -> dict:
    """One saved analysis: inputs, agent statuses, findings, changes, report."""
    _require_patient(patient_id)
    run = analysis_service.get_run(run_id)
    if run is None or run["patient_id"] != patient_id:
        raise HTTPException(status_code=404, detail="Analysis not found for this patient.")
    from app.services import findings_service

    report = analysis_service.get_report(run["report_id"]) if run["report_id"] else None
    return {
        **RunStatusResponse(**run).model_dump(mode="json"),
        "findings": findings_service.list_findings(patient_id, run_id=run_id),
        "changes": change_detection.list_changes(patient_id, run_id=run_id),
        "report": report.model_dump(mode="json") if report else None,
    }


@router.get("/{patient_id}/reports")
def list_patient_reports(patient_id: str) -> list[dict]:
    _require_patient(patient_id)
    from app.database.db import get_connection

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT report_id, run_id, created_at FROM reports WHERE patient_id = ? "
            "ORDER BY created_at DESC, report_id", (patient_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------- overview / timeline etc.


@router.get("/{patient_id}/overview")
def get_overview(patient_id: str) -> dict:
    overview = overview_service.get_overview(patient_id)
    if overview is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return overview


@router.get("/{patient_id}/timeline")
def get_timeline(
    patient_id: str,
    event_type: list[str] | None = Query(None),
    order: str = Query("desc", pattern="^(asc|desc)$"),
) -> list[dict]:
    _require_patient(patient_id)
    return timeline_service.list_events(patient_id, event_type, newest_first=order == "desc")


@router.get("/{patient_id}/changes")
def get_changes(patient_id: str, status_filter: str | None = Query(None, alias="status")) -> list[dict]:
    _require_patient(patient_id)
    return change_detection.list_changes(patient_id, status_filter)


class ResolveRequest(BaseModel):
    action: str = Field(pattern="^(accept|dismiss)$")


@router.post("/{patient_id}/changes/{change_id}/resolve")
def resolve_change(patient_id: str, change_id: str, payload: ResolveRequest) -> dict:
    """Apply (accept) or dismiss a proposed change. Only this changes the profile."""
    _require_patient(patient_id)
    try:
        resolved = change_detection.resolve_change(patient_id, change_id, payload.action)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))
    if resolved is None:
        raise HTTPException(status_code=404, detail="Change not found for this patient.")
    return resolved


@router.get("/{patient_id}/evidence")
def get_evidence(
    patient_id: str, category: str | None = None, verification: str | None = None
) -> list[dict]:
    _require_patient(patient_id)
    return evidence_service.list_evidence(patient_id, category, verification)


# ---------------------------------------------------------------- chat


class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str

    @field_validator("content")
    @classmethod
    def _clip(cls, value: str) -> str:  # long earlier answers are shortened, never rejected
        return value[:6000]


class PatientChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list)

    @field_validator("history")
    @classmethod
    def _recent(cls, value: list[ChatTurn]) -> list[ChatTurn]:
        return value[-12:]  # only the most recent turns matter


@router.post("/{patient_id}/chat")
def patient_chat(patient_id: str, payload: PatientChatRequest) -> dict:
    """Smart Medical Chat for ONE patient."""
    answer = smart_chat.ask(
        patient_id, payload.question.strip(),
        history=[t.model_dump() for t in payload.history])
    if answer is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return answer
