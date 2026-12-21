
import time

from app.drugs.lookup import find_interactions
from app.rag.document_loader import load_documents
from shared.schemas import (
    AgentOutput,
    AgentStatus,
    EvidenceItem,
    SourceReference,
    SourceType,
)


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _unsupported(claim: str, reason: str) -> EvidenceItem:
    """A claim whose source could not be verified keeps no sources."""
    return EvidenceItem(claim=claim, explanation=reason, is_supported=False)


def _knowledge_evidence(output: AgentOutput) -> list[EvidenceItem]:
    """Check that each retrieved passage really comes from its cited document."""
    documents = {
        document.metadata["source_id"]: _normalize(document.page_content)
        for document in load_documents()
    }
    items: list[EvidenceItem] = []

    for passage in output.result.get("passages", []):
        claim = passage["text"]
        content = documents.get(passage["source_id"])

        if content is None:
            items.append(_unsupported(claim, "The cited source does not exist."))
        elif _normalize(claim) not in content:
            items.append(
                _unsupported(claim, "The passage was not found in the cited source.")
            )
        else:
            items.append(
                EvidenceItem(
                    claim=claim,
                    explanation=f"{passage['title']} ({passage['source_name']})",
                    sources=[
                        SourceReference(
                            source_type=SourceType.MEDICAL_KNOWLEDGE,
                            source_id=passage["source_id"],
                            excerpt=claim[:300],
                        )
                    ],
                    is_supported=True,
                )
            )

    return items


def _drug_evidence(output: AgentOutput) -> list[EvidenceItem]:
    """Check that each reported interaction matches a record in the dataset."""
    items: list[EvidenceItem] = []

    for interaction in output.result.get("interactions", []):
        if not interaction.get("interaction_found"):
            continue

        claim = (
            f"{interaction['drug_a']} and {interaction['drug_b']}: "
            f"{interaction['description']}"
        )
        records = find_interactions(interaction["drug_a"], interaction["drug_b"])
        cited = {source["source_id"] for source in interaction.get("sources", [])}
        expected = " ".join(
            dict.fromkeys(r["description"] for r in records if r.get("description"))
        )

        if (
            not records
            or not {r["id"] for r in records} <= cited
            or expected != interaction["description"]
        ):
            items.append(
                _unsupported(claim, "No matching record in the interaction dataset.")
            )
        else:
            severity = next((r["severity"] for r in records if r.get("severity")), None)
            items.append(
                EvidenceItem(
                    claim=claim,
                    explanation=(
                        f"Severity: {severity}" if severity
                        else "Severity not provided by the source record."
                    ),
                    sources=[
                        SourceReference.model_validate(source)
                        for source in interaction["sources"]
                    ],
                    is_supported=True,
                )
            )

    return items


def _page_text(
    document_output: AgentOutput | None,
    document_id: str,
    page: int | None,
) -> str | None:
    if document_output is None or not document_output.result:
        return None

    for document in document_output.result.get("documents", []):
        if document["document_id"] == document_id:
            for document_page in document["pages"]:
                if document_page["page_number"] == page:
                    return _normalize(document_page["text"])

    return None


def _document_evidence(
    history_output: AgentOutput,
    document_output: AgentOutput | None,
) -> list[EvidenceItem]:
    """Check that each fact taken from a document appears on the cited page."""
    items: list[EvidenceItem] = []
    seen: set[tuple[str, int | None, str]] = set()

    for source in history_output.sources:
        if source.source_type != SourceType.DOCUMENT or not source.excerpt:
            continue

        key = (source.source_id, source.page_number, source.excerpt)
        if key in seen:
            continue
        seen.add(key)

        claim = (
            f"Document {source.source_id}, page {source.page_number}: "
            f"{source.excerpt}"
        )
        page_text = _page_text(document_output, source.source_id, source.page_number)

        # Lab values are stored as "name: value"; both parts must be on the page.
        parts = [part.strip() for part in source.excerpt.split(":")]

        if page_text is None:
            items.append(_unsupported(claim, "The cited page could not be found."))
        elif not all(_normalize(part) in page_text for part in parts):
            items.append(_unsupported(claim, "The value was not found on the cited page."))
        else:
            items.append(
                EvidenceItem(
                    claim=claim,
                    explanation="Found on the cited document page.",
                    sources=[source],
                    is_supported=True,
                )
            )

    return items


def run_evidence_agent(agent_results: dict[str, AgentOutput]) -> AgentOutput:
    """Verify claims and return unique references for supported evidence.

    All evidence items are preserved. Duplicate source references are removed
    from the final sources list without changing the verification results.
    """
    start_time = time.perf_counter()

    try:
        items: list[EvidenceItem] = []

        knowledge = agent_results.get("medical_knowledge_agent")
        if knowledge and knowledge.status == AgentStatus.COMPLETED and knowledge.result:
            items += _knowledge_evidence(knowledge)

        drugs = agent_results.get("drug_interaction_agent")
        if drugs and drugs.status == AgentStatus.COMPLETED and drugs.result:
            items += _drug_evidence(drugs)

        history = agent_results.get("patient_history_agent")
        if history and history.status == AgentStatus.COMPLETED:
            items += _document_evidence(history, agent_results.get("document_agent"))

    except Exception as error:
        return AgentOutput(
            agent_name="evidence_agent",
            status=AgentStatus.FAILED,
            error=str(error),
            execution_time_seconds=time.perf_counter() - start_time,
        )

    unsupported = [item for item in items if not item.is_supported]

    # Remove duplicate source references while preserving their original order.
    unique_sources: dict[
        tuple[SourceType, str, int | None], SourceReference
    ] = {}

    for item in items:
        if not item.is_supported:
            continue

        for source in item.sources:
            key = (source.source_type, source.source_id, source.page_number)
            unique_sources.setdefault(key, source)

    return AgentOutput(
        agent_name="evidence_agent",
        status=AgentStatus.COMPLETED,
        result={
            "evidence": [item.model_dump(mode="json") for item in items],
            "total_claims": len(items),
            "supported_claims": len(items) - len(unsupported),
            "unsupported_claims": [item.model_dump(mode="json") for item in unsupported],
        },
        sources=list(unique_sources.values()),
        execution_time_seconds=time.perf_counter() - start_time,
    )
