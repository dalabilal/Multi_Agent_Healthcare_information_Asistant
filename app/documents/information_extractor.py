from __future__ import annotations

import re
from datetime import date, datetime, timezone

from app.drugs.normalizer import non_medication_reason, parse_medications
from shared.schemas import DocumentResult, ExtractedField, LabResult

EXTRACTOR_VERSION = "2.0"

VERIFIED = "verified_from_source"
UNCERTAIN = "extracted_with_uncertainty"
UNVERIFIED = "not_independently_verified"

KNOWN_CONDITIONS = [
    "type 2 diabetes",
    "type 1 diabetes",
    "diabetes",
    "hypertension",
    "asthma",
    "pneumonia",
    "anemia",
    "heart failure",
    "chronic kidney disease",
    "coronary artery disease",
    "atrial fibrillation",
    "copd",
    "cancer",
    "hyperlipidemia",
    "hypothyroidism",
    "hyperthyroidism",
    "stroke",
    "epilepsy",
    "depression",
    "tuberculosis",
    "pleural effusion",
    "pneumothorax",
    "cardiomegaly",
]

# (alias as written in documents, canonical name)
LAB_ALIASES = [
    ("hemoglobin a1c", "hemoglobin a1c"),
    ("hba1c", "hemoglobin a1c"),
    ("glucose (fasting)", "glucose"),
    ("fasting glucose", "glucose"),
    ("white blood cells", "white blood cells"),
    ("red blood cells", "red blood cells"),
    ("ldl cholesterol", "ldl cholesterol"),
    ("hdl cholesterol", "hdl cholesterol"),
    ("total cholesterol", "cholesterol"),
    ("triglycerides", "triglycerides"),
    ("hemoglobin", "hemoglobin"),
    ("hematocrit", "hematocrit"),
    ("creatinine", "creatinine"),
    ("cholesterol", "cholesterol"),
    ("platelets", "platelets"),
    ("potassium", "potassium"),
    ("calcium", "calcium"),
    ("sodium", "sodium"),
    ("glucose", "glucose"),
    ("bilirubin", "bilirubin"),
    ("albumin", "albumin"),
    ("ferritin", "ferritin"),
    ("egfr", "egfr"),
    ("tsh", "tsh"),
    ("inr", "inr"),
    ("crp", "crp"),
    ("alt", "alt"),
    ("ast", "ast"),
    ("wbc", "wbc"),
    ("rbc", "rbc"),
]

NUMBER_PATTERN = re.compile(r"^[-+]?\d+(?:\.\d+)?$")

_UNIT = r"(?:[A-Za-zµμ%][A-Za-z0-9µμ%^*./\-]*(?:/[A-Za-zµμ0-9^*.]+)?)"
_UNIT_RE = re.compile(rf"^({_UNIT})")
_RANGE_RE = re.compile(
    r"(?:\(|\[|\bref(?:erence)?(?:\s*range)?\s*[:=]?\s*|\bnormal\s*[:=]?\s*)?"
    r"(?P<range>(?:[<>]=?\s*\d+(?:\.\d+)?)|(?:\d+(?:\.\d+)?\s*[-–to]+\s*\d+(?:\.\d+)?))"
    r"\s*(?:\)|\])?",
    re.IGNORECASE,
)
_FLAG_RE = re.compile(r"\b(H|L|HIGH|LOW|HH|LL)\b")

_HEADINGS: list[tuple[str, re.Pattern[str]]] = [
    ("discontinued_medications", re.compile(r"^(?:discontinued|stopped|ceased)\s+medications?$|^medications?\s+(?:stopped|discontinued)$", re.I)),
    ("medications", re.compile(r"^(?:(?:current|prescribed|discharge|home|admission|active)\s+)?(?:medications?|meds|medication list)(?:\s+on\s+admission)?$", re.I)),
    ("allergies", re.compile(r"^(?:known\s+)?allerg(?:y|ies)(?:\s+and\s+reactions?)?$", re.I)),
    ("history", re.compile(r"^(?:past\s+)?(?:medical|surgical)\s+history$|^pmh$|^history$", re.I)),
    ("conditions", re.compile(r"^(?:medical\s+conditions?|diagnos[ie]s|chronic\s+conditions?|problem\s+list|active\s+problems)$", re.I)),
    ("findings", re.compile(r"^(?:impression|findings?|conclusions?|assessment|radiology\s+findings?|clinical\s+notes?)$", re.I)),
]

