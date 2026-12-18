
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
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from shared.schemas import FinalReport


def _format_value(value: Any) -> str:
    """Convert nested report values into readable text."""
    if value is None:
        return "Not provided"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, dict):
        return "; ".join(
            f"{key.replace('_', ' ').title()}: {_format_value(item)}"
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


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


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

    table = Table(rows, colWidths=[48 * mm, 112 * mm], repeatRows=0)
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


def _records_section(
    title: str,
    records: list[Any],
    styles: dict,
    story: list,
    empty_message: str = "No records available.",
) -> None:
    story.extend(_section_title(title, styles))

    if not records:
        story.append(Paragraph(empty_message, styles["BodyText"]))
        return

    for index, record in enumerate(records, start=1):
        data = record.model_dump(mode="json") if hasattr(
            record, "model_dump"
        ) else record

        if isinstance(data, dict):
            rows = [
                (key.replace("_", " ").title(), value)
                for key, value in data.items()
            ]
            story.append(
                KeepTogether(
                    [
                        Paragraph(
                            f"<b>{escape(title)} #{index}</b>",
                            styles["RecordHeading"],
                        ),
                        _key_value_table(rows, styles),
                        Spacer(1, 3 * mm),
                    ]
                )
            )
        else:
            story.append(
                Paragraph(_format_value(data), styles["BodyText"])
            )


def _add_page_number(canvas, document) -> None:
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
    """Generate a downloadable PDF using the stored FinalReport data."""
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
        Paragraph("Healthcare Analysis Report", styles["Title"]),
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

    story.extend(_section_title("Patient Summary", styles))
    story.append(
        Paragraph(
            _format_value(report.patient_summary or "No summary available."),
            styles["BodyText"],
        )
    )

    _records_section(
        "X-ray Results",
        report.xray_results,
        styles,
        story,
    )

    _records_section(
        "Document Findings",
        report.document_findings,
        styles,
        story,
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
    )

    _records_section(
        "Agent Execution Details",
        report.agent_statuses,
        styles,
        story,
    )

    story.extend(_section_title("Analysis Limitations", styles))
    if report.limitations:
        story.append(
            Paragraph(
                _format_value(report.limitations),
                styles["BodyText"],
            )
        )
    else:
        story.append(
            Paragraph("No limitations recorded.", styles["BodyText"])
        )

    story.extend(_section_title("Disclaimer", styles))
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
