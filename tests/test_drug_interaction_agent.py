
import sys
import types

import app.agents.drug_interaction_agent as drug_agent_module

from app.agents.drug_interaction_agent import run_drug_interaction_agent
from app.drugs.lookup import (
    find_interaction,
    find_interactions,
    normalize_drug,
)
from app.rag import retriever
from app.workflows import graph
from app.workflows.state import initial_state
from shared.schemas import AgentOutput, AgentStatus, SourceType


def by_pair(output):
    return {
        frozenset((i["drug_a"], i["drug_b"])): i
        for i in output.result["interactions"]
    }


# ---------- lookup ----------


def test_normalize_matches_generic_brand_and_dose_text():
    assert normalize_drug("warfarin")["name"] == "warfarin"
    assert normalize_drug("Coumadin")["name"] == "warfarin"
    assert normalize_drug("Aspirin 100 mg daily")["name"] == "aspirin"
    assert normalize_drug("Advil")["name"] == "ibuprofen"


def test_normalize_returns_none_for_unknown_drug():
    assert normalize_drug("unknownium") is None


def test_find_interaction_works_in_either_order():
    assert find_interaction("warfarin", "aspirin")["severity"] == "major"
    assert find_interaction("aspirin", "warfarin")["severity"] == "major"


def test_normalize_recognizes_drug_from_sqlite():
    drug = normalize_drug("Bivalirudin")

    assert drug is not None
    assert drug["name"] == "bivalirudin"
    assert drug["drugbank_id"]
    assert drug["rxcui"] is None
    assert drug["source"] == "drugbank_dataset"


def test_find_interactions_works_in_either_order_for_sqlite():
    forward = find_interactions("Apixaban", "Bivalirudin")
    reverse = find_interactions("Bivalirudin", "Apixaban")

    assert forward
    assert reverse
    assert len(forward) == len(reverse)
    assert forward == reverse


def test_sqlite_interaction_has_no_invented_severity():
    records = find_interactions("Apixaban", "Bivalirudin")

    assert records
    assert all(record["severity"] is None for record in records)
    assert all(record["mechanism"] for record in records)
    assert all(record["action"] for record in records)


# ---------- agent ----------


def test_known_interaction_is_found_with_severity_and_source():
    output = run_drug_interaction_agent(["Warfarin", "Aspirin 100 mg"])

    interaction = by_pair(output)[frozenset(("warfarin", "aspirin"))]
    assert output.status == AgentStatus.COMPLETED
    assert interaction["interaction_found"] is True
    assert interaction["evaluation_status"] == "found"
    assert interaction["severity"] == "major"
    assert output.sources[0].source_type == SourceType.DRUG_DATABASE


def test_known_drugs_without_a_record_are_not_reported_as_safe():
    output = run_drug_interaction_agent(["lisinopril", "aspirin"])

    interaction = by_pair(output)[frozenset(("lisinopril", "aspirin"))]
    assert interaction["evaluation_status"] == "not_found_in_dataset"
    assert interaction["interaction_found"] is None
    assert "not proof" in interaction["description"]
    assert output.sources == []


def test_unrecognized_medication_is_not_evaluated():
    output = run_drug_interaction_agent(["warfarin", "unknownium"])

    interaction = by_pair(output)[frozenset(("warfarin", "unknownium"))]
    assert interaction["evaluation_status"] == "not_evaluated"
    assert interaction["interaction_found"] is None


def test_interaction_found_is_never_false():
    output = run_drug_interaction_agent(
        ["warfarin", "aspirin", "lisinopril", "unknownium"]
    )

    assert all(
        item["interaction_found"] is not False
        for item in output.result["interactions"]
    )


def test_fewer_than_two_medications_is_not_evaluated():
    for medications in ([], ["warfarin"]):
        output = run_drug_interaction_agent(medications)

        assert output.result["evaluation_status"] == "not_evaluated"
        assert output.result["interactions"] == []


def test_duplicate_medications_are_checked_once():
    output = run_drug_interaction_agent(
        ["aspirin", "Aspirin 81 mg", "warfarin"]
    )

    assert len(output.result["interactions"]) == 1


def test_result_includes_coverage_note():
    output = run_drug_interaction_agent(["warfarin", "aspirin"])

    assert "not proof" in output.result["coverage_note"]


def test_agent_finds_interaction_from_sqlite():
    output = run_drug_interaction_agent(["Apixaban", "Bivalirudin"])

    interaction = by_pair(output)[
        frozenset(("apixaban", "bivalirudin"))
    ]

    assert interaction["interaction_found"] is True
    assert interaction["evaluation_status"] == "found"
    assert interaction["severity"] is None
    assert "Mechanism:" in interaction["description"]
    assert "Action:" in interaction["description"]
    assert interaction["sources"]
    assert interaction["sources"][0]["source_type"] == "drug_database"


def test_agent_preserves_all_records_for_a_pair(monkeypatch):
    records = [
        {
            "id": "test:1",
            "drug_a": "drug_a",
            "drug_b": "drug_b",
            "severity": None,
            "description": "First mechanism.",
            "mechanism": "First mechanism",
            "action": "increase",
            "source_name": "Test dataset",
            "source_url": None,
        },
        {
            "id": "test:2",
            "drug_a": "drug_a",
            "drug_b": "drug_b",
            "severity": None,
            "description": "Second mechanism.",
            "mechanism": "Second mechanism",
            "action": "decrease",
            "source_name": "Test dataset",
            "source_url": None,
        },
    ]

    monkeypatch.setattr(
        drug_agent_module,
        "normalize_drug",
        lambda name: {
            "name": name.lower(),
            "rxcui": None,
            "drugbank_id": None,
        },
    )
    monkeypatch.setattr(
        drug_agent_module,
        "find_interactions",
        lambda drug_a, drug_b: records,
    )

    output = run_drug_interaction_agent(["Drug A", "Drug B"])

    interaction = by_pair(output)[
        frozenset(("drug a", "drug b"))
    ]

    assert interaction["interaction_found"] is True
    assert interaction["severity"] is None
    assert "First mechanism." in interaction["description"]
    assert "Second mechanism." in interaction["description"]
    assert len(interaction["sources"]) == 2
    assert len(output.sources) == 2


# ---------- inside the workflow ----------


def test_three_specialized_agents_work_in_the_graph(monkeypatch):
    def fake_document(paths):
        return AgentOutput(
            agent_name="document_agent",
            status=AgentStatus.COMPLETED,
            result={"documents": []},
        )

    monkeypatch.setattr(graph, "run_document_agent", fake_document)
    monkeypatch.setattr(retriever, "retrieve_passages", lambda query, k=3: [])
    monkeypatch.setitem(
        sys.modules,
        "app.agents.xray_agent",
        types.SimpleNamespace(run_xray_agent=lambda path: None),
    )

    result = graph.app_workflow.invoke(
        initial_state(
            run_id="day6",
            patient_profile={"patient_id": "pat_1"},
            medications=["warfarin", "aspirin"],
            question="Is this combination safe?",
        )
    )

    assert {
        "patient_history_agent",
        "medical_knowledge_agent",
        "drug_interaction_agent",
    } <= set(result["completed_agents"])

    interactions = result["agent_results"]["drug_interaction_agent"].result[
        "interactions"
    ]
    assert interactions[0]["interaction_found"] is True
