from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter
from typing import Any, Callable

from app.config import settings
from app.drugs.normalizer import parse_medication
from app.services import analysis_service, change_detection, findings_service, medical_knowledge
from app.services.patient_context import get_latest_report_for_patient
from app.services.patient_file_service import list_files
from app.services.patient_service import get_patient

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "Decision-support only: this is not a diagnosis or medical advice. "
    "Check important information with the original documents and a clinician."
)
INSUFFICIENT = "I cannot find sufficient evidence in this patient's records to answer that."

_PATIENT_ID = re.compile(r"\bpat_[0-9a-f]{12}\b", re.I)
_CLINICAL_ADVICE = re.compile(
    r"\b(should (i|he|she|they|the patient)|can (i|he|she|they) (take|stop|start|skip)|"
    r"(stop|start|increase|decrease|skip) (taking|the|his|her)|what dose|how much .{0,30}(take|give)|"
    r"prescribe|diagnos(e|is of)|do (i|they|he|she) have|what (disease|illness) |"
    r"cure|treatment (plan|option|recommend)|recommend (a|any) (drug|medication|treatment))|"
    r"هل (أوقف|اوقف|أبدأ|ابدأ|أزيد|ازيد|أقلل|اقلل|يوقف|يبدأ|يزيد|يقلل)|كم الجرعة|شو الجرعة|ما الجرعة|"
    r"(اوقف|أوقف|وقف) (الدواء|دواء)|شخّص|تشخيص",
    re.I,
)

_INTENTS: list[tuple[str, re.Pattern[str]]] = [
    ("source", re.compile(r"\b(source|where (did|does|is)|evidence|cite|citation|which (document|page|file)|origin|prove|verify)\b|مصدر|المصدر|وين (مكتوب|ذكر)|أين (ذكر|كتب)", re.I)),
    ("interactions", re.compile(r"interact|تفاعل", re.I)),
    ("medications", re.compile(r"medicat|\bdrugs?\b|taking|prescri|dosage|\bdoses?\b|pills|\bmeds\b|دواء|ادوية|أدوية|الادوية|الأدوية|علاج(ات)?ه|دوا", re.I)),
    ("changes", re.compile(r"what (has |have )?changed|\bchanges?\b|difference|what'?s new|new (finding|in)|updated|latest (medical )?report|تغير|تغيّر|تغييرات|الجديد", re.I)),
    ("xray", re.compile(r"x-?ray|radiograph|chest|grad-?cam|imaging|lung|أشعة|اشعة|الأشعة|الاشعة|رئة|صدر", re.I)),
    ("labs", re.compile(r"\blabs?\b|laborator|blood|glucose|hemoglobin|creatinine|cholesterol|results?|test|compare|trend|value|تحليل|تحاليل|فحص|فحوصات|نتائج|نتيجة|سكر|كرياتينين|كوليسترول", re.I)),
    ("allergies", re.compile(r"allerg|حساسية|حساسيه", re.I)),
    ("conditions", re.compile(r"condition|diagnos|disease|problem", re.I)),
    ("demographics", re.compile(r"\b(name|age|how old|sex|gender|born|birth|date of birth|patient id)\b|اسم|عمر|كم عمر|جنس|رقم المريض", re.I)),
    ("summary", re.compile(r"summar|history|overview|tell me about|background|records?|information|info|details|status|ملخص|لخص|نبذة|معلومات|تاريخ|حالة|حالته|حالتها|وضع|سجل", re.I)),
]

_PATIENT_CUE = re.compile(
    r"\b(patient|patient'?s|his|her|their|my|mine|this (person|case|patient)|"
    r"the (chest )?x-?ray|the (report|document|file|record|result|results|scan|upload\w*)|latest|previous|"
    r"saved|profile|uploaded|compare|taking|takes)\b|المريض|مريض|مريضنا|مريضتنا|الملف|التقرير|عنده|عندها|يأخذ|ياخذ",
    re.I,
)
_KNOWLEDGE_CUE = re.compile(
    r"^\s*(what('?s| is| are| does| causes?| happens)|how (does|do|is|are|can|long)|why (do|does|is|are)|"
    r"explain|define|describe|tell me about|can you explain|is it (safe|true|normal)|are there|which)\b|"
    r"\b(symptoms?|side effects?|causes?|risk factors?|complications?|prevent(ion)?|difference between|used for|"
    r"mechanism|normal range|interactions? (between|with)|interact with)\b|ما هو|ما هي|ماذا|شو (هو|هي|يعني|اعراض|أعراض|اسباب|أسباب)|ايش|إيش|اشرح|"
    r"أعراض|اعراض|أسباب|اسباب|مضاعفات|آثار جانبية|اثار جانبية|ما الفرق|وقاية|كيف (يعمل|تعمل)",
    re.I,
)

