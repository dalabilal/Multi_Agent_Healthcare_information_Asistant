
from shared.schemas import DocumentResult, PageContent, AgentStatus
from app.documents.information_extractor import extract_medical_information
from app.agents.patient_history_agent import run_patient_history_agent


def test_extract_patient_id_from_document():
    document = DocumentResult(
        document_id="test-001",
        filename="medical_report.pdf",
        pages=[
            PageContent(
                page_number=1,
                text="Patient ID: TEST-001\nDiabetes",
            )
        ],
    )

    result = extract_medical_information(document)

    assert result.patient_id is not None
    assert result.patient_id.value == "TEST-001"
    assert result.patient_id.source_page == 1


def test_history_agent_uses_extracted_patient_id():
    document = {
        "document_id": "doc-001",
        "patient_id": {
            "value": "TEST-001",
            "source_page": 1,
        },
        "medications": [
            {"value": "Metformin", "source_page": 1}
        ],
        "conditions": [],
        "lab_values": [],
    }

    output = run_patient_history_agent(None, [document])

    assert output.status == AgentStatus.COMPLETED
    assert output.result["patient_profile"]["patient_id"] == "TEST-001"
    assert "Metformin" in output.result["patient_profile"]["medications"]


def test_explicit_patient_id_has_priority_over_document_id():
    document = {
        "document_id": "doc-002",
        "patient_id": {
            "value": "TEST-001",
            "source_page": 1,
        },
        "medications": [
            {"value": "Aspirin", "source_page": 1}
        ],
        "conditions": [],
        "lab_values": [],
    }

    output = run_patient_history_agent(
        None,
        [document],
        patient_id="TEST-001",
    )

    assert output.result["patient_profile"]["patient_id"] == "TEST-001"
    assert "Aspirin" in output.result["patient_profile"]["medications"]


def test_history_agent_skips_document_with_different_patient_id():
    document = {
        "document_id": "doc-003",
        "patient_id": {
            "value": "TEST-002",
            "source_page": 1,
        },
        "medications": [
            {"value": "Different Medication", "source_page": 1}
        ],
        "conditions": [],
        "lab_values": [],
    }

    output = run_patient_history_agent(
        {"patient_id": "TEST-001"},
        [document],
    )

    profile = output.result["patient_profile"]

    assert profile["patient_id"] == "TEST-001"
    assert "Different Medication" not in profile["medications"]

    assert output.result["uncertain_items"][0]["field"] == "patient_id"
    assert output.result["uncertain_items"][0]["value"] == "TEST-002"


def test_history_agent_links_document_without_patient_id_to_selected_patient():
    """A document needs no Patient ID: it is linked to the selected patient,
    and the identity is recorded as not independently verified."""
    document = {
        "document_id": "doc-004",
        "medications": [{"value": "Metformin 500 mg", "source_page": 1}],
        "conditions": [{"value": "Unverified Condition", "source_page": 1}],
        "lab_values": [],
    }

    output = run_patient_history_agent(
        {"patient_id": "TEST-001", "medications": ["Aspirin"]}, [document]
    )

    profile = output.result["patient_profile"]
    assert profile["patient_id"] == "TEST-001"  # never changed by a document
    assert "Metformin 500 mg" in profile["medications"]

    uncertain = output.result["uncertain_items"]
    assert uncertain[0]["field"] == "patient_id"
    assert uncertain[0]["document_id"] == "doc-004"
    assert "not independently verified" in uncertain[0]["reason"]


def test_acknowledged_mismatched_document_is_merged_but_id_is_not_changed():
    document = {
        "document_id": "doc-005",
        "patient_id": {"value": "OTHER-9", "source_page": 1},
        "medications": [{"value": "Aspirin 81 mg", "source_page": 1}],
    }

    blocked = run_patient_history_agent({"patient_id": "TEST-001"}, [document])
    assert "Aspirin 81 mg" not in blocked.result["patient_profile"]["medications"]

    allowed = run_patient_history_agent(
        {"patient_id": "TEST-001"}, [document], acknowledged_document_ids={"doc-005"}
    )
    assert "Aspirin 81 mg" in allowed.result["patient_profile"]["medications"]
    assert allowed.result["patient_profile"]["patient_id"] == "TEST-001"
