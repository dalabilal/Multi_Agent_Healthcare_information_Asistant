from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.drugs.lookup import normalize_drug

_VOCAB_FILE = Path(__file__).parent / "ingredients.json"


@lru_cache(maxsize=1)
def _vocabulary() -> tuple[dict[str, str], re.Pattern[str]]:
    """Return {surface name -> ingredient} and a longest-first pattern."""
    data = json.loads(_VOCAB_FILE.read_text(encoding="utf-8"))
    names: dict[str, str] = {name: name for name in data["ingredients"]}
    names.update(data["brands"])
    ordered = sorted(names, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z0-9])(" + "|".join(re.escape(n) for n in ordered) + r")(?![A-Za-z0-9])",
        re.IGNORECASE,
    )
    return names, pattern


# ---- dose / frequency / route -------------------------------------------

_DOSE = re.compile(
    r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>mcg|µg|μg|ug|mg|g|ml|iu|units?|meq|%)"
    r"(?:\s*/\s*(?:\d+\s*)?(?P<per>ml|h|hr|day|dose|actuation))?",
    re.IGNORECASE,
)

_FREQUENCIES: list[tuple[re.Pattern[str], str]] = [
    # Most specific first: "twice daily" must not be read as "daily".
    (re.compile(r"\b(?:twice\s+(?:a\s+|per\s+)?(?:day|daily)|2\s*(?:x|times?)\s*(?:/|per|a)?\s*day|b\.?i\.?d\.?|b\.?d\.?)\b", re.I), "twice daily"),
    (re.compile(r"\b(?:three\s+times\s+(?:a\s+|per\s+)?(?:day|daily)|3\s*(?:x|times?)\s*(?:/|per|a)?\s*day|t\.?i\.?d\.?|t\.?d\.?s\.?)\b", re.I), "three times daily"),
    (re.compile(r"\b(?:four\s+times\s+(?:a\s+|per\s+)?(?:day|daily)|4\s*(?:x|times?)\s*(?:/|per|a)?\s*day|q\.?i\.?d\.?)\b", re.I), "four times daily"),
    (re.compile(r"\bevery\s+(\d+)\s*(?:h|hr|hrs|hours)\b|\bq\.?\s*(\d+)\s*h(?:r|rs)?\b", re.I), "every {} hours"),
    (re.compile(r"\b(?:at\s+bedtime|nightly|every\s+night|at\s+night|q\.?h\.?s\.?)\b", re.I), "at bedtime"),
    (re.compile(r"\b(?:every\s+morning|in\s+the\s+morning|each\s+morning)\b", re.I), "every morning"),
    (re.compile(r"\b(?:once\s+(?:a\s+)?week(?:ly)?|weekly|every\s+week)\b", re.I), "once weekly"),
    (re.compile(r"\b(?:once\s+(?:a\s+|per\s+|every\s+)?(?:day|daily)|1\s*(?:x|times?)\s*(?:/|per|a)?\s*day|o\.?d\.?|q\.?d\.?|daily|every\s+day|each\s+day)\b", re.I), "once daily"),
]

_PRN = re.compile(r"\b(?:as\s+needed|p\.?r\.?n\.?|when\s+needed)\b", re.I)

_ROUTES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:oral(?:ly)?|p\.?o\.?|by\s+mouth)\b", re.I), "oral"),
    (re.compile(r"\b(?:intravenous(?:ly)?|i\.?v\.?)\b", re.I), "intravenous"),
    (re.compile(r"\b(?:intramuscular(?:ly)?|i\.?m\.?)\b", re.I), "intramuscular"),
    (re.compile(r"\b(?:subcutaneous(?:ly)?|s\.?c\.?|sq)\b", re.I), "subcutaneous"),
    (re.compile(r"\btopical(?:ly)?\b", re.I), "topical"),
    (re.compile(r"\b(?:inhaled|inhalation|inhaler)\b", re.I), "inhaled"),
    (re.compile(r"\bsublingual(?:ly)?\b", re.I), "sublingual"),
]

_FORMS = re.compile(
    r"\b(?:tablets?|tabs?|capsules?|caps?|syrup|solution|injection|cream|ointment|patch|inhaler|drops?)\b",
    re.I,
)

