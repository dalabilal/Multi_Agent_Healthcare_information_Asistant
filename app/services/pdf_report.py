
from html import escape
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from shared.schemas import FinalReport


def _to_dict(record: Any) -> dict:
    """Convert a Pydantic model or dictionary into a dictionary."""
    if hasattr(record, "model_dump"):
        return record.model_dump(mode="json")

    if isinstance(record, dict):
        return record.copy()

    return {"value": record}


def _format_value(value: Any) -> str:
    """Convert nested report values into readable, escaped text."""
    if value is None:
        return "Not provided"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, dict):
        if not value:
            return "None recorded"

        return "<br/>".join(
            f"<b>{escape(str(key).replace('_', ' ').title())}:</b> "
            f"{_format_value(item)}"
            for key, item in value.items()
        )

    if isinstance(value, list):
        if not value:
            return "None recorded"

        return "<br/>".join(
            f"• {_format_value(item)}" for item in value
        )

    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")

    return escape(str(value)).replace("\n", "<br/>")


def _section_title(title: str, styles: dict) -> list:
    return [
        Spacer(1, 5 * mm),
        Paragraph(escape(title), styles["SectionHeading"]),
        HRFlowable(
            width="100%",
            thickness=0.7,
            color=colors.HexColor("#D9E1E8"),
            spaceAfter=3 * mm,
        ),
    ]


def _key_value_table(
    items: list[tuple[str, Any]],
    styles: dict,
) -> Table:
    rows = [
        [
            Paragraph(
                f"<b>{escape(label)}</b>",
                styles["TableLabel"],
            ),
            Paragraph(
                _format_value(value),
                styles["TableValue"],
            ),
        ]
        for label, value in items
    ]

    table = Table(
        rows,
        colWidths=[48 * mm, 112 * mm],
        repeatRows=0,
    )

    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F5F8")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9E1E8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    return table


def _prepare_xray_record(record: Any) -> dict:
    """Keep only the ten highest X-ray model scores."""
    data = _to_dict(record)
    labels = data.get("labels")

    if isinstance(labels, list):
        labels = sorted(
            labels,
            key=lambda item: (
                item.get("score", 0)
                if isinstance(item, dict)
                else getattr(item, "score", 0)
            ),
            reverse=True,
        )[:10]

        data["labels"] = labels

    return data


def _prepare_document_record(record: Any) -> dict:
    """
    Keep extracted document information while removing raw page text.

    Document Agent results may contain nested documents with extracted
    text and page content. These are intentionally excluded to keep
    the PDF concise.
    """
    data = _to_dict(record)

    excluded_fields = {
        "extracted_text",
        "pages",
        "page_text",
        "raw_text",
    }

    result = data.get("result")

    if isinstance(result, dict):
        documents = result.get("documents", [])

        concise_documents = []

        if isinstance(documents, list):
            for document in documents:
                if not isinstance(document, dict):
                    continue

                concise_documents.append(
                    {
                        key: document.get(key)
                        for key in (
                            "document_id",
                            "filename",
                            "status",
                        )
                        if document.get(key) is not None
                    }
                )

        cleaned_result = {
            key: value
            for key, value in result.items()
            if key not in excluded_fields
            and key != "documents"
        }

        cleaned_result["documents"] = concise_documents
        data["result"] = cleaned_result

    return {
        key: value
        for key, value in data.items()
        if key not in excluded_fields
    }


def _prepare_evidence_record(record: Any) -> dict:
    """Keep useful evidence while limiting excessively long excerpts."""
    data = _to_dict(record)

    for key in ("excerpt", "source_text", "text"):
        value = data.get(key)

        if isinstance(value, str) and len(value) > 500:
            data[key] = value[:500].rstrip() + "..."

    return data


def _prepare_agent_record(record: Any) -> dict:
    """Keep execution metadata and useful failure/skip reasons."""
    data = _to_dict(record)

    allowed_fields = {
        "agent_name",
        "status",
        "execution_time_seconds",
        "error",
    }

    filtered = {
        key: value
        for key, value in data.items()
        if key in allowed_fields and value is not None
    }

    result = data.get("result")

    if isinstance(result, dict):
        reason = result.get("reason")

        if reason:
            filtered["reason"] = reason

    return filtered or {
        "details": "Execution metadata is unavailable."
    }


def _records_section(
    title: str,
    records: list[Any],
    styles: dict,
    story: list,
    empty_message: str = "No records available.",
    prepare_record=None,
) -> None:
    """Append a section containing records that can flow across pages."""
    story.extend(_section_title(title, styles))

    if not records:
        story.append(
            Paragraph(empty_message, styles["BodyText"])
        )
        return

    for index, record in enumerate(records, start=1):
        data = (
            prepare_record(record)
            if prepare_record
            else _to_dict(record)
        )

        story.append(
            Paragraph(
                f"<b>{escape(title)} #{index}</b>",
                styles["RecordHeading"],
            )
        )

        if isinstance(data, dict):
            for key, value in data.items():
                label = str(key).replace("_", " ").title()

                story.append(
                    Paragraph(
                        f"<b>{escape(label)}:</b>",
                        styles["FieldLabel"],
                    )
                )

                story.append(
                    Paragraph(
                        _format_value(value),
                        styles["BodyText"],
                    )
                )
        else:
            story.append(
                Paragraph(
                    _format_value(data),
                    styles["BodyText"],
                )
            )

        story.append(Spacer(1, 3 * mm))


