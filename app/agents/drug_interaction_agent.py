import time
from itertools import combinations
from typing import Any

from app.drugs.lookup import find_interactions
from app.drugs.normalizer import ParsedMedication, parse_medications
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    DrugInteraction,
    EvaluationStatus,
    SourceReference,
    SourceType,
)


COVERAGE_NOTE = (
    "The interaction data combines a small set of manually curated records "
    "with a research dataset based on DrugBank. Coverage is incomplete and "
    "the dataset is not a substitute for professional medical review. "
    "A pair for which no interaction is found in the dataset is not proof "
    "that the combination is safe. A pair is 'not evaluated' when one or both "
    "medications are missing from the dataset. Severity is shown only when "
    "the source record provides it."
)


def _identify(
    medications: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Normalise medication text to unique active ingredients.

    Dose, frequency and route never create a separate drug: "Losartan" and
    "Losartan 50 mg once daily" are one ingredient. Text that is clearly not a
    medication (identifiers, file names, headings) is reported as ignored.
    """
    identified: dict[str, dict[str, Any]] = {}
    ignored: list[dict[str, str]] = []

    for text in medications:
        if not text or not text.strip():
            continue

        # Trusted input (profile / reviewed extraction): unknown names are
        # kept as unrecognised medications, but obvious non-medications are not.
        for parsed in parse_medications(text, strict=False):
            if not parsed.is_medication or not parsed.ingredient:
                ignored.append(
                    {
                        "input": parsed.original,
                        "reason": parsed.rejection_reason or "not a medication",
                    }
                )
                continue
            _merge(identified, parsed)

    return list(identified.values()), ignored


def _merge(identified: dict[str, dict[str, Any]], parsed: ParsedMedication) -> None:
    name = parsed.ingredient
    drug = parsed.dataset_drug or {}
    entry = identified.get(name)

    description = {
        "input": parsed.original,
        "brand": parsed.brand,
        "dose": parsed.dose,
        "frequency": parsed.frequency,
        "route": parsed.route,
    }

    if entry is None:
        identified[name] = {
            "input": parsed.original,
            "name": name,
            "brand": parsed.brand,
            "rxcui": drug.get("rxcui"),
            "drugbank_id": drug.get("drugbank_id"),
            "recognized": parsed.in_dataset,
            "in_vocabulary": parsed.in_vocabulary,
            "descriptions": [description],
        }
    else:
        entry["descriptions"].append(description)
        entry["brand"] = entry["brand"] or parsed.brand


def _not_evaluated_reason(a: dict[str, Any], b: dict[str, Any]) -> str:
    missing = [d["name"] for d in (a, b) if not d["recognized"]]
    if len(missing) == 2:
        names = f"{missing[0]} and {missing[1]} are"
    else:
        names = f"{missing[0]} is"
    return (
        f"{names} not in the interaction dataset, so this pair could not be "
        "evaluated. This is not proof that the combination is safe."
    )


def _check_pair(a: dict[str, Any], b: dict[str, Any]) -> DrugInteraction:
    base = {
        "drug_a": a["name"],
        "drug_b": b["name"],
        "drug_a_input": a["input"],
        "drug_b_input": b["input"],
    }

    if not (a["recognized"] and b["recognized"]):
        reason = _not_evaluated_reason(a, b)
        return DrugInteraction(
            **base,
            interaction_found=None,
            description=reason,
            reason=reason,
            evaluation_status=EvaluationStatus.NOT_EVALUATED.value,
        )

    records = find_interactions(a["name"], b["name"])

    if not records:
        reason = (
            "Both medications are in the dataset and no interaction record "
            "exists for this pair. This does not prove the combination is "
            "clinically safe."
        )
        return DrugInteraction(
            **base,
            interaction_found=None,  # never False: absence is not safety
            description=reason,
            reason=reason,
            evaluation_status=EvaluationStatus.NO_INTERACTION_FOUND.value,
        )

    descriptions = list(
        dict.fromkeys(
            record["description"] for record in records if record.get("description")
        )
    )
    # Severity only when a source record provides it; never inferred.
    severity = next(
        (record.get("severity") for record in records if record.get("severity")),
        None,
    )

    sources = []
    for record in records:
        source_name = record.get("source_name", "Unknown source")
        source_url = record.get("source_url")
        sources.append(
            SourceReference(
                source_type=SourceType.DRUG_DATABASE,
                source_id=str(record.get("id", "unknown")),
                excerpt=f"{source_name}: {source_url}" if source_url else source_name,
            )
        )

    return DrugInteraction(
        **base,
        interaction_found=True,
        severity=severity,
        description=" ".join(descriptions),
        sources=sources,
        evaluation_status=EvaluationStatus.INTERACTION_FOUND.value,
        dataset=", ".join(
            dict.fromkeys(r.get("source_name", "Unknown source") for r in records)
        ),
    )


def run_drug_interaction_agent(medications: list[str]) -> AgentOutput:
    """Evaluate each unique medication pair exactly once.

    Missing records are never treated as safe: see ``COVERAGE_NOTE``.
    """
    start_time = time.perf_counter()

    drugs, ignored = _identify(medications)

    # combinations() over unique ingredients guarantees one evaluation per
    # unordered pair, whatever formatting the original text used.
    interactions = [_check_pair(a, b) for a, b in combinations(drugs, 2)]

    counts = {status.value: 0 for status in EvaluationStatus}
    for item in interactions:
        counts[item.evaluation_status] += 1

    return AgentOutput(
        agent_name="drug_interaction_agent",
        status=AgentStatus.COMPLETED,
        result={
            "evaluation_status": "evaluated" if interactions else "not_evaluated",
            "medications": drugs,
            "ignored_inputs": ignored,
            "interactions": [item.model_dump(mode="json") for item in interactions],
            "counts": counts,
            "coverage_note": COVERAGE_NOTE,
        },
        sources=[source for item in interactions for source in item.sources],
        execution_time_seconds=time.perf_counter() - start_time,
    )
