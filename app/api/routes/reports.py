
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.services import analysis_service
from app.services.pdf_report import generate_report_pdf
from shared.schemas import FinalReport

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/{report_id}", response_model=FinalReport)
def get_report(report_id: str) -> FinalReport:
    report = analysis_service.get_report(report_id)

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found.",
        )

    return report


@router.get("/{report_id}/pdf")
def download_report_pdf(report_id: str) -> Response:
    """Generate and download a PDF version of a stored report."""
    report = analysis_service.get_report(report_id)

    if report is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found.",
        )

    pdf_bytes = generate_report_pdf(report)

    safe_report_id = re.sub(r"[^A-Za-z0-9_-]", "_", report_id)
    filename = f"healthcare_report_{safe_report_id}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )
