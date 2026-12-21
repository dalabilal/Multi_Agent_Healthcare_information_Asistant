from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from fastapi.responses import FileResponse

from app.schemas.analysis import (
    AnalysisRequest,
    AnalysisRunResponse,
    RunStatusResponse,
)
from app.services import analysis_service, artifact_store
from app.services.file_store import resolve_upload

router = APIRouter(prefix="/analysis", tags=["analysis"])

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
DOCUMENT_SUFFIXES = {".pdf"}


@router.post(
    "/run",
    response_model=AnalysisRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def run_analysis(
    request: AnalysisRequest, background_tasks: BackgroundTasks
) -> AnalysisRunResponse:
    """Start the multi-agent workflow. Poll /analysis/{run_id}/status."""
    patient = None
    if request.patient_id:
        patient = analysis_service.get_patient(request.patient_id)
        if patient is None:
            raise HTTPException(status_code=404, detail="Patient not found.")

    xray_path = None
    if request.xray_id:
        xray_path = resolve_upload(request.xray_id, IMAGE_SUFFIXES)
        if xray_path is None:
            raise HTTPException(status_code=404, detail="X-ray not found.")

    document_paths = []
    for document_id in request.document_ids:
        path = resolve_upload(document_id, DOCUMENT_SUFFIXES)
        if path is None:
            raise HTTPException(
                status_code=404, detail=f"Document not found: {document_id}"
            )
        document_paths.append(path)

    run_id = analysis_service.create_run(request.patient_id)
    background_tasks.add_task(
        analysis_service.execute_run,
        run_id,
        patient,
        xray_path,
        document_paths,
        request.medications,
    )

    return AnalysisRunResponse(run_id=run_id, status="pending")


@router.get("/{run_id}/status", response_model=RunStatusResponse)
def get_run_status(run_id: str) -> RunStatusResponse:
    run = analysis_service.get_run(run_id)

    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")

    return RunStatusResponse(**run)


@router.get("/{run_id}/artifacts/{name}")
def get_artifact(run_id: str, name: str) -> FileResponse:
    """Images produced by a run (X-ray original, Grad-CAM heatmap/overlay)."""
    path = artifact_store.resolve_artifact(run_id, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return FileResponse(path, media_type="image/png")
