
import time
from typing import Any

from pydantic import ValidationError

from shared.schemas import (
    AgentOutput,
    AgentStatus,
    LabResult,
    PatientProfile,
    SourceReference,
    SourceType,
)


_TEXT_FIELDS = {
    "medications": "medications",
    "conditions": "medical_conditions",
}


def _add_unique(items: list[str], value: str) -> None:
    """Append a value unless it is already present (case-insensitive)."""
    cleaned_value = value.strip()

    if cleaned_value.lower() not in {item.lower() for item in items}:
        items.append(cleaned_value)


def run_patient_history_agent(
    patient_profile: dict[str, Any] | None,
    documents: list[dict[str, Any]] | None = None,
    patient_id: str | None = None,
    acknowledged_document_ids: set[str] | None = None,
) -> AgentOutput:
    """Merge documents only when they can be safely associated with a patient."""

    start_time = time.perf_counter()

    try:
        profile = (
            PatientProfile.model_validate(patient_profile)
            if patient_profile
            else PatientProfile(patient_id=patient_id or "unknown")
        )
    except ValidationError as error:
        return AgentOutput(
            agent_name="patient_history_agent",
            status=AgentStatus.FAILED,
            error=f"Invalid patient profile: {error}",
            execution_time_seconds=time.perf_counter() - start_time,
        )

    merged = profile.model_copy(deep=True)

    if patient_id:
        merged.patient_id = patient_id

    sources: list[SourceReference] = []
    uncertain_items: list[dict[str, Any]] = []

    for document in documents or []:
        document_id = document["document_id"]

        extracted_id = document.get("patient_id")
        extracted_id_value = (
            extracted_id.get("value")
            if isinstance(extracted_id, dict)
            else None
        )

        if isinstance(extracted_id_value, str):
            extracted_id_value = extracted_id_value.strip()
        else:
            extracted_id_value = None

        active_patient_id = merged.patient_id

        # If the document has no ID, use the selected patient context
        # but explicitly record that the document identity is unverified.
        if not extracted_id_value:
            if active_patient_id.lower() == "unknown":
                uncertain_items.append(
                    {
                        "field": "patient_id",
                        "value": None,
                        "document_id": document_id,
                        "reason": (
                            "Document has no extracted Patient ID and no "
                            "active patient was selected. Its information "
                            "was not merged."
                        ),
                    }
                )
                continue

            uncertain_items.append(
                {
                    "field": "patient_id",
                    "value": None,
                    "document_id": document_id,
                    "reason": (
                        "Document has no extracted Patient ID. Its information "
                        "was associated with the selected patient, but the "
                        "document identity was not independently verified."
                    ),
                }
            )

        # If the document contains an ID, it must match the active patient.
        else:
            if active_patient_id.lower() == "unknown":
                merged.patient_id = extracted_id_value

            elif (
                active_patient_id.lower() != extracted_id_value.lower()
                and document_id not in (acknowledged_document_ids or set())
            ):
                uncertain_items.append(
                    {
                        "field": "patient_id",
                        "value": extracted_id_value,
                        "document_id": document_id,
                        "page_number": extracted_id.get("source_page"),
                        "reason": (
                            "Patient ID does not match the active patient "
                            "profile. Document information was not merged."
                        ),
                    }
                )
                continue

            sources.append(
                SourceReference(
                    source_type=SourceType.DOCUMENT,
                    source_id=document_id,
                    page_number=extracted_id.get("source_page"),
                    excerpt=f"Patient ID: {extracted_id_value}",
                )
            )

        # Merge medications and medical conditions.
        for document_field, profile_field in _TEXT_FIELDS.items():
            for item in document.get(document_field, []):
                value = item["value"]
                _add_unique(getattr(merged, profile_field), value)

                sources.append(
                    SourceReference(
                        source_type=SourceType.DOCUMENT,
                        source_id=document_id,
                        page_number=item["source_page"],
                        excerpt=value,
                    )
                )

                if item.get("is_uncertain"):
                    uncertain_items.append(
                        {
                            "field": profile_field,
                            "value": value,
                            "document_id": document_id,
                            "page_number": item["source_page"],
                        }
                    )

        # Merge lab results without duplicates.
        known_labs = {
            (lab.name.lower(), lab.value)
            for lab in merged.lab_results
        }

        for lab_data in document.get("lab_values", []):
            lab = LabResult.model_validate(lab_data)

            if (lab.name.lower(), lab.value) not in known_labs:
                merged.lab_results.append(lab)
                known_labs.add((lab.name.lower(), lab.value))

                sources.append(
                    SourceReference(
                        source_type=SourceType.DOCUMENT,
                        source_id=document_id,
                        page_number=lab.source_page,
                        excerpt=f"{lab.name}: {lab.value}",
                    )
                )

    return AgentOutput(
        agent_name="patient_history_agent",
        status=AgentStatus.COMPLETED,
        result={
            "patient_profile": merged.model_dump(mode="json"),
            "uncertain_items": uncertain_items,
        },
        sources=sources,
        execution_time_seconds=time.perf_counter() - start_time,
    )
