
from __future__ import annotations

import re
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    BaseDocTemplate, Frame, HRFlowable, Image, KeepTogether, PageBreak,
    PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

from app.services.artifact_store import resolve_artifact
from shared.schemas import FinalReport

NAVY = colors.HexColor("#1B2F45")
TEAL = colors.HexColor("#0F7B7B")
MUTED = colors.HexColor("#5B6B7C")
LINE = colors.HexColor("#D5DEE6")
ZEBRA = colors.HexColor("#F4F7FA")
HEAD_BG = colors.HexColor("#E3EDF3")
AMBER_BG = colors.HexColor("#FFF4DC")
RED_BG = colors.HexColor("#FDE8E6")

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN

STATUS_LABELS = {
    "interaction_found": "Interaction found",
    "no_interaction_found": "No interaction found in dataset",
    "not_evaluated": "Not evaluated",
}
VERIFICATION_LABELS = {
    "verified_from_source": "Verified from source",
    "extracted_with_uncertainty": "Extracted with uncertainty",
    "not_independently_verified": "Not independently verified",
    "model_prediction": "Model prediction",
    "not_evaluated": "Not evaluated",
}


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]

    def style(name: str, **kw: Any) -> ParagraphStyle:
        kw.setdefault("fontName", "Helvetica")
        kw.setdefault("fontSize", 9)
        kw.setdefault("leading", 12.5)
        return ParagraphStyle(name, parent=base, **kw)

    return {
        "title": style("t", fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=NAVY),
        "subtitle": style("st", fontSize=10, leading=14, textColor=MUTED),
        "h1": style("h1", fontName="Helvetica-Bold", fontSize=13.5, leading=18, textColor=NAVY,
                    spaceBefore=10, spaceAfter=2, keepWithNext=1),
        "h2": style("h2", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=TEAL,
                    spaceBefore=7, spaceAfter=3, keepWithNext=1),
        "body": style("b"),
        "small": style("s", fontSize=8, leading=10.5, textColor=MUTED),
        "label": style("lb", fontSize=8, leading=10.5, textColor=MUTED, keepWithNext=1, spaceBefore=2),
        "cell": style("c", fontSize=8.3, leading=10.8),
        "cellb": style("cb", fontName="Helvetica-Bold", fontSize=8.3, leading=10.8, textColor=NAVY),
        "head": style("hd", fontName="Helvetica-Bold", fontSize=8.3, leading=10.8, textColor=NAVY),
        "note": style("n", fontSize=8.5, leading=11.5, textColor=colors.HexColor("#6B4B00"),
                      backColor=AMBER_BG, borderPadding=(5, 6, 5, 6), spaceBefore=4, spaceAfter=6),
    }


_LONG_TOKEN = re.compile(r"\S{28,}")


def _soft_wrap(text: str) -> str:
    """Let very long unbroken tokens (hashes, IDs) wrap inside narrow cells."""
    return _LONG_TOKEN.sub(lambda m: " ".join(m.group(0)[i:i + 24] for i in range(0, len(m.group(0)), 24)), text)


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    if text is None or text == "":
        text = "—"
    return Paragraph(escape(_soft_wrap(str(text))).replace("\n", "<br/>"), style)


def _section(number: int, title: str, S: dict) -> list:
    rule = HRFlowable(width="100%", thickness=0.8, color=LINE, spaceAfter=4)
    rule.keepWithNext = 1  # a heading is never stranded at the bottom of a page
    return [Paragraph(f"{number}. {escape(title)}", S["h1"]), rule]