_OTHER_HEADINGS = re.compile(
    r"^(?:patient\s+(?:identification|information|id|name)|laboratory\s+results?|lab\s+results?|"
    r"presenting\s+information|imaging\s+note|testing\s+objective|plan|vitals?|examination|"
    r"physical\s+exam(?:ination)?|signature|date|report|reason\s+for\s+(?:visit|admission)|"
    r"full\s+name|name|age|sex|gender)$",
    re.I,
)


def _heading_category(title: str) -> str | None:
    title = re.sub(r"\s+", " ", title.strip(" :-"))
    for category, pattern in _HEADINGS:
        if pattern.match(title):
            return category
    if _OTHER_HEADINGS.match(title):
        return "other"
    return None


_HEADING_LINE = re.compile(r"^(?P<title>[A-Za-z][A-Za-z /&()-]{1,45}?)\s*:\s*(?P<rest>.*)$")


def _iter_sections(text: str):
    """Yield (category, items) where items are (text, source_line).

    ``rest`` text on the heading line is an inline value; in that case no
    following lines are collected (they belong to other headings/fields).
    """
    lines = [line.strip() for line in text.splitlines()]
    index = 0
    while index < len(lines):
        line = lines[index]
        title, rest = None, ""

        match = _HEADING_LINE.match(line)
        if match and _heading_category(match.group("title")):
            title, rest = match.group("title"), match.group("rest").strip()
        elif line and _heading_category(line) in {
            "medications", "discontinued_medications", "allergies",
            "history", "conditions", "findings",
        }:
            title = line

        if title is None:
            index += 1
            continue

        category = _heading_category(title)
        items: list[tuple[str, str]] = []

        if rest:
            items.append((rest, line))
            index += 1
        else:
            index += 1
            blank_run = 0
            while index < len(lines):
                follow = lines[index]
                if not follow:
                    blank_run += 1
                    if blank_run >= 2 or category == "findings":
                        break
                    index += 1
                    continue
                follow_match = _HEADING_LINE.match(follow)
                if (follow_match and _heading_category(follow_match.group("title"))) or (
                    _heading_category(follow) is not None
                ):
                    break
                if blank_run and (":" in follow or len(follow.split()) > 6):
                    break  # after a blank line only short list entries continue
                blank_run = 0
                items.append((follow, follow))
                index += 1

        yield category, items


def _bullet_strip(text: str) -> str:
    text = re.sub(r"^[\s\-\*\u2022\u25cf>]+", "", text.strip())
    return re.sub(r"^\(?\d{1,2}[.)]\s+", "", text).strip()


def _verification(excerpt: str, page_text: str, uncertain: bool) -> str:
    """Verified only when the excerpt really occurs on the cited page."""
    norm = lambda value: " ".join(value.lower().split())  # noqa: E731
    if uncertain:
        return UNCERTAIN
    return VERIFIED if norm(excerpt) in norm(page_text) else UNVERIFIED


