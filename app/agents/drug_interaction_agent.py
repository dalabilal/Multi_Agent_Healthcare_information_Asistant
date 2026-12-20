
import time
from itertools import combinations
from typing import Any

from app.drugs.lookup import find_interactions, normalize_drug
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    DrugInteraction,
    SourceReference,
    SourceType,
)


COVERAGE_NOTE = (
    "The interaction data combines a small set of manually curated records "
    "with a research dataset based on DrugBank. Coverage is incomplete and "
    "the dataset is not a substitute for professional medical review. "
    "A pair not found in the dataset is not proof that the combination is "
    "safe. Severity is not provided by the expanded dataset."
)


def _identify(medications: list[str]) -> list[dict[str, Any]]:
    """Normalize medication names and remove duplicate medications."""
    identified: dict[str, dict[str, Any]] = {}

    for text in medications:
        text = text.strip()
        if not text:
            continue

        drug = normalize_drug(text)
        name = drug["name"] if drug else text.lower()

        identified.setdefault(
            name,
            {
                "input": text,
                "name": name,
                "rxcui": drug.get("rxcui") if drug else None,
                "drugbank_id": drug.get("drugbank_id") if drug else None,
                "recognized": drug is not None,
            },
        )

    return list(identified.values())


def _check_pair(
    drug_a: dict[str, Any],
    drug_b: dict[str, Any],
) -> DrugInteraction:
    pair = {
        "drug_a": drug_a["name"],
        "drug_b": drug_b["name"],
    }

    if not (drug_a["recognized"] and drug_b["recognized"]):
        return DrugInteraction(
            **pair,
            interaction_found=None,
            description=(
                "One of these medications is not in the dataset, so the pair "
                "could not be evaluated. This is not proof that the "
                "combination is safe."
            ),
            evaluation_status="not_evaluated",
        )

    records = find_interactions(drug_a["name"], drug_b["name"])

    if not records:
        return DrugInteraction(
            **pair,
            interaction_found=None,
            description=(
                "No record for this pair in the dataset. This is not proof "
                "that the combination is safe."
            ),
            evaluation_status="not_found_in_dataset",
        )

    # Keep all distinct descriptions and mechanisms.
    descriptions = list(
        dict.fromkeys(
            record["description"]
            for record in records
            if record.get("description")
        )
    )

    # Older curated records may provide severity.
    # The expanded dataset does not provide severity, so never infer it.
    severity = next(
        (
            record.get("severity")
            for record in records
            if record.get("severity")
        ),
        None,
    )

    sources = []

    for record in records:
        source_name = record.get("source_name", "Unknown source")
        source_url = record.get("source_url")

        excerpt = source_name
        if source_url:
            excerpt = f"{source_name}: {source_url}"

        sources.append(
            SourceReference(
                source_type=SourceType.DRUG_DATABASE,
                source_id=str(record.get("id", "unknown")),
                excerpt=excerpt,
            )
        )

    return DrugInteraction(
        **pair,
        interaction_found=True,
        severity=severity,
        description=" ".join(descriptions),
        sources=sources,
        evaluation_status="found",
    )


def run_drug_interaction_agent(
    medications: list[str],
) -> AgentOutput:
    """Evaluate medication pairs without treating missing records as safe."""
    start_time = time.perf_counter()

    drugs = _identify(medications)

    interactions = [
        _check_pair(a, b)
        for a, b in combinations(drugs, 2)
    ]

    return AgentOutput(
        agent_name="drug_interaction_agent",
        status=AgentStatus.COMPLETED,
        result={
            "evaluation_status": (
                "evaluated" if interactions else "not_evaluated"
            ),
            "medications": drugs,
            "interactions": [
                item.model_dump(mode="json")
                for item in interactions
            ],
            "coverage_note": COVERAGE_NOTE,
        },
        sources=[
            source
            for item in interactions
            for source in item.sources
        ],
        execution_time_seconds=time.perf_counter() - start_time,
    )