# Words that mean "no medication" rather than a drug name.
_NEGATIVE_LIST = re.compile(
    r"^(?:none|nil|n/?a|no\s+(?:known\s+|current\s+|regular\s+)?(?:medications?|meds)"
    r"|not\s+(?:taking|applicable|reported|documented)|denies|unknown|-+|\.+)\b",
    re.I,
)


@dataclass
class ParsedMedication:
    original: str
    ingredient: str | None = None  # canonical lower-case active ingredient
    brand: str | None = None
    dose: str | None = None  # "50 mg"
    dose_value: float | None = None
    dose_unit: str | None = None
    frequency: str | None = None
    route: str | None = None
    form: str | None = None
    in_vocabulary: bool = False  # recognised as a drug name at all
    in_dataset: bool = False  # present in an interaction dataset
    dataset_drug: dict[str, Any] | None = field(default=None, repr=False)
    is_medication: bool = True
    rejection_reason: str | None = None
    uncertain: bool = False
    uncertainty_reason: str | None = None

    @property
    def key(self) -> str | None:
        """Identity used for de-duplication (active ingredient)."""
        return self.ingredient

    @property
    def display(self) -> str:
        return (self.ingredient or self.original).strip()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("dataset_drug", None)
        return data


def _clean(text: str) -> str:
    text = re.sub(r"^[\s\-\*\u2022\u25cf>]+", "", text.strip())
    text = re.sub(r"^\(?\d{1,2}[.)]\s+", "", text)  # "1. " list numbering
    return re.sub(r"\s+", " ", text).strip(" ,;:")


_ID_LIKE = re.compile(
    r"^(?:[A-Za-z]{1,6}[-_/ ]?\d{2,}[A-Za-z0-9_/-]*|\d{3,}[A-Za-z0-9_-]*|[0-9a-f]{16,})$"
)
_FILENAME_LIKE = re.compile(r"\.[A-Za-z0-9]{2,4}$")
_LABELLED_NON_MED = re.compile(
    r"\b(?:test\s*case|case\s*id|patient\s*(?:id|name)|report\s*(?:id|no)|mrn|accession|"
    r"page\s*\d+|date|signature|physician|doctor|dr\.|hospital|clinic|phone|tel|fax|"
    r"e-?mail|address|reference|ref\b|lab(?:oratory)?\s+results?|diagnosis|history)\b",
    re.I,
)


def non_medication_reason(text: str) -> str | None:
    """Return why a string cannot be a medication, or None if it may be one."""
    cleaned = _clean(text)

    if not cleaned:
        return "empty text"
    if _NEGATIVE_LIST.match(cleaned):
        return "statement of no medication"
    if re.fullmatch(r"[\d\W_]+", cleaned):
        return "contains no letters"
    if _ID_LIKE.match(cleaned):
        return "looks like an identifier or code"
    if re.search(r"https?://|www\.|@[A-Za-z0-9.-]+\.", cleaned):
        return "looks like a URL or e-mail address"
    if _FILENAME_LIKE.search(cleaned) and " " not in cleaned:
        return "looks like a file name"
    if re.search(r"\b\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b", cleaned) and not _DOSE.search(cleaned):
        return "looks like a date"
    if len(cleaned) > 120 or len(cleaned.split()) > 14:
        return "too long to be a medication entry"
    if len(re.sub(r"[^A-Za-z]", "", cleaned)) < 3:
        return "too short to be a medication name"

    # Labelled non-medication text unless a known drug name is present.
    if _LABELLED_NON_MED.search(cleaned) and not _vocabulary()[1].search(cleaned):
        return "looks like a label or heading, not a medication"

    return None


def _first_group(text: str, rules) -> str | None:
    for pattern, canonical in rules:
        match = pattern.search(text)
        if match:
            if "{" in canonical:
                number = next(g for g in match.groups() if g)
                return canonical.format(number)
            return canonical
    return None


def _frequency(text: str) -> str | None:
    base = _first_group(text, _FREQUENCIES)
    if _PRN.search(text):
        return f"{base} as needed" if base else "as needed"
    return base


