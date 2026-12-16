
import re

from shared.schemas import (
    DocumentResult,
    ExtractedField,
    LabResult,
)


# Common medical conditions used by the rule-based extractor.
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

# Common laboratory test names.
KNOWN_LABS = [
    "hemoglobin",
    "white blood cells",
    "wbc",
    "red blood cells",
    "rbc",
    "platelets",
    "glucose",
    "creatinine",
    "cholesterol",
    "sodium",
    "potassium",
    "calcium",
]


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

            match = re.search(
                pattern,
                line,
                flags=re.IGNORECASE,
            )

            if match:
                value = match.group(1).strip()

                if value:
                    results.append(value)

                break

    return results


def extract_patient_id(
    document: DocumentResult,
) -> ExtractedField | None:
    """Extract the patient ID and preserve its source page."""

    pattern = re.compile(
        r"^\s*Patient\s+(?:ID|Identifier)\s*[:#]\s*"
        r"([A-Za-z0-9][A-Za-z0-9_-]*)\s*$",
        re.IGNORECASE,
    )

    for page in document.pages:
        for line in page.text.splitlines():
            match = pattern.match(line)

            if match:
                return ExtractedField(
                    value=match.group(1),
                    source_page=page.page_number,
                    confidence=0.95,
                )

    return None


def extract_medications(
    document: DocumentResult,
) -> list[ExtractedField]:
    """Extract medications from inline and multiline sections."""

    medications = []

    medication_heading = re.compile(
        r"^(?:current\s+|prescribed\s+)?medications?\s*:\s*(.*)$",
        re.IGNORECASE,
    )

    section_headings = [
        "medical conditions",
        "medical history",
        "laboratory results",
        "lab results",
        "clinical notes",
        "diagnosis",
        "allergies",
        "patient information",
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

                item = re.sub(
                    r"^[\-\*\u2022\d.]+\s*",
                    "",
                    line,
                ).strip()

                if item:
                    items = re.split(r"[,;]", item)

                    for medication in items:
                        medication = medication.strip()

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


def extract_lab_values(
    document: DocumentResult,
) -> list[LabResult]:
    """Extract recognized laboratory values and units."""

    lab_values = []

    for page in document.pages:
        for lab in KNOWN_LABS:
            pattern = (
                rf"(?im)^\s*{re.escape(lab)}\s*:\s*"
                rf"([-+]?\d+(?:\.\d+)?)\s*"
                rf"([a-zA-Z/%³μµ]+(?:/[a-zA-Z³μµ]+)?)?"
            )

            for match in re.finditer(pattern, page.text):
                lab_values.append(
                    LabResult(
                        name=lab,
                        value=match.group(1),
                        unit=match.group(2),
                        source_page=page.page_number,
                    )
                )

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
