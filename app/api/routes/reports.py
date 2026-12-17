from fastapi import APIRouter, HTTPException

from app.services import analysis_service
from shared.schemas import FinalReport

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/{report_id}", response_model=FinalReport)
def get_report(report_id: str) -> FinalReport:
    report = analysis_service.get_report(report_id)

    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    return report
