
import re

from shared.schemas import (
    DocumentResult,
    ExtractedField,
    LabResult,
)


KNOWN_CONDITIONS = [
    "diabetes",
    "hypertension",
    "asthma",
    "pneumonia",
    "anemia",
    "heart failure",
    "chronic kidney disease",
    "coronary artery disease",
    "copd",
    "cancer",
]

LAB_ALIASES = [
    ("hemoglobin a1c", "hemoglobin a1c"),
    ("glucose (fasting)", "glucose"),
    ("white blood cells", "white blood cells"),
    ("red blood cells", "red blood cells"),
    ("hemoglobin", "hemoglobin"),
    ("creatinine", "creatinine"),
    ("cholesterol", "cholesterol"),
    ("platelets", "platelets"),
    ("potassium", "potassium"),
    ("calcium", "calcium"),
    ("sodium", "sodium"),
    ("glucose", "glucose"),
    ("wbc", "wbc"),
    ("rbc", "rbc"),
]

NUMBER_PATTERN = re.compile(
    r"^[-+]?\d+(?:\.\d+)?$"
)


def extract_labeled_values(
    text: str,
    labels: list[str],
) -> list[str]:
    """Extract values following known section labels."""

    results = []

    for line in text.splitlines():
        line = line.strip()

        for label in labels:
            pattern = rf"^{re.escape(label)}\s*:\s*(.+)$"
            match = re.search(pattern, line, flags=re.IGNORECASE)

            if match:
                value = match.group(1).strip()
                if value:
                    results.append(value)
                break

    return results


def extract_patient_id(
    document: DocumentResult,
) -> ExtractedField | None:
    """Extract patient ID from same-line or next-line PDF text."""

    same_line_pattern = re.compile(
        r"^\s*Patient\s+(?:ID|Identifier)\s*[:#]\s*"
        r"([A-Za-z0-9][A-Za-z0-9_-]*)\s*$",
        re.IGNORECASE,
    )

    heading_pattern = re.compile(
        r"^\s*Patient\s+(?:ID|Identifier)\s*[:#]?\s*$",
        re.IGNORECASE,
    )

    id_value_pattern = re.compile(
        r"^\s*([A-Za-z0-9][A-Za-z0-9_-]*)\s*$"
    )

    for page in document.pages:
        lines = page.text.splitlines()

        for index, line in enumerate(lines):
            match = same_line_pattern.match(line)

            if match:
                return ExtractedField(
                    value=match.group(1),
                    source_page=page.page_number,
                    confidence=0.95,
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
                        )

                    break

    return None


def extract_medications(
    document: DocumentResult,
) -> list[ExtractedField]:
    """Extract medications from inline and multiline sections."""

    medications = []

    medication_heading = re.compile(
        r"^(?:(?:current|prescribed)\s+)?medications?\s*:?\s*(.*)$",
        re.IGNORECASE,
    )

    section_headings = [
        "patient identification",
        "patient information",
        "medical conditions",
        "medical history",
        "laboratory results",
        "lab results",
        "clinical notes",
        "diagnosis",
        "allergies",
        "presenting information",
        "imaging note",
        "testing objective",
    ]

    for page in document.pages:
        lines = page.text.splitlines()
        collecting = False

        for line in lines:
            line = line.strip()

            heading_match = medication_heading.match(line)

            if heading_match:
                value = heading_match.group(1).strip()
                collecting = not bool(value)

                if value:
                    items = re.split(r"[,;]", value)

                    for item in items:
                        medication = item.strip()

                        if medication:
                            medications.append(
                                ExtractedField(
                                    value=medication,
                                    source_page=page.page_number,
                                    confidence=0.90,
                                )
                            )

                continue

            if any(
                line.lower().startswith(heading)
                for heading in section_headings
            ):
                collecting = False
                continue

            if collecting:
                if not line:
                    collecting = False
                    continue

                items = re.split(r"[,;]", line)

                for item in items:
                    medication = re.sub(
                        r"^[\-\*\u2022\d.]+\s*",
                        "",
                        item,
                    ).strip()

                    if medication:
                        medications.append(
                            ExtractedField(
                                value=medication,
                                source_page=page.page_number,
                                confidence=0.90,
                            )
                        )

    return medications