def _parse_one(text: str, *, strict: bool) -> ParsedMedication:
    original = text.strip()
    cleaned = _clean(text)
    parsed = ParsedMedication(original=original)

    reason = non_medication_reason(cleaned)
    if reason:
        parsed.is_medication = False
        parsed.rejection_reason = reason
        return parsed

    names, pattern = _vocabulary()
    match = pattern.search(cleaned)

    dose_match = _DOSE.search(cleaned)
    if dose_match:
        unit = dose_match.group("unit").lower()
        value = float(dose_match.group("value").replace(",", "."))
        parsed.dose_value = value
        parsed.dose_unit = "mcg" if unit in {"µg", "μg", "ug"} else unit
        shown = f"{value:g}" if value == int(value) else f"{value}"
        parsed.dose = f"{shown} {parsed.dose_unit}" + (
            f"/{dose_match.group('per').lower()}" if dose_match.group("per") else ""
        )

    parsed.frequency = _frequency(cleaned)
    parsed.route = _first_group(cleaned, _ROUTES)
    form = _FORMS.search(cleaned)
    parsed.form = form.group(0).lower() if form else None

    if match:
        surface = match.group(1).lower()
        ingredient = names[surface]
        parsed.ingredient = ingredient
        parsed.brand = surface if surface != ingredient else None
        parsed.in_vocabulary = True
    else:
        # Fall back to the interaction datasets (e.g. DrugBank names).
        dataset_hit = normalize_drug(cleaned)
        if dataset_hit:
            parsed.ingredient = dataset_hit["name"]
            parsed.in_vocabulary = True
            parsed.dataset_drug = dataset_hit

    if parsed.ingredient is None:
        # Unknown name: only plausible if it is shaped like "<name> <dose>".
        shaped = re.match(
            r"^([A-Za-z][A-Za-z'\-]{3,}(?:\s+[A-Za-z][A-Za-z'\-]{2,})?)\s+\d", cleaned
        )
        if strict and not (shaped and parsed.dose):
            parsed.is_medication = False
            parsed.rejection_reason = (
                "not a recognised medication name and has no dose, so it was "
                "not treated as a medication"
            )
            return parsed
        name = shaped.group(1) if shaped else cleaned.split(" ")[0]
        name = re.sub(r"\b(?:tablets?|tabs?|capsules?)\b", "", name, flags=re.I).strip()
        parsed.ingredient = name.lower()
        parsed.uncertain = True
        parsed.uncertainty_reason = "Medication name is not in the known vocabulary."
        return parsed

    # Determine dataset membership by ingredient (not by the whole text).
    if parsed.dataset_drug is None:
        parsed.dataset_drug = normalize_drug(parsed.ingredient)
    if parsed.dataset_drug:
        parsed.in_dataset = True
        parsed.ingredient = parsed.dataset_drug["name"].casefold()
    return parsed


def _split_chunks(text: str) -> list[str]:
    """Split a list of medications, keeping '500 mg, twice daily' together."""
    raw = [c.strip() for c in re.split(r"[;\n]|,(?!\d)", text) if c.strip()]
    merged: list[str] = []
    for chunk in raw:
        modifier_only = (
            not _vocabulary()[1].search(chunk)
            and (
                _first_group(chunk, _FREQUENCIES)
                or _first_group(chunk, _ROUTES)
                or _DOSE.fullmatch(chunk.strip())
            )
            and len(chunk.split()) <= 4
        )
        if modifier_only and merged:
            merged[-1] = f"{merged[-1]}, {chunk}"
        else:
            merged.append(chunk)

    # "warfarin and aspirin" / "warfarin + aspirin": two drugs in one chunk.
    out: list[str] = []
    for chunk in merged:
        parts = re.split(r"\s+(?:and|\+|&)\s+", chunk, flags=re.I)
        if len(parts) > 1 and all(_vocabulary()[1].search(p) for p in parts):
            out.extend(parts)
        else:
            out.append(chunk)
    return out


def parse_medications(text: str, *, strict: bool = False) -> list[ParsedMedication]:
    """Parse free text that may list several medications.

    With ``strict=True`` (used for OCR/document text) unknown words without a
    dose are rejected instead of accepted as uncertain medications.
    """
    return [_parse_one(chunk, strict=strict) for chunk in _split_chunks(text)]


def parse_medication(text: str, *, strict: bool = False) -> ParsedMedication:
    """Parse a single medication description."""
    results = parse_medications(text, strict=strict)
    return results[0] if results else ParsedMedication(
        original=text, is_medication=False, rejection_reason="empty text"
    )