def _table(header: list[str], rows: list[list[Any]], widths: list[float], S: dict,
           row_backgrounds: dict[int, Any] | None = None) -> Table:
    """A zebra table whose header repeats on every page and whose cells wrap."""
    data = [[_p(h, S["head"]) for h in header]]
    for row in rows:
        data.append([c if isinstance(c, (Paragraph, Image, Table)) else _p(c, S["cell"]) for c in row])
    total = sum(widths)
    cols = [w / total * CONTENT_W for w in widths]
    table = Table(data, colWidths=cols, repeatRows=1, splitByRow=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, TEAL),
        ("GRID", (0, 1), (-1, -1), 0.3, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    for index, colour in (row_backgrounds or {}).items():
        cmds.append(("BACKGROUND", (0, index + 1), (-1, index + 1), colour))
    table.setStyle(TableStyle(cmds))
    return table


def _kv_table(items: Iterable[tuple[str, Any]], S: dict) -> Table:
    rows = [[_p(k, S["cellb"]), _p(v, S["cell"])] for k, v in items]
    table = Table(rows, colWidths=[CONTENT_W * 0.27, CONTENT_W * 0.73])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.3, LINE), ("BACKGROUND", (0, 0), (0, -1), HEAD_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    return table


def _empty(text: str, S: dict) -> list:
    return [Paragraph(escape(text), S["small"]), Spacer(1, 3)]


def _bullets(values: list[str]) -> str:
    return "; ".join(values) if values else "None recorded"


def _fmt_date(value: Any) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if hasattr(value, "strftime") else str(value or "—")


# ------------------------------------------------------------------ sections
def _overview(report: FinalReport, S: dict) -> list:
    out = _section(1, "Patient Overview", S)
    profile = report.patient_profile
    if profile is None:
        out += _empty("No patient profile was attached to this report.", S)
    else:
        out.append(_kv_table([
            ("Patient name", profile.full_name or "Not provided"),
            ("Patient ID", profile.patient_id),
            ("Age / sex", f"{profile.age if profile.age is not None else 'Not provided'} / "
                          f"{profile.sex or 'Not provided'}"),
            ("Saved conditions", _bullets(profile.medical_conditions)),
            ("Saved medications", _bullets(profile.medications)),
            ("Allergies", _bullets(profile.allergies)),
            ("Medical history", _bullets(profile.medical_history)),
        ], S))
    out.append(Paragraph("Files analysed in this run", S["h2"]))
    if report.input_files:
        out.append(_table(
            ["File", "Type", "Identity check"],
            [[f.filename, "X-ray image" if f.kind == "xray" else "Document",
              (f.identity_status or "not verified").replace("_", " ")] for f in report.input_files],
            [5, 1.6, 2.2], S))
    else:
        out += _empty("No input files were recorded for this report.", S)
    return out


def _summary(report: FinalReport, S: dict) -> list:
    out = _section(2, "Summary and Alerts", S)
    out.append(_p(report.patient_summary or "No patient summary was produced.", S["body"]))
    if report.report_summary and report.report_summary.strip() != (report.patient_summary or "").strip():
        out += [Spacer(1, 3), _p(report.report_summary, S["body"])]
    out.append(Paragraph("Alerts requiring review", S["h2"]))
    if report.alerts:
        rows = [[f"{i}", a] for i, a in enumerate(report.alerts, 1)]
        out.append(_table(["#", "Alert"], rows, [0.5, 9], S,
                          {i: AMBER_BG for i in range(len(rows))}))
    else:
        out += _empty("No alerts were raised.", S)
    return out


def _document_findings(report: FinalReport, S: dict) -> list:
    out = _section(3, "Document Findings", S)
    if not report.document_findings:
        return out + _empty("No documents were analysed in this run.", S)
    for doc in report.document_findings:
        block: list = [Paragraph(escape(doc.filename), S["h2"])]
        meta = [f"Pages: {doc.page_count or len(doc.pages) or '—'}",
                f"Document date: {doc.exam_date or 'not found'}",
                "OCR used" + (f" (confidence {doc.ocr_confidence:.0%})" if doc.ocr_confidence is not None else "")
                if doc.ocr_used else "Text layer (no OCR)"]
        block.append(_p(" · ".join(meta), S["small"]))
        out += block
        if doc.medications:
            out.append(Paragraph("Medications", S["label"]))
            out.append(_table(
                ["Medication", "Dose", "Frequency", "Route", "Status", "Source", "Verification"],
                [[m.normalized or m.value, m.dose, m.frequency, m.route, m.status or "mentioned",
                  f"p. {m.source_page}", VERIFICATION_LABELS.get(m.verification_status, m.verification_status)]
                 for m in doc.medications],
                [2.2, 1.2, 1.5, 1, 1.3, 0.9, 2], S))
        if doc.lab_values:
            out.append(Spacer(1, 4))
            out.append(Paragraph("Laboratory values", S["label"]))
            out.append(_table(
                ["Test", "Value", "Unit", "Reference range (document)", "Flag", "Source"],
                [[l.name, l.value, l.unit, l.reference_range or "not stated", l.flag or "—",
                  f"p. {l.source_page}" if l.source_page else "—"] for l in doc.lab_values],
                [2.5, 1, 1, 2.4, 1, 0.9], S))
        extra = []
        if doc.allergies:
            extra.append(("Allergies", "; ".join(a.value for a in doc.allergies)))
        if doc.conditions:
            extra.append(("Conditions mentioned", "; ".join(
                c.value + (" (uncertain)" if c.is_uncertain else "") for c in doc.conditions)))
        if doc.findings:
            extra.append(("Findings / impression", "; ".join(f.value for f in doc.findings)))
        if doc.ignored_items:
            extra.append(("Ignored (not medical data)", "; ".join(doc.ignored_items[:8])))
        if extra:
            out += [Spacer(1, 4), _kv_table(extra, S)]
        if not (doc.medications or doc.lab_values or extra):
            out += _empty("No structured medical information could be extracted from this document.", S)
        out.append(Spacer(1, 6))
    return out


def _value(snapshot: dict[str, Any] | None) -> str:
    if not snapshot:
        return "—"
    parts = [str(snapshot.get("original") or snapshot.get("value") or "")]
    if snapshot.get("unit"):
        parts.append(str(snapshot["unit"]))
    if snapshot.get("date"):
        parts.append(f"({snapshot['date']})")
    return " ".join(p for p in parts if p) or "—"


def _changes(report: FinalReport, S: dict) -> list:
    out = _section(4, "Changes Since Previous Records", S)
    out.append(_p("Detected differences are proposals for review. A changed value is not a diagnosis; "
                  "reference ranges and flags appear only when the document states them.", S["small"]))
    if not report.changes:
        return out + _empty("No differences from earlier records were detected.", S)
    rows = []
    for c in report.changes:
        cur = c.current or {}
        detail = c.message
        if cur.get("difference") is not None:
            detail += f"  Difference: {cur['difference']:+g}"
        if cur.get("reference_range"):
            detail += f"  Range: {cur['reference_range']}" + (f" ({cur['flag']})" if cur.get("flag") else "")
        rows.append([c.category, c.change_type.replace("_", " "), c.subject, _value(c.previous),
                     _value(c.current), detail, c.status])
    out.append(_table(["Category", "Type", "Item", "Previous", "Current", "Detail", "Status"],
                      rows, [1.3, 1.5, 1.6, 1.5, 1.5, 2.6, 1.6], S))
    return out


def _interactions(report: FinalReport, S: dict) -> list:
    out = _section(5, "Medication Interactions", S)
    out.append(_p("Each pair is evaluated once. 'No interaction found' means no record exists in the "
                  "dataset used; it does not prove the combination is safe. 'Not evaluated' means a "
                  "drug could not be matched to the dataset.", S["small"]))
    if not report.drug_interactions:
        return out + _empty("Fewer than two distinct medications were available, so no pairs were checked.", S)
    order = {"interaction_found": 0, "not_evaluated": 1, "no_interaction_found": 2}
    items = sorted(report.drug_interactions, key=lambda d: order.get(d.evaluation_status, 3))
    counts: dict[str, int] = {}
    for d in items:
        counts[d.evaluation_status] = counts.get(d.evaluation_status, 0) + 1
    out.append(_p(" · ".join(f"{STATUS_LABELS.get(k, k)}: {v}" for k, v in counts.items()), S["body"]))
    out.append(Spacer(1, 3))
    rows, background = [], {}
    for i, d in enumerate(items):
        text = d.description or d.reason or "—"
        rows.append([f"{d.drug_a} + {d.drug_b}", STATUS_LABELS.get(d.evaluation_status, d.evaluation_status),
                     d.severity or "not provided by dataset", text, d.dataset or "—"])
        if d.evaluation_status == "interaction_found":
            background[i] = RED_BG
    out.append(_table(["Pair", "Result", "Severity", "Description / reason", "Dataset"],
                      rows, [2.4, 1.8, 1.4, 4, 1.4], S, background))
    return out


def _artifact_image(report: FinalReport, name: str, width: float) -> Image | None:
    if not report.run_id:
        return None
    path = resolve_artifact(report.run_id, name)
    if path is None:
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            w, h = im.size
        return Image(str(path), width=width, height=width * h / w)
    except Exception:
        return None


def _xray(report: FinalReport, S: dict) -> list:
    out = _section(6, "X-ray Analysis", S)
    if not report.xray_results:
        return out + _empty("No X-ray image was analysed in this run.", S)
    for result in report.xray_results:
        out.append(Paragraph(escape(result.filename or result.image_id), S["h2"]))
        out.append(_p(f"Model: {result.model_name} {result.model_version or ''} · status: "
                      f"{getattr(result.status, 'value', result.status)}", S["label"]))
        if result.pipeline:
            out.append(Paragraph("Processing pipeline (actual execution)", S["label"]))
            out.append(_table(["Stage", "Status", "Seconds", "Detail"],
                              [[s.title, s.status, f"{s.duration_seconds:.2f}" if s.duration_seconds is not None else "—",
                                s.message or ""] for s in result.pipeline], [2.2, 1.1, 0.9, 5], S))
        if result.labels:
            top = sorted(result.labels, key=lambda l: -l.score)
            out += [Spacer(1, 5), Paragraph("Model output scores (all labels)", S["label"]),
                    _table(["Label", "Score"], [[l.label, f"{l.score:.3f}"] for l in top], [4, 1.4], S)]
        exp = result.explainability
        heading = Paragraph("Grad-CAM explainability", S["h2"])
        if exp and exp.artifacts:
            by_kind = {a.kind: a for a in exp.artifacts}
            width = (CONTENT_W - 12) / 3
            cells, captions = [], []
            for kind, caption in (("original", "Model-aligned input"), ("heatmap", "Grad-CAM heatmap"),
                                  ("overlay", "Overlay")):
                art = by_kind.get(kind)
                img = _artifact_image(report, art.name, width) if art else None
                cells.append(img or _p("Image not available", S["small"]))
                captions.append(_p(caption, S["small"]))
            grid = Table([cells, captions], colWidths=[width + 4] * 3)
            grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
            out.append(KeepTogether([
                heading,
                _p(f"Target label: {exp.target_label or '—'} · layer: {exp.target_layer or '—'}", S["small"]),
                grid]))
            out.append(_p(exp.note, S["small"]))
        else:
            out.append(heading)
            out += _empty((exp.message if exp and exp.message else "Grad-CAM images were not produced for this X-ray."), S)
        out.append(Paragraph("Model scores are not diagnoses and are not calibrated probabilities. "
                             "Highlighted regions show model attention, not confirmed findings.", S["note"]))
        for lim in result.limitations:
            out.append(_p(f"• {lim}", S["small"]))
    return out


def _evidence(report: FinalReport, S: dict) -> list:
    out = _section(7, "Evidence and Verification", S)
    if not report.medical_evidence:
        return out + _empty("No evidence items were produced.", S)
    rows = []
    for item in report.medical_evidence:
        src = "; ".join(
            f"{s.source_type.value if hasattr(s.source_type, 'value') else s.source_type}:{s.source_id}"
            + (f" p.{s.page_number}" if s.page_number else "") + (f" “{s.excerpt[:120]}”" if s.excerpt else "")
            for s in item.sources) or "—"
        rows.append([item.claim, "Supported" if item.is_supported else "Not supported", item.explanation or "", src])
    out.append(_table(["Claim", "Status", "Explanation", "Sources"], rows, [3, 1.2, 3, 3.4], S))
    return out


def _limitations(report: FinalReport, S: dict) -> list:
    out = _section(8, "Limitations and Agent Execution", S)
    if report.limitations:
        out += [Paragraph(f"• {escape(l)}", S["body"]) for l in report.limitations]
    else:
        out += _empty("No additional limitations were recorded.", S)
    out.append(Paragraph("Agent execution", S["h2"]))
    if report.agent_statuses:
        out.append(_table(["Agent", "Status", "Seconds", "Error"],
                          [[a.agent_name, getattr(a.status, "value", a.status),
                            f"{a.execution_time_seconds:.2f}" if a.execution_time_seconds is not None else "—",
                            a.error or ""] for a in report.agent_statuses], [3, 1.4, 1, 4], S))
    out.append(Paragraph(escape(report.disclaimer), S["note"]))
    return out


# -------------------------------------------------------------- page chrome
class _NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas so the footer can say 'Page X of Y'."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved: list[dict] = []
        self.footer_left = ""

    def showPage(self) -> None:
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total: int) -> None:
        self.setStrokeColor(LINE)
        self.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        self.drawString(MARGIN, 10 * mm, "Decision support only — not a medical diagnosis.")
        self.drawRightString(PAGE_W - MARGIN, 10 * mm, f"Page {self._pageNumber} of {total}")


