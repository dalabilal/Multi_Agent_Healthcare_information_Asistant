import time
from itertools import combinations
from typing import Any

from app.drugs.lookup import find_interaction, normalize_drug
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    DrugInteraction,
    SourceReference,
    SourceType,
)

COVERAGE_NOTE = (
    "The interaction data covers only a few medication pairs. A pair that is "
    "not found or not evaluated is not proof that the combination is safe."
)


def _identify(medications: list[str]) -> list[dict[str, Any]]:
    """Normalize the medication names and drop duplicates."""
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
                "rxcui": drug["rxcui"] if drug else None,
                "recognized": drug is not None,
            },
        )

    return list(identified.values())


def _check_pair(drug_a: dict[str, Any], drug_b: dict[str, Any]) -> DrugInteraction:
    pair = {"drug_a": drug_a["name"], "drug_b": drug_b["name"]}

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

    record = find_interaction(drug_a["name"], drug_b["name"])

    if record is None:
        return DrugInteraction(
            **pair,
            interaction_found=None,
            description=(
                "No record for this pair in the dataset. This is not proof "
                "that the combination is safe."
            ),
            evaluation_status="not_found_in_dataset",
        )

    return DrugInteraction(
        **pair,
        interaction_found=True,
        severity=record["severity"],
        description=record["description"],
        sources=[
            SourceReference(
                source_type=SourceType.DRUG_DATABASE,
                source_id=record["id"],
                excerpt=f"{record['source_name']}: {record['source_url']}",
            )
        ],
        evaluation_status="found",
    )


def run_drug_interaction_agent(medications: list[str]) -> AgentOutput:
    """Look up each medication pair; a missing record is never reported as safe."""
    start_time = time.perf_counter()

    drugs = _identify(medications)
    interactions = [_check_pair(a, b) for a, b in combinations(drugs, 2)]

    return AgentOutput(
        agent_name="drug_interaction_agent",
        status=AgentStatus.COMPLETED,
        result={
            "evaluation_status": "evaluated" if interactions else "not_evaluated",
            "medications": drugs,
            "interactions": [item.model_dump(mode="json") for item in interactions],
            "coverage_note": COVERAGE_NOTE,
        },
        sources=[
            source for item in interactions for source in item.sources
        ],
        execution_time_seconds=time.perf_counter() - start_time,
    )