_STOP = set(
    "a an the of for to in on at is are was were be been this that these those and or what which "
    "who whom whose where when why how does do did me my show give tell about from with any there "
    "patient patients latest last previous document report source information extracted please can i you".split()
)


class Citations:
    """Collects numbered citations in the order they are first used."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self._keys: dict[tuple, int] = {}

    def add(self, key: tuple, **fields: Any) -> int:
        if key not in self._keys:
            self.items.append({"id": len(self.items) + 1, **fields})
            self._keys[key] = len(self.items)
        return self._keys[key]

    def finding(self, f: dict[str, Any]) -> int:
        kind = {"xray_prediction": "model_output", "drug_interaction": "dataset"}.get(
            f["category"], "document" if f["file_id"] else "profile"
        )
        return self.add(
            ("finding", f["finding_id"]), type=kind, filename=f.get("filename"),
            file_id=f["file_id"], page=f["page_number"], excerpt=(f.get("excerpt") or f["label"])[:300],
            run_id=f["run_id"], finding_id=f["finding_id"],
            verification_status=f["verification_status"],
        )

    def profile(self, field: str, text: str) -> int:
        return self.add(("profile", field), type="profile", filename=None, file_id=None,
                        page=None, excerpt=f"Saved patient profile – {field}: {text}"[:300],
                        run_id=None, finding_id=None, verification_status="not_independently_verified")

    def analysis(self, run_id: str | None, report_id: str | None, text: str) -> int:
        return self.add(("analysis", report_id or run_id, text[:40]), type="analysis",
                        filename=None, file_id=None, page=None, excerpt=text[:300],
                        run_id=run_id, finding_id=None, report_id=report_id,
                        verification_status="not_independently_verified")


def _ref(n: int) -> str:
    return f"[{n}]"


class PatientContext:
    """Everything the chat may use, loaded for exactly one patient."""

    def __init__(self, patient_id: str) -> None:
        self.patient_id = patient_id
        self.profile = get_patient(patient_id)
        self.files = list_files(patient_id)
        self.findings = findings_service.list_findings(patient_id)
        self.changes = change_detection.list_changes(patient_id)
        self.runs = analysis_service.get_patient_runs(patient_id)
        self.report = get_latest_report_for_patient(patient_id)

    def by_category(self, category: str) -> list[dict[str, Any]]:
        return [f for f in self.findings if f["category"] == category]

    def pages(self) -> list[dict[str, Any]]:
        """Page texts of this patient's documents (from stored extraction)."""
        from app.database.db import get_connection

        out = []
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT file_id, original_filename, extraction_json FROM patient_files "
                "WHERE patient_id = ? AND kind = 'document' AND extraction_json IS NOT NULL",
                (self.patient_id,),
            ).fetchall()
        for row in rows:
            for page in json.loads(row["extraction_json"]).get("pages", []):
                if page["text"].strip():
                    out.append({"file_id": row["file_id"], "filename": row["original_filename"],
                                "page": page["page_number"], "text": page["text"]})
        return out


# ---------------------------------------------------------------- answers


def _fmt_med(f: dict[str, Any]) -> str:
    d = f["details"]
    parts = [f["label"]]
    if d.get("ingredient") and d["ingredient"].lower() not in f["label"].lower():
        parts.append(f"(active ingredient: {d['ingredient']})")
    return " ".join(parts)