def extract_conditions(
    document: DocumentResult,
) -> list[ExtractedField]:
    """Extract conditions while ignoring explicitly negated mentions."""

    conditions = []

    for page in document.pages:
        sentences = re.split(
            r"(?<=[.!?;])\s+|\n+",
            page.text,
        )

        for sentence in sentences:
            for condition in KNOWN_CONDITIONS:
                match = re.search(
                    rf"\b{re.escape(condition)}\b",
                    sentence,
                    flags=re.IGNORECASE,
                )

                if not match:
                    continue

                prefix = sentence[:match.start()].lower()

                negation = re.search(
                    r"\b(?:no|denies|without|negative for|absence of)"
                    r"\s+(?:(?:any|history of|diagnosis of)\s+)*$",
                    prefix,
                )

                if negation:
                    continue

                already_exists = any(
                    item.value.lower() == condition.lower()
                    and item.source_page == page.page_number
                    for item in conditions
                )

                if already_exists:
                    continue

                conditions.append(
                    ExtractedField(
                        value=condition,
                        source_page=page.page_number,
                        confidence=0.85,
                    )
                )

    return conditions


def _extract_lab_unit(value: str | None) -> str | None:
    """Normalize an extracted laboratory unit."""

    if not value:
        return None

    return value.strip()


def extract_lab_values(
    document: DocumentResult,
) -> list[LabResult]:
    """Extract laboratory values from labeled lines and PDF tables."""

    lab_values = []

    for page in document.pages:
        lines = [
            line.strip()
            for line in page.text.splitlines()
        ]

        for index, line in enumerate(lines):
            normalized_line = re.sub(
                r"\s+",
                " ",
                line.lower(),
            ).strip()

            for alias, canonical_name in LAB_ALIASES:
                if not re.match(
                    rf"^{re.escape(alias)}(?:\s*:|\s*$|\s+)",
                    normalized_line,
                ):
                    continue

                remainder = line[len(alias):].strip()
                remainder = remainder.lstrip(":").strip()

                # Format: Glucose: 110 mg/dL
                inline_match = re.match(
                    r"^([-+]?\d+(?:\.\d+)?)\s*(.*)$",
                    remainder,
                )

                if inline_match:
                    value = inline_match.group(1)
                    unit = _extract_lab_unit(
                        inline_match.group(2)
                    )

                else:
                    # Table format:
                    # Glucose (fasting)
                    # 128
                    # mg/dL
                    value = None
                    unit = None

                    for next_index in range(
                        index + 1,
                        min(index + 4, len(lines)),
                    ):
                        candidate = lines[next_index]

                        if not candidate:
                            continue

                        if NUMBER_PATTERN.fullmatch(candidate):
                            value = candidate

                            if next_index + 1 < len(lines):
                                possible_unit = lines[next_index + 1]

                                if (
                                    possible_unit
                                    and not NUMBER_PATTERN.fullmatch(
                                        possible_unit
                                    )
                                    and not re.match(
                                        r"^\d+\s*[-–]",
                                        possible_unit,
                                    )
                                ):
                                    unit = _extract_lab_unit(
                                        possible_unit
                                    )

                            break

                        # Do not cross into another lab row.
                        if any(
                            re.match(
                                rf"^{re.escape(other_alias)}(?:\s*:|\s*$|\s+)",
                                candidate.lower(),
                            )
                            for other_alias, _ in LAB_ALIASES
                        ):
                            break

                    if value is None:
                        continue

                # Avoid duplicate entries for the same lab and page.
                duplicate = any(
                    item.name == canonical_name
                    and item.value == value
                    and item.source_page == page.page_number
                    for item in lab_values
                )

                if not duplicate:
                    lab_values.append(
                        LabResult(
                            name=canonical_name,
                            value=value,
                            unit=unit,
                            source_page=page.page_number,
                        )
                    )

                break

    return lab_values


def extract_medical_information(
    document: DocumentResult,
) -> DocumentResult:
    """Extract and normalize medical information from a PDF result."""

    patient_id = extract_patient_id(document)
    medications = extract_medications(document)
    conditions = extract_conditions(document)
    lab_values = extract_lab_values(document)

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
            "medications": medications,
            "conditions": conditions,
            "lab_values": lab_values,
            "uncertain_fields": uncertain_fields,
        }
    )
