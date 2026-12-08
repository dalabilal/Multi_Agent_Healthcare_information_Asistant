
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from shared.schemas import AgentOutput, AgentStatus


router = APIRouter(prefix="/xray", tags=["xray"])

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_CONTENT_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
}


@router.post("/analyze", response_model=AgentOutput)
def analyze_xray(file: UploadFile = File(...)) -> AgentOutput:
    """Analyze an uploaded chest X-ray image."""

    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Only PNG and JPEG images are supported.",
        )

    image_bytes = file.file.read(MAX_FILE_SIZE + 1)

    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    if len(image_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Image size must not exceed 10 MB.",
        )

    suffix = ALLOWED_CONTENT_TYPES[file.content_type]
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=suffix,
            delete=False,
        ) as temp_file:
            temp_file.write(image_bytes)
            temp_path = Path(temp_file.name)

        # Import here to avoid loading the ML model when the API starts.
        from app.agents.xray_agent import run_xray_agent

        result = run_xray_agent(str(temp_path))

        if result.status == AgentStatus.FAILED:
            raise HTTPException(
                status_code=422,
                detail="Unable to analyze the uploaded image. "
                "Please verify that it is a valid chest X-ray image.",
            )

        return result

    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