def _add_page_number(canvas, document) -> None:
    """Draw a consistent footer on every page."""
    canvas.saveState()

    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#687586"))

    canvas.drawString(
        20 * mm,
        12 * mm,
        "Multi-Agent Healthcare Assistant",
    )

    canvas.drawRightString(
        A4[0] - 20 * mm,
        12 * mm,
        f"Page {document.page}",
    )

    canvas.restoreState()


def generate_report_pdf(report: FinalReport) -> bytes:
    """Generate a concise downloadable PDF from the stored report."""
    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=20 * mm,
        title=f"Healthcare Report {report.report_id}",
        author="Multi-Agent Healthcare Assistant",
    )

    base_styles = getSampleStyleSheet()

    styles = {
        "Title": ParagraphStyle(
            "ReportTitle",
            parent=base_styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=24,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#203247"),
            spaceAfter=5 * mm,
        ),
        "Subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=base_styles["Normal"],
            fontSize=9,
            leading=13,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#687586"),
        ),
        "SectionHeading": ParagraphStyle(
            "SectionHeading",
            parent=base_styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=colors.HexColor("#234B68"),
            spaceBefore=2 * mm,
        ),
        "RecordHeading": ParagraphStyle(
            "RecordHeading",
            parent=base_styles["Heading3"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#34495E"),
            spaceBefore=2 * mm,
            spaceAfter=2 * mm,
        ),
        "TableLabel": ParagraphStyle(
            "TableLabel",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#34495E"),
            splitLongWords=True,
        ),
        "TableValue": ParagraphStyle(
            "TableValue",
            parent=base_styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#263238"),
            splitLongWords=True,
        ),
        "FieldLabel": ParagraphStyle(
            "FieldLabel",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#34495E"),
            spaceBefore=1 * mm,
        ),
        "BodyText": ParagraphStyle(
            "ReportBody",
            parent=base_styles["BodyText"],
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#263238"),
            splitLongWords=True,
            spaceAfter=2 * mm,
        ),
    }

    story = [
        Spacer(1, 5 * mm),
        Paragraph(
            "Healthcare Analysis Report",
            styles["Title"],
        ),
        Paragraph(
            "Multi-Agent Healthcare Assistant",
            styles["Subtitle"],
        ),
        Spacer(1, 5 * mm),
        HRFlowable(
            width="100%",
            thickness=1,
            color=colors.HexColor("#234B68"),
            spaceAfter=5 * mm,
        ),
    ]

    story.extend(
        _section_title("Report Information", styles)
    )

    story.append(
        _key_value_table(
            [
                ("Report ID", report.report_id),
                ("Patient ID", report.patient_id or "Not provided"),
                ("Generated At", report.generated_at.isoformat()),
            ],
            styles,
        )
    )

    story.extend(
        _section_title("AI-Generated Report Overview", styles)
    )

    story.append(
        Paragraph(
            _format_value(
                report.report_summary
                or "No AI-generated overview is available."
            ),
            styles["BodyText"],
        )
    )

    story.append(
        Paragraph(
            "This overview is generated from the available report "
            "information. Review the detailed findings and limitations "
            "below. It is not a medical diagnosis.",
            styles["Subtitle"],
        )
    )

    story.extend(
        _section_title("Patient Summary", styles)
    )

    story.append(
        Paragraph(
            _format_value(
                report.patient_summary
                or "No patient summary available."
            ),
            styles["BodyText"],
        )
    )

    _records_section(
        "X-ray Results",
        report.xray_results,
        styles,
        story,
        prepare_record=_prepare_xray_record,
    )

    story.append(
        Paragraph(
            "Only the ten highest model scores are displayed for each "
            "X-ray result. These scores are not confirmed diagnoses "
            "or calibrated clinical probabilities.",
            styles["Subtitle"],
        )
    )

    _records_section(
        "Document Findings",
        report.document_findings,
        styles,
        story,
        prepare_record=_prepare_document_record,
    )

    _records_section(
        "Drug Interactions",
        report.drug_interactions,
        styles,
        story,
    )

    _records_section(
        "Medical Evidence",
        report.medical_evidence,
        styles,
        story,
        prepare_record=_prepare_evidence_record,
    )

    _records_section(
        "Agent Execution Details",
        report.agent_statuses,
        styles,
        story,
        prepare_record=_prepare_agent_record,
    )

    story.extend(
        _section_title("Analysis Limitations", styles)
    )

    if report.limitations:
        story.append(
            Paragraph(
                _format_value(report.limitations),
                styles["BodyText"],
            )
        )
    else:
        story.append(
            Paragraph(
                "No limitations recorded.",
                styles["BodyText"],
            )
        )

    story.extend(
        _section_title("Disclaimer", styles)
    )

    story.append(
        Paragraph(
            _format_value(report.disclaimer),
            styles["BodyText"],
        )
    )

    document.build(
        story,
        onFirstPage=_add_page_number,
        onLaterPages=_add_page_number,
    )

    return buffer.getvalue()