def generate_report_pdf(report: FinalReport) -> bytes:
    S = _styles()
    buffer = BytesIO()
    profile = report.patient_profile
    patient_label = (profile.full_name if profile and profile.full_name else "") or ""

    def header(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(TEAL)
        canvas.drawString(MARGIN, PAGE_H - 11 * mm, "Healthcare Analysis Report")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 11 * mm,
                               f"{patient_label}  {report.patient_id or ''}".strip())
        canvas.setStrokeColor(LINE)
        canvas.line(MARGIN, PAGE_H - 13 * mm, PAGE_W - MARGIN, PAGE_H - 13 * mm)
        canvas.restoreState()

    doc = BaseDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=20 * mm, bottomMargin=20 * mm,
        title=f"Healthcare Analysis Report {report.report_id}", author="Multi-Agent Healthcare Assistant")
    frame = Frame(MARGIN, 20 * mm, CONTENT_W, PAGE_H - 40 * mm, id="body", leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=header)])

    story: list = [
        Paragraph("Healthcare Analysis Report", S["title"]),
        Paragraph(escape(f"Report {report.report_id} · Analysis run {report.run_id or '—'} · "
                         f"Generated {_fmt_date(report.generated_at)}"), S["subtitle"]),
        Spacer(1, 6),
    ]
    for build in (_overview, _summary, _document_findings, _changes, _interactions, _xray, _evidence, _limitations):
        story += build(report, S)
    doc.build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()
