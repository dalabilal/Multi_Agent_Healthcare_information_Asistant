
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


def test_history_agent_skips_document_without_patient_id_for_known_patient():
    document = {
        "document_id": "doc-004",
        "medications": [
            {"value": "Unverified Medication", "source_page": 1}
        ],
        "conditions": [
            {"value": "Unverified Condition", "source_page": 1}
        ],
        "lab_values": [
            {
                "name": "Glucose",
                "value": "150",
                "unit": "mg/dL",
                "source_page": 1,
            }
        ],
    }

    output = run_patient_history_agent(
        {
            "patient_id": "TEST-001",
            "medications": ["Aspirin"],
        },
        [document],
    )

    profile = output.result["patient_profile"]

    assert profile["patient_id"] == "TEST-001"
    assert profile["medications"] == ["Aspirin"]
    assert profile["medical_conditions"] == []
    assert profile["lab_results"] == []

    uncertain = output.result["uncertain_items"]
    assert len(uncertain) == 1
    assert uncertain[0]["field"] == "patient_id"
    assert uncertain[0]["document_id"] == "doc-004"