def extract_patient_id(document: DocumentResult) -> ExtractedField | None:
    """Extract patient ID from same-line or next-line PDF text."""

    same_line_pattern = re.compile(
        r"^\s*Patient\s+(?:ID|Identifier)\s*[:#]\s*"
        r"([A-Za-z0-9][A-Za-z0-9_-]*)\s*$",
        re.IGNORECASE,
    )
    heading_pattern = re.compile(
        r"^\s*Patient\s+(?:ID|Identifier)\s*[:#]?\s*$", re.IGNORECASE
    )
    id_value_pattern = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_-]*)\s*$")

    for page in document.pages:
        lines = page.text.splitlines()

        for index, line in enumerate(lines):
            match = same_line_pattern.match(line)
            if match:
                return ExtractedField(
                    value=match.group(1),
                    source_page=page.page_number,
                    confidence=0.95,
                    excerpt=line.strip(),
                    verification_status=VERIFIED,
                )

            if heading_pattern.match(line):
                for next_line in lines[index + 1:]:
                    if not next_line.strip():
                        continue
                    value_match = id_value_pattern.match(next_line)
                    if value_match:
                        return ExtractedField(
                            value=value_match.group(1),
                            source_page=page.page_number,
                            confidence=0.95,
                            excerpt=f"{line.strip()} {next_line.strip()}",
                            verification_status=VERIFIED,
                        )
                    break

    return None


_NAME_VALUE = re.compile(r"^[^\W\d_]+(?:[ '.\-][^\W\d_]+){0,3}$", re.UNICODE)


def extract_demographics(
    document: DocumentResult,
) -> tuple[ExtractedField | None, ExtractedField | None, ExtractedField | None]:
    """Extract patient name, age and sex when explicitly labelled."""
    name = age = sex = None

    for page in document.pages:
        lines = [line.strip() for line in page.text.splitlines()]

        for index, line in enumerate(lines):
            if name is None:
                match = re.match(
                    r"^(?:patient\s+name|full\s+name|name)\s*[:\-]?\s*(.*)$", line, re.I
                )
                if match:
                    value = match.group(1).strip()
                    if not value:  # name on the next non-empty line
                        value = next((l for l in lines[index + 1:index + 3] if l), "")
                    if value and _NAME_VALUE.match(value) and len(value) <= 60:
                        name = ExtractedField(
                            value=value, source_page=page.page_number,
                            confidence=0.85, excerpt=line,
                            verification_status=VERIFIED,
                        )

            if age is None:
                match = re.search(r"(?:^|[\s|,;])age\s*[:\-]?\s*(\d{1,3})\b(?!\s*[-/])", line, re.I)
                if match and 0 <= int(match.group(1)) <= 130:
                    age = ExtractedField(
                        value=match.group(1), source_page=page.page_number,
                        confidence=0.9, excerpt=line, verification_status=VERIFIED,
                    )

            if sex is None:
                match = re.search(
                    r"(?:^|[\s|,;])(?:sex|gender)\s*[:\-]\s*(male|female|m|f|other)\b", line, re.I
                )
                if match:
                    raw = match.group(1).lower()
                    value = {"m": "Male", "f": "Female"}.get(raw, raw.capitalize())
                    sex = ExtractedField(
                        value=value, source_page=page.page_number,
                        confidence=0.9, excerpt=line, verification_status=VERIFIED,
                    )

    return name, age, sex


_MONTHS = {
    m: i for i, m in enumerate(
        ["january", "february", "march", "april", "may", "june", "july",
         "august", "september", "october", "november", "december"], start=1)
}
_MONTHS.update({k[:3]: v for k, v in list(_MONTHS.items())})