def _answer_medications(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    lines: list[str] = []
    if ctx.profile and ctx.profile.medications:
        n = c.profile("medications", ", ".join(ctx.profile.medications))
        lines.append(f"**Current medications in the saved profile** {_ref(n)}:")
        lines += [f"- {m}" for m in ctx.profile.medications]

    active = [f for f in ctx.by_category("medication") if f["details"].get("status", "active") == "active"]
    stopped = [f for f in ctx.by_category("medication") if f["details"].get("status") == "discontinued"]
    saved = {parse_medication(m).ingredient or m.casefold() for m in (ctx.profile.medications if ctx.profile else [])}

    extra = [f for f in active if (f["details"].get("ingredient") or "") not in saved]
    if extra:
        lines.append("\n**Mentioned in uploaded documents but not in the saved profile** "
                     "(not confirmed as current):")
        for f in extra:
            lines.append(f"- {_fmt_med(f)}, {f['filename']} p.{f['page_number']}, "
                         f"{f['observed_date'] or 'undated'} {_ref(c.finding(f))}")
    if stopped:
        lines.append("\n**Documented as stopped/discontinued (historical):**")
        for f in stopped:
            lines.append(f"- {_fmt_med(f)}, {f['filename']} p.{f['page_number']} {_ref(c.finding(f))}")

    return ("\n".join(lines), True) if lines else (
        f"{INSUFFICIENT} No medications are recorded in the profile or in the extracted documents.", False)


def _answer_interactions(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    report = ctx.report
    if report is None:
        return ("No analysis has been run for this patient yet, so no drug interaction "
                "check exists. Run an analysis first.", False)
    rid = next((r["run_id"] for r in ctx.runs if r.get("report_id") == report.report_id), None)
    found = [d for d in report.drug_interactions if d.evaluation_status == "interaction_found"]
    nf = [d for d in report.drug_interactions if d.evaluation_status == "no_interaction_found"]
    ne = [d for d in report.drug_interactions if d.evaluation_status == "not_evaluated"]
    lines = [f"From the latest analysis (report {report.report_id}):"]
    if found:
        lines.append(f"\n**Documented interactions in the dataset ({len(found)}):**")
        for d in found:
            n = c.analysis(rid, report.report_id, f"{d.drug_a} + {d.drug_b}: {d.description}")
            sev = f" Severity: {d.severity}." if d.severity else " Severity not provided by the source."
            lines.append(f"- {d.drug_a} + {d.drug_b}: {d.description}{sev} {_ref(n)}")
    else:
        lines.append("\nNo interaction was found in the dataset for the evaluated pairs.")
    if nf:
        lines.append(f"\n{len(nf)} pair(s) had no interaction record in the dataset.")
    if ne:
        lines.append(f"{len(ne)} pair(s) could not be evaluated because a medication is missing from the dataset.")
    lines.append("\n*Not finding an interaction in the dataset does not prove a combination is safe.*")
    return "\n".join(lines), True


def _answer_changes(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    meaningful = [x for x in ctx.changes if x["change_type"] not in {"previously_recorded", "unchanged"}]
    if not ctx.runs:
        return ("No analysis has been run yet, so no changes have been detected.", False)
    if not meaningful:
        return ("No changes compared with earlier records were detected in the analyses so far.", True)
    latest_run = meaningful[0]["run_id"]
    group = [x for x in meaningful if x["run_id"] == latest_run]
    lines = [f"Changes detected in the most recent analysis that found any (run {latest_run}):"]
    for x in group:
        n = c.analysis(x["run_id"], None, x["message"])
        lines.append(f"- [{x['category']}] {x['message']} (status: {x['status']}) {_ref(n)}")
    lines.append("\nThese are comparisons of extracted values, not diagnoses; pending items need your review.")
    return "\n".join(lines), True


def _answer_labs(ctx: PatientContext, c: Citations, question: str) -> tuple[str, bool]:
    labs = ctx.by_category("lab_result")
    if not labs:
        return f"{INSUFFICIENT} No laboratory values were extracted from this patient's documents.", False
    wanted = [t for t in _tokens(question) if any(t in l["label"] for l in labs)]
    by_name: dict[str, list[dict[str, Any]]] = {}
    for l in labs:
        if not wanted or any(t in l["label"] for t in wanted):
            by_name.setdefault(l["label"], []).append(l)

    lines = ["**Laboratory results from the records:**"]
    for name, items in sorted(by_name.items()):
        items.sort(key=lambda i: (i["observed_date"] or "", i["created_at"]), reverse=True)
        cur = items[0]
        d = cur["details"]
        text = f"- {name}: {d.get('value')} {d.get('unit') or ''} ({cur['observed_date'] or 'undated'}) {_ref(c.finding(cur))}"
        if d.get("reference_range"):
            text += f" – reference range from the document: {d['reference_range']}" + (f" ({d['flag']})" if d.get("flag") else "")
        prev = next((i for i in items[1:] if i["file_id"] != cur["file_id"]), None)
        if prev:
            cmp = change_detection.compare_lab(prev, cur, cur["file_id"])
            text += f"\n  - Previous: {prev['details'].get('value')} {prev['details'].get('unit') or ''} ({prev['observed_date'] or 'undated'}) {_ref(c.finding(prev))}. {cmp['message']}"
        lines.append(text)
    return "\n".join(lines), True


def _answer_xray(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    preds = ctx.by_category("xray_prediction")
    notes = [f for f in ctx.by_category("clinical_finding")]
    lines: list[str] = []
    if preds:
        run = preds[0]["run_id"]
        top = sorted([p for p in preds if p["run_id"] == run], key=lambda p: -float(p["normalized_value"] or 0))[:3]
        lines.append(f"**Chest X-ray model output (run {run})** – model scores, not diagnoses:")
        for p in top:
            lines.append(f"- {p['label']}: {float(p['normalized_value']) * 100:.1f}% {_ref(c.finding(p))}")
    if notes:
        lines.append("\n**Findings/impressions written in uploaded documents:**")
        for f in notes[:5]:
            lines.append(f"- {f['label']} ({f['filename']} p.{f['page_number']}) {_ref(c.finding(f))}")
    if not lines:
        return f"{INSUFFICIENT} No X-ray analysis or imaging findings exist for this patient.", False
    return "\n".join(lines), True


def _answer_simple(ctx: PatientContext, c: Citations, kind: str) -> tuple[str, bool]:
    p = ctx.profile
    label, saved, cat = {
        "allergies": ("Allergies", p.allergies if p else [], "allergy"),
        "conditions": ("Medical conditions", p.medical_conditions if p else [], "condition"),
    }[kind]
    lines = []
    if saved:
        lines.append(f"**{label} in the saved profile** {_ref(c.profile(kind, ', '.join(saved)))}: " + ", ".join(saved))
    docs = ctx.by_category(cat)
    if docs:
        lines.append(f"\n**{label} mentioned in documents:**")
        for f in docs:
            unc = " (uncertain wording)" if f["verification_status"] == "extracted_with_uncertainty" else ""
            lines.append(f"- {f['label']}{unc} – {f['filename']} p.{f['page_number']} {_ref(c.finding(f))}")
    return ("\n".join(lines), True) if lines else (f"{INSUFFICIENT} No {label.lower()} are recorded.", False)


def _answer_demographics(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    p = ctx.profile
    n = c.profile("demographics", f"{p.full_name}, {p.age}, {p.sex}")
    lines = [f"- **Name:** {p.full_name or 'not recorded'}",
             f"- **Age:** {p.age if p.age is not None else 'not recorded'}",
             f"- **Sex:** {p.sex or 'not recorded'}",
             f"- **Patient ID:** {p.patient_id}"]
    return "\n".join(lines) + f" {_ref(n)}", True


def _answer_summary(ctx: PatientContext, c: Citations) -> tuple[str, bool]:
    p = ctx.profile
    lines = []
    if p:
        bits = [x for x in (p.full_name, f"{p.age} years" if p.age is not None else None, p.sex) if x]
        lines.append(f"**Patient:** {', '.join(bits) or p.patient_id} {_ref(c.profile('demographics', ', '.join(bits) or p.patient_id))}")
        if p.medical_history:
            lines.append(f"**Medical history (saved profile):** {'; '.join(p.medical_history)} {_ref(c.profile('medical_history', '; '.join(p.medical_history)))}")
    for fn in (lambda: _answer_simple(ctx, c, "conditions"), lambda: _answer_simple(ctx, c, "allergies"),
               lambda: _answer_medications(ctx, c)):
        text, ok = fn()
        if ok:
            lines.append(text)
    hist = ctx.by_category("medical_history")
    if hist:
        lines.append("**Past history mentioned in documents:**")
        lines += [f"- {f['label']} ({f['filename']} p.{f['page_number']}) {_ref(c.finding(f))}" for f in hist]
    lines.append(f"\n{len(ctx.files)} file(s) and {len(ctx.runs)} analysis run(s) are on record.")
    return "\n\n".join(lines), bool(p)


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in _STOP]


def _answer_source(ctx: PatientContext, c: Citations, question: str) -> tuple[str, bool]:
    terms = _tokens(question)
    scored = []
    for f in ctx.findings:
        hay = f"{f['label']} {f['normalized_value'] or ''} {json.dumps(f['details'])}".lower()
        score = sum(1 for t in terms if t in hay)
        if score:
            scored.append((score, f))
    if not scored:
        return (f"{INSUFFICIENT} Name the medication, condition or lab value you want the source of.", False)
    scored.sort(key=lambda s: -s[0])
    lines = ["Sources found for your question:"]
    for _, f in scored[:5]:
        status = findings_service.VERIFICATION_LABELS.get(f["verification_status"], f["verification_status"])
        where = f"{f['filename']} p.{f['page_number']}" if f["filename"] else ("analysis run " + str(f["run_id"]))
        lines.append(f"- **{f['label']}** – {where}; status: {status}; "
                     f"excerpt: “{(f['excerpt'] or '')[:160]}” {_ref(c.finding(f))}")
    return "\n".join(lines), True


# ---------------------------------------------------- open-question search


def _score_passages(question: str, passages: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any]]]:
    terms = _tokens(question)
    if not terms:
        return []
    docs = [Counter(_tokens(p["text"])) for p in passages]
    n = len(passages) or 1
    scored = []
    for passage, tf in zip(passages, docs):
        score = 0.0
        for t in terms:
            if tf[t]:
                df = sum(1 for d in docs if d[t])
                score += (1 + math.log(tf[t])) * (math.log((n + 1) / df) + 1)
        if score:
            scored.append((score, passage))
    return sorted(scored, key=lambda s: -s[0])


def _answer_search(ctx: PatientContext, c: Citations, question: str,
                   explainer: Callable[[str, list[dict[str, Any]]], dict[str, Any] | None] | None):
    passages = ctx.pages() + [
        {"file_id": f["file_id"], "filename": f["filename"], "page": f["page_number"],
         "text": f"{f['label']} {f['excerpt'] or ''}", "finding_id": f["finding_id"]}
        for f in ctx.findings if f["category"] not in {"xray_prediction", "drug_interaction"}
    ]
    hits = _score_passages(question, passages)[:3]
    if not hits:
        return f"{INSUFFICIENT}", False, "deterministic"

    ids = {}
    for _, p in hits:
        ids[c.add(("page", p["file_id"], p["page"], p["text"][:30]), type="document",
                  filename=p["filename"], file_id=p["file_id"], page=p["page"],
                  excerpt=p["text"][:300], run_id=None, finding_id=p.get("finding_id"),
                  verification_status="not_independently_verified")] = p

    if explainer is not None:
        try:
            result = explainer(question, [{"id": i, **p} for i, p in ids.items()])
        except Exception:
            logger.exception("LLM explanation failed; using extracts")
            result = None
        if result and result.get("answer"):
            used = [i for i in result.get("cited_ids", []) if i in ids]
            if used:  # discard answers that cite nothing retrieved
                return result["answer"], True, "llm_grounded"

    lines = ["I could not match this to a specific record type, but these excerpts from the patient's records look relevant:"]
    for i, p in ids.items():
        lines.append(f"- {p['filename']} p.{p['page']}: “{p['text'][:200].strip()}” {_ref(i)}")
    return "\n".join(lines), True, "deterministic"


def default_explainer() -> Callable | None:
    """Optional LLM that may only rephrase the retrieved excerpts."""
    if not (settings.use_llm_medical_qa and settings.openrouter_api_key):
        return None

    def explain(question: str, passages: list[dict[str, Any]]):
        from pydantic import BaseModel, Field

        from app.services.llm_polisher import get_llm

        class Out(BaseModel):
            answer: str = Field(min_length=1)
            cited_ids: list[int] = Field(default_factory=list)

        context = "\n\n".join(f"[{p['id']}] ({p['filename']} p.{p['page']}) {p['text']}" for p in passages)
        out = get_llm().with_structured_output(Out, method="function_calling").invoke([
            ("system", "Answer ONLY from the numbered excerpts. Cite with [n]. If they do not "
                       "contain the answer, say you cannot find sufficient evidence. Never diagnose, "
                       "never recommend starting/stopping treatment, never add outside facts."),
            ("human", f"Question: {question}\n\nExcerpts:\n{context}"),
        ])
        return {"answer": out.answer, "cited_ids": out.cited_ids}

    return explain


# ------------------------------------------------------------------ entry


_RECORD_WORDS = re.compile(r"\b(records?|information|info|details|data|chart|files?|case)\b|سجل|سجلات|معلومات|بيانات", re.I)


def _mentions_patient(question: str, profile=None) -> bool:
    """The question is about the open patient: generic cues, record words, or the patient's own name."""
    if _PATIENT_CUE.search(question) or _RECORD_WORDS.search(question):
        return True
    name = (getattr(profile, "full_name", "") or "").lower()
    tokens = {t for t in re.findall(r"[^\W\d_]{3,}", name)}
    return bool(tokens and tokens & set(re.findall(r"[^\W\d_]{3,}", question.lower())))


def looks_like_knowledge_question(question: str, profile=None) -> bool:
    return bool(_KNOWLEDGE_CUE.search(question)) and not _mentions_patient(question, profile)


def classify(question: str, profile=None) -> str:
    if _CLINICAL_ADVICE.search(question):
        return "clinical_advice"
    if looks_like_knowledge_question(question, profile):
        return "medical_knowledge"
    for name, pattern in _INTENTS:
        if pattern.search(question):
            return name
    return "search"


_REPHRASE_CUE = re.compile(
    r"\b(again|rephrase|reword|differently|simpler|simplify|don'?t understand|do not understand|didn'?t understand|"
    r"not clear|unclear|explain (it|that) (again|better|more))\b|مرة (ثانية|تانية|اخرى|أخرى)|وضّح|وضح|ما فهمت|مش فاهم|"
    r"بطريقة (ثانية|أبسط|ابسط|تانية)|أبسط|ابسط|اعد|أعد",
    re.I,
)

_STYLE_BY_LEVEL = {
    1: "The user asked this before and wants it explained differently. Use different wording AND a different "
       "structure than your previous answer; simpler words and one short everyday example where it helps.",
    2: "The user still is not satisfied after two explanations. Give a very short, plain-language version: at most "
       "3 short bullet points, no jargon, and offer to focus on whichever part is unclear.",
}


def _norm_tokens(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.lower())) - _STOP


def _similar(a: str, b: str) -> bool:
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return a.strip().lower() == b.strip().lower()
    return len(ta & tb) / len(ta | tb) >= 0.7


def _rephrase_info(question: str, history: list[dict[str, str]] | None) -> tuple[str, int, str | None]:
    """(effective question, rephrase level, previous assistant answer)."""
    history = history or []
    users = [m["content"] for m in history if m["role"] == "user"]
    previous_answer = next((m["content"] for m in reversed(history) if m["role"] == "assistant"), None)
    if not users:
        return question, 0, None
    cue = bool(_REPHRASE_CUE.search(question)) and len(_norm_tokens(question)) <= 3
    effective = users[-1] if cue else question
    level = sum(1 for u in users if _similar(u, effective)) + (0 if not cue else 0)
    if cue:
        level = max(level, 1)
    return effective, min(level, 2), previous_answer if level else None


def _style_text(level: int, previous: str | None) -> str | None:
    if not level:
        return None
    text = _STYLE_BY_LEVEL[min(level, 2)]
    if previous:
        text += f"\nYour previous answer (do not repeat its wording or layout):\n{previous[:1500]}"
    return text


def _short_version(answer: str) -> str:
    """Deterministic 'other wording': the same facts as one compact summary."""
    bullets = [re.sub(r"^\s*[-*]\s*", "", l).strip() for l in answer.splitlines() if re.match(r"^\s*[-*]\s", l)]
    plain = [re.sub(r"\*+", "", b) for b in bullets[:6]]
    if not plain:
        return answer
    return "Here it is in short:\n\n" + "\n".join(f"{i}. {b}" for i, b in enumerate(plain, 1))


def _arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def _first_name(profile) -> str:
    return (profile.full_name or "").split(" ")[0] if profile and profile.full_name else "the patient"


_FOLLOW_UP = re.compile(
    r"^\s*(and|also|what about|how about|then|so|ok(ay)?|but|why)\b|\b(it|its|that|this|they|them|their|those|these|"
    r"he|she|him|his|her|hers)\b|^\s*(و|طيب|طب|وكمان|وشو|وماذا|يعني)|هذا|هاد|هاي|هذه|ذلك|منه|منها|عنه|عنها|كمان",
    re.I,
)


def _looks_like_follow_up(question: str) -> bool:
    return bool(_FOLLOW_UP.search(question)) or len(_norm_tokens(question)) <= 2


def _resolve_context(question: str, history: list[dict[str, str]] | None, llm) -> tuple[str, str]:
    """Return (standalone question for answering, deterministic fallback for retrieval)."""
    history = history or []
    users = [m["content"] for m in history if m["role"] == "user"]
    if not users or not _looks_like_follow_up(question):
        return question, question
    combined = f"{question} (regarding the earlier question: {users[-1]})"
    if llm is not None:
        try:
            standalone = (llm.contextualize(question, history) or "").strip()
            if standalone and len(standalone) <= 400:
                return standalone, standalone
        except Exception:
            logger.exception("Follow-up resolution failed; using the earlier question as context")
    return question, combined


_DEFAULT = object()


def _compose_patient_answer(llm, question: str, facts: str, valid_refs: set[int],
                            style: str | None = None) -> str | None:
    """Let the LLM rewrite deterministic facts as friendly Markdown; reject anything not in the facts."""
    try:
        text = llm.compose(question, facts, style) if style else llm.compose(question, facts)
    except Exception:
        logger.exception("LLM answer composition failed; using the deterministic answer")
        return None
    used = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    if not used <= valid_refs or not medical_knowledge.numbers_are_supported(text, facts):
        logger.warning("Rejected LLM rewrite that was not supported by the facts")
        return None
    return text.strip()


def _no_ai_response(base: dict[str, Any], question: str, reason: str | None = None) -> dict[str, Any]:
    ar = _arabic(question)
    answer = ("المساعد الذكي (AI) غير متصل حالياً، لذلك لا أستطيع الإجابة عن الأسئلة الطبية العامة. "
              "تأكد من مفتاح OPENROUTER_API_KEY ومن اتصال الإنترنت. الأسئلة عن سجلات المريض ما زالت تعمل."
              if ar else
              "The AI assistant is not connected right now, so I can't answer general medical questions. "
              "Please check the OPENROUTER_API_KEY in the .env file and your internet connection. "
              "Questions about this patient's records still work.")
    return {**base, "intent": "medical_knowledge", "status": "llm_unavailable", "generated_by": "deterministic",
            "answer": answer, "citations": [], "limitations": [reason] if reason else []}


def _out_of_scope_response(base: dict[str, Any], question: str) -> dict[str, Any]:
    ar = _arabic(question)
    answer = ("أنا مساعد متخصص في المجال الطبي فقط 🩺 — أستطيع الإجابة عن أسئلة تخص المريض المفتوح أو عن معلومات "
              "طبية عامة مع ذكر المصادر. جرّب سؤالاً طبياً، مثل: «ما أعراض الالتهاب الرئوي؟»."
              if ar else
              "I'm a medical assistant, so I can only help with health topics 🩺 — questions about this patient's "
              "records, or general medical information with sources. Try something like “What are the symptoms "
              "of pneumonia?”")
    return {**base, "intent": "out_of_scope", "status": "out_of_scope", "generated_by": "deterministic",
            "answer": answer, "citations": [], "limitations": []}


def _greeting_response(base: dict[str, Any], question: str, profile) -> dict[str, Any]:
    name = _first_name(profile)
    if _arabic(question):
        answer = (f"أهلاً! 😊 أنا مساعدك الطبي. اسألني عن سجلات {name} (الأدوية، التحاليل، الأشعة، التغييرات) "
                  "أو عن أي معلومة طبية عامة وسأجيبك مع المصادر.")
    else:
        answer = (f"Hi there! 😊 I'm your medical assistant. Ask me about {name}'s records (medicines, test results, "
                  "X-rays, changes) or any general medical question and I'll answer with sources.")
    return {**base, "intent": "smalltalk", "status": "answered", "generated_by": "deterministic",
            "answer": answer, "citations": [], "limitations": []}


def _knowledge_response(base: dict[str, Any], question: str, llm, style: str | None = None) -> dict[str, Any] | None:
    """Documented-source answer. Returns None only when the question is medical but no source exists."""
    if llm is None:
        return _no_ai_response(base, question) if medical_knowledge.is_medical(question) \
            else _out_of_scope_response(base, question)
    result = medical_knowledge.answer(question, llm, style)
    if result.get("error") == "llm_failed":
        return _no_ai_response(base, question, "The AI service did not respond to this request.")
    if not result["sources"]:
        if not medical_knowledge.is_medical(question, llm):
            return _out_of_scope_response(base, question)
        return None
    items = [{"id": src["id"], "type": "medical_source", "title": src["title"],
              "source_name": src["source_name"], "url": src["url"], "excerpt": src["text"][:300],
              "kind": src["kind"], "filename": None, "file_id": None, "page": None, "run_id": None,
              "finding_id": None, "verification_status": "documented_source"}
             for src in result["sources"]]
    return {**base, "intent": "medical_knowledge", "status": "answered",
            "generated_by": result["generated_by"], "answer": result["answer"], "citations": items,
            "limitations": ["General medical information from the cited sources; it is not specific to this "
                            "patient and is not medical advice.",
                            "Sources are summaries; a clinician should confirm anything that affects care."]}


def ask(patient_id: str, question: str, explainer=None, llm: Any = _DEFAULT,
        history: list[dict[str, str]] | None = None) -> dict[str, Any] | None:
    ctx = PatientContext(patient_id)
    if ctx.profile is None:
        return None
    if llm is _DEFAULT:
        llm = medical_knowledge.default_llm()
    original_question = question
    question, level, previous = _rephrase_info(question, history)
    style = _style_text(level, previous)
    retrieval_question = question
    if not level:
        question, retrieval_question = _resolve_context(question, history, llm)

    base = {"question": original_question, "patient_id": patient_id, "disclaimer": DISCLAIMER}
    other = {m.lower() for m in _PATIENT_ID.findall(question)} - {patient_id.lower()}
    if other:
        return {**base, "intent": "isolation", "status": "declined", "generated_by": "deterministic",
                "answer": "I can only answer about the patient whose profile is open. "
                          "Open the other patient's profile to ask about them.",
                "citations": [], "limitations": ["Cross-patient questions are not allowed."]}

    if medical_knowledge.is_greeting(original_question):
        return _greeting_response(base, original_question, ctx.profile)

    intent = classify(question, ctx.profile)
    if intent == "search" and retrieval_question != question:
        intent = classify(retrieval_question, ctx.profile)  # bare follow-up: lean on the earlier question
        if intent not in {"medical_knowledge", "search"}:
            question = retrieval_question
    c = Citations()
    generated_by = "deterministic"

    if intent == "clinical_advice":
        answer = ("I can't diagnose conditions or recommend starting, stopping or changing treatment. "
                  "I can show what is documented for this patient (medications, results, findings, "
                  "documented interactions) and general information from medical sources. "
                  "Please discuss decisions with a qualified clinician.")
        return {**base, "intent": intent, "status": "declined", "generated_by": generated_by,
                "answer": answer, "citations": [], "limitations": []}

    if intent == "medical_knowledge":
        response = _knowledge_response(base, retrieval_question, llm, style)
        if response is not None:
            return {**response, "rephrased": bool(level)}
        # no documented source: maybe it was about the patient after all
        text, found, how = _answer_search(ctx, c, question,
                                          explainer if explainer is not None else default_explainer())
        if found:
            return {**base, "intent": "search", "status": "answered", "generated_by": how, "answer": text,
                    "citations": c.items, "limitations": ["Answers are limited to information recorded for this patient."],
                    "rephrased": bool(level)}
        return {**base, "intent": intent, "status": "insufficient_evidence", "generated_by": generated_by,
                "answer": "I could not find a documented medical source that answers this question, so I "
                          "won't guess. Try rephrasing it, or ask a doctor or pharmacist.",
                "citations": [], "limitations": ["No supporting source was found."]}

    ok = True
    if intent == "medications":
        answer, ok = _answer_medications(ctx, c)
    elif intent == "interactions":
        answer, ok = _answer_interactions(ctx, c)
    elif intent == "changes":
        answer, ok = _answer_changes(ctx, c)
    elif intent == "xray":
        answer, ok = _answer_xray(ctx, c)
    elif intent == "labs":
        answer, ok = _answer_labs(ctx, c, question)
    elif intent in {"allergies", "conditions"}:
        answer, ok = _answer_simple(ctx, c, intent)
    elif intent == "demographics":
        answer, ok = _answer_demographics(ctx, c)
    elif intent == "summary":
        answer, ok = _answer_summary(ctx, c)
    elif intent == "source":
        answer, ok = _answer_source(ctx, c, question)
    else:
        answer, ok, generated_by = _answer_search(
            ctx, c, question, explainer if explainer is not None else default_explainer())
        if not ok and not _mentions_patient(question, ctx.profile):
            # not in the records and not about the patient: try documented medical sources
            response = _knowledge_response(base, retrieval_question, llm, style)
            if response is not None:
                return {**response, "rephrased": bool(level)}
            if llm is not None and not medical_knowledge.is_medical(question, llm):
                return _out_of_scope_response(base, question)

    if ok and llm is not None and generated_by == "deterministic" and c.items:
        rewritten = _compose_patient_answer(llm, question, answer, {i["id"] for i in c.items}, style)
        if rewritten:
            answer, generated_by = rewritten, "llm"
    if ok and generated_by == "deterministic" and c.items:
        if level:
            answer = _short_version(answer)
        answer = f"Sure! Here's what I found for **{_first_name(ctx.profile)}**:\n\n{answer}"

    limitations = ["Answers are limited to information recorded for this patient."]
    if any(i["verification_status"] == "extracted_with_uncertainty" for i in c.items):
        limitations.append("Some cited items were extracted with uncertainty.")
    if any(i["type"] == "model_output" for i in c.items):
        limitations.append("Model outputs are not diagnoses or calibrated probabilities.")

    return {**base, "intent": intent, "status": "answered" if ok else "insufficient_evidence",
            "generated_by": generated_by, "answer": answer, "citations": c.items,
            "limitations": limitations, "rephrased": bool(level)}