_DATE_LABEL = re.compile(
    r"(?P<label>date\s+of\s+(?:examination|exam|study|service|collection|report|visit|imaging|test)|"
    r"(?:examination|exam|study|collection|report|visit|test|specimen|sample)\s+date|"
    r"specimen\s+collected|collected(?:\s+on)?|examined(?:\s+on)?|date)"
    r"\s*[:\-]?\s*(?P<value>.+)$",
    re.I,
)
_DATE_VALUES = [
    ("iso", re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    ("num", re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b")),
    ("dmy_text", re.compile(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")),
    ("mdy_text", re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b")),
]


def parse_date(value: str) -> tuple[str, bool] | None:
    """Return (ISO date, is_ambiguous) or None when no valid date is found."""
    for kind, pattern in _DATE_VALUES:
        match = pattern.search(value)
        if not match:
            continue
        a, b, c = match.groups()
        ambiguous = False
        try:
            if kind == "iso":
                year, month, day = int(a), int(b), int(c)
            elif kind == "num":
                first, second, year = int(a), int(b), int(c)
                if first > 12:
                    day, month = first, second
                elif second > 12:
                    month, day = first, second
                else:
                    day, month = first, second  # day-first, flagged uncertain
                    ambiguous = first != second
            elif kind == "dmy_text":
                day, year = int(a), int(c)
                month = _MONTHS.get(b.lower())
            else:
                day, year = int(b), int(c)
                month = _MONTHS.get(a.lower())
            if not month:
                continue
            parsed = date(year, month, day)
        except ValueError:
            continue
        if parsed.year < 1900 or parsed > date.today().replace(year=date.today().year + 1):
            continue
        return parsed.isoformat(), ambiguous
    return None


def extract_exam_dates(document: DocumentResult) -> list[ExtractedField]:
    """Extract labelled examination/collection/report dates (never birth dates)."""
    dates: list[ExtractedField] = []
    for page in document.pages:
        for line in page.text.splitlines():
            line = line.strip()
            if re.search(r"birth|dob|d\.o\.b", line, re.I):
                continue
            match = _DATE_LABEL.search(line)
            if not match:
                continue
            parsed = parse_date(match.group("value"))
            if not parsed:
                continue
            iso, ambiguous = parsed
            dates.append(
                ExtractedField(
                    value=iso, source_page=page.page_number,
                    confidence=0.6 if ambiguous else 0.9,
                    is_uncertain=ambiguous, excerpt=line,
                    normalized=match.group("label").lower(),
                    verification_status=UNCERTAIN if ambiguous else VERIFIED,
                )
            )
    return dates


def choose_document_date(dates: list[ExtractedField]) -> str | None:
    """Pick the date used for the clinical event (certain dates first)."""
    if not dates:
        return None
    priority = ("exam", "study", "collect", "specimen", "service", "imaging", "test")

    def rank(field: ExtractedField) -> tuple[int, int]:
        label = field.normalized or ""
        return (
            1 if field.is_uncertain else 0,
            0 if any(word in label for word in priority) else 1,
        )

    return sorted(dates, key=rank)[0].value

_STATUS_PREFIX = re.compile(r"^(?:stopped|discontinued|d/c|ceased|hold)\b[:\s-]*", re.I)


def extract_medications(
    document: DocumentResult,
    ignored: list[str] | None = None,
) -> list[ExtractedField]:
    """Extract medications from medication sections only.

    Each line is parsed into ingredient, dose, frequency and route. Lines that
    are not medications (identifiers, headings, narrative text) are rejected.
    """
    medications: list[ExtractedField] = []
    seen: set[tuple[str, str | None, str | None, int]] = set()
    ignored = ignored if ignored is not None else []

    for page in document.pages:
        for category, items in _iter_sections(page.text):
            if category not in {"medications", "discontinued_medications"}:
                continue

            for text, source_line in items:
                text = _bullet_strip(text)
                status = "discontinued" if category == "discontinued_medications" else "active"
                prefix = _STATUS_PREFIX.match(text)
                if prefix:
                    status, text = "discontinued", text[prefix.end():]

                for parsed in parse_medications(text, strict=True):
                    if not parsed.is_medication or not parsed.ingredient:
                        if parsed.original.strip():
                            ignored.append(
                                f"{parsed.original.strip()} "
                                f"({parsed.rejection_reason or 'not a medication'})"
                            )
                        continue

                    key = (parsed.ingredient, parsed.dose, parsed.frequency, page.page_number)
                    if key in seen:
                        continue
                    seen.add(key)

                    uncertain = parsed.uncertain
                    confidence = (
                        0.55 if uncertain else 0.92 if parsed.dose else 0.85
                    )
                    medications.append(
                        ExtractedField(
                            value=parsed.original.strip(),
                            source_page=page.page_number,
                            confidence=confidence,
                            is_uncertain=uncertain,
                            excerpt=source_line,
                            normalized=parsed.ingredient,
                            brand=parsed.brand,
                            dose=parsed.dose,
                            frequency=parsed.frequency,
                            route=parsed.route,
                            status=status,
                            verification_status=_verification(
                                parsed.original, page.text, uncertain
                            ),
                        )
                    )

    return medications


def extract_allergies(
    document: DocumentResult, ignored: list[str] | None = None
) -> list[ExtractedField]:
    allergies: list[ExtractedField] = []
    ignored = ignored if ignored is not None else []
    seen: set[str] = set()

    for page in document.pages:
        for category, items in _iter_sections(page.text):
            if category != "allergies":
                continue
            for text, source_line in items:
                for part in re.split(r"[;,]", _bullet_strip(text)):
                    part = part.strip(" .")
                    if not part:
                        continue
                    if re.fullmatch(
                        r"(?:nkda|nka|no known (?:drug )?allerg(?:y|ies)|none(?: known)?|nil)",
                        part, re.I,
                    ):
                        value, normalized = "No known allergies", "nkda"
                    else:
                        reason = non_medication_reason(part)
                        if reason or len(part.split()) > 6:
                            ignored.append(f"{part} ({reason or 'too long for an allergy entry'})")
                            continue
                        value, normalized = part, part.lower()
                    if normalized in seen:
                        continue
                    seen.add(normalized)
                    allergies.append(
                        ExtractedField(
                            value=value, source_page=page.page_number,
                            confidence=0.85, excerpt=source_line,
                            normalized=normalized,
                            verification_status=_verification(part, page.text, False),
                        )
                    )
    return allergies


def extract_medical_history(
    document: DocumentResult, ignored: list[str] | None = None
) -> list[ExtractedField]:
    history: list[ExtractedField] = []
    ignored = ignored if ignored is not None else []
    seen: set[str] = set()

    for page in document.pages:
        for category, items in _iter_sections(page.text):
            if category != "history":
                continue
            for text, source_line in items:
                for part in re.split(r";|,(?=\s*[A-Za-z])", _bullet_strip(text)):
                    part = part.strip(" .")
                    if not part:
                        continue
                    reason = non_medication_reason(part)
                    if (
                        reason in {"looks like an identifier or code", "looks like a file name",
                                   "looks like a URL or e-mail address", "contains no letters"}
                        or len(part.split()) > 14
                    ):
                        ignored.append(f"{part} ({reason or 'too long'})")
                        continue
                    if part.lower() in seen:
                        continue
                    seen.add(part.lower())
                    history.append(
                        ExtractedField(
                            value=part, source_page=page.page_number,
                            confidence=0.8, excerpt=source_line,
                            verification_status=_verification(part, page.text, False),
                        )
                    )
    return history


def extract_findings(document: DocumentResult) -> list[ExtractedField]:
    """Impression/findings/conclusion lines (kept verbatim, never rewritten)."""
    findings: list[ExtractedField] = []
    seen: set[str] = set()
    for page in document.pages:
        for category, items in _iter_sections(page.text):
            if category != "findings":
                continue
            for text, source_line in items[:6]:
                text = _bullet_strip(text)
                if len(text) < 4 or text.lower() in seen or len(text) > 400:
                    continue
                seen.add(text.lower())
                findings.append(
                    ExtractedField(
                        value=text, source_page=page.page_number,
                        confidence=0.8, excerpt=source_line,
                        verification_status=_verification(text, page.text, False),
                    )
                )
    return findings


_HEDGE = re.compile(r"\b(?:possible|probable|suspected|suspicion of|rule out|r/o|\?)\b", re.I)
_NEGATION = re.compile(
    r"\b(?:no|denies|denied|without|negative for|absence of|not)\s+"
    r"(?:(?:any|history of|diagnosis of|evidence of|signs of)\s+)*$"
)
_FAMILY = re.compile(r"\bfamily\s+history|\b(?:mother|father|brother|sister|parent|sibling)s?\b", re.I)


def extract_conditions(document: DocumentResult) -> list[ExtractedField]:
    """Extract conditions; skip negated mentions and family history."""
    conditions: list[ExtractedField] = []

    for page in document.pages:
        for sentence in re.split(r"(?<=[.!?;])\s+|\n+", page.text):
            if not sentence.strip():
                continue
            if _FAMILY.search(sentence):
                continue

            for condition in KNOWN_CONDITIONS:
                match = re.search(rf"\b{re.escape(condition)}\b", sentence, re.IGNORECASE)
                if not match:
                    continue
                if _NEGATION.search(sentence[:match.start()].lower()):
                    continue

                # "type 2 diabetes" also contains "diabetes": keep the longer one.
                if any(
                    existing.source_page == page.page_number
                    and condition.lower() in existing.value.lower()
                    and existing.value.lower() != condition.lower()
                    for existing in conditions
                ):
                    continue
                if any(
                    existing.value.lower() == condition.lower()
                    and existing.source_page == page.page_number
                    for existing in conditions
                ):
                    continue

                hedged = bool(_HEDGE.search(sentence))
                conditions.append(
                    ExtractedField(
                        value=condition,
                        source_page=page.page_number,
                        confidence=0.6 if hedged else 0.85,
                        is_uncertain=hedged,
                        excerpt=sentence.strip()[:300],
                        verification_status=UNCERTAIN if hedged else VERIFIED,
                    )
                )

    # Drop the short form when the long form is on the same page.
    return [
        c for c in conditions
        if not any(
            o is not c and o.source_page == c.source_page
            and c.value.lower() != o.value.lower()
            and re.search(rf"\b{re.escape(c.value.lower())}\b", o.value.lower())
            for o in conditions
        )
    ]


def _extract_lab_unit(value: str | None) -> str | None:
    """Normalize an extracted laboratory unit."""
    if not value:
        return None
    return value.strip()


def _to_number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def evaluate_flag(value: str, reference_range: str | None) -> str | None:
    """low/normal/high, but only when the document itself gave a range."""
    number = _to_number(value)
    if number is None or not reference_range:
        return None

    text = reference_range.strip()
    match = re.match(r"^(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)$", text, re.I)
    if match:
        low, high = float(match.group(1)), float(match.group(2))
        if low > high:
            return None
        return "low" if number < low else "high" if number > high else "normal"

    match = re.match(r"^([<>]=?)\s*(\d+(?:\.\d+)?)$", text)
    if match:
        op, limit = match.group(1), float(match.group(2))
        if op == "<":
            return "normal" if number < limit else "high"
        if op == "<=":
            return "normal" if number <= limit else "high"
        if op == ">":
            return "normal" if number > limit else "low"
        return "normal" if number >= limit else "low"
    return None


def _split_unit_and_range(remainder: str) -> tuple[str | None, str | None]:
    """Split 'mg/dL (70-99) H' into unit 'mg/dL' and range '70-99'."""
    remainder = remainder.strip()
    unit_match = _UNIT_RE.match(remainder)
    unit = unit_match.group(1) if unit_match else None

    rest = remainder[len(unit):] if unit else remainder
    range_match = _RANGE_RE.search(rest)
    reference = re.sub(r"\s+", "", range_match.group("range")) if range_match else None
    reference = re.sub(r"to", "-", reference) if reference else None
    return _extract_lab_unit(unit), reference


def extract_lab_values(document: DocumentResult) -> list[LabResult]:
    """Extract laboratory values from labelled lines and PDF tables."""

    lab_values: list[LabResult] = []

    for page in document.pages:
        lines = [line.strip() for line in page.text.splitlines()]

        for index, line in enumerate(lines):
            normalized_line = re.sub(r"\s+", " ", line.lower()).strip()

            for alias, canonical_name in LAB_ALIASES:
                if not re.match(rf"^{re.escape(alias)}(?:\s*:|\s*$|\s+)", normalized_line):
                    continue

                remainder = line[len(alias):].strip().lstrip(":").strip()
                excerpt = line
                inline_match = re.match(r"^([-+]?\d+(?:\.\d+)?)\s*(.*)$", remainder)

                if inline_match:
                    value = inline_match.group(1)
                    unit, reference = _split_unit_and_range(inline_match.group(2))
                    flag_text = inline_match.group(2)
                else:
                    # Table format: name / value / unit / range on separate lines.
                    value = unit = reference = None
                    flag_text = ""

                    for next_index in range(index + 1, min(index + 5, len(lines))):
                        candidate = lines[next_index]
                        if not candidate:
                            continue
                        if NUMBER_PATTERN.fullmatch(candidate):
                            value = candidate
                            tail = []
                            for follow in lines[next_index + 1:next_index + 4]:
                                if not follow or any(
                                    re.match(rf"^{re.escape(a)}(?:\s*:|\s*$|\s+)", follow.lower())
                                    for a, _ in LAB_ALIASES
                                ):
                                    break
                                if NUMBER_PATTERN.fullmatch(follow) and unit is not None:
                                    break
                                tail.append(follow)
                            joined = " ".join(tail)
                            unit, reference = _split_unit_and_range(joined)
                            flag_text = joined
                            excerpt = " ".join([line, candidate, joined]).strip()
                            break
                        if any(
                            re.match(rf"^{re.escape(a)}(?:\s*:|\s*$|\s+)", candidate.lower())
                            for a, _ in LAB_ALIASES
                        ):
                            break

                    if value is None:
                        continue

                duplicate = any(
                    item.name == canonical_name
                    and item.value == value
                    and item.source_page == page.page_number
                    for item in lab_values
                )
                if duplicate:
                    break

                flag = evaluate_flag(value, reference)
                # A document-printed H/L marker is not trusted without a range.
                if reference is None:
                    flag = None

                lab_values.append(
                    LabResult(
                        name=canonical_name,
                        value=value,
                        unit=unit,
                        reference_range=reference,
                        source_page=page.page_number,
                        flag=flag,
                        excerpt=excerpt[:300],
                        confidence=0.9 if unit else 0.75,
                        is_uncertain=unit is None,
                        verification_status=VERIFIED if unit else UNCERTAIN,
                    )
                )
                break

    return lab_values


def extract_medical_information(document: DocumentResult) -> DocumentResult:
    """Extract and normalise medical information from a PDF result."""

    ignored: list[str] = []

    patient_id = extract_patient_id(document)
    name, age, sex = extract_demographics(document)
    exam_dates = extract_exam_dates(document)
    exam_date = choose_document_date(exam_dates)

    medications = extract_medications(document, ignored)
    allergies = extract_allergies(document, ignored)
    history = extract_medical_history(document, ignored)
    findings = extract_findings(document)
    conditions = extract_conditions(document)
    lab_values = [
        lab.model_copy(update={"observed_date": exam_date})
        for lab in extract_lab_values(document)
    ]

    uncertain_fields = []
    if not patient_id:
        uncertain_fields.append("patient_id")
    if not medications:
        uncertain_fields.append("medications")
    if not conditions:
        uncertain_fields.append("conditions")
    if not lab_values:
        uncertain_fields.append("lab_values")

    return document.model_copy(
        update={
            "patient_id": patient_id,
            "patient_name": name,
            "patient_age": age,
            "patient_sex": sex,
            "medications": medications,
            "conditions": conditions,
            "lab_values": lab_values,
            "allergies": allergies,
            "medical_history": history,
            "findings": findings,
            "exam_dates": exam_dates,
            "exam_date": exam_date,
            "ignored_items": list(dict.fromkeys(ignored)),
            "uncertain_fields": uncertain_fields,
            "page_count": document.page_count or len(document.pages),
        }
    )
