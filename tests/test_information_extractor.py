from shared.schemas import DocumentResult, PageContent
from app.documents.information_extractor import extract_medical_information


def test_extract_medical_information():
    document = DocumentResult(
        document_id="test-001",
        filename="sample.pdf",
        pages=[
            PageContent(
                page_number=1,
                text="""
                Medications: Metformin 500mg, Aspirin 100mg
                Diabetes
                Hypertension
                Hemoglobin: 12.5 g/dL
                Glucose: 110 mg/dL
                """
            )
        ],
    )

    result = extract_medical_information(document)

    assert len(result.medications) == 2
    assert result.medications[0].value == "Metformin 500mg"
    assert result.medications[1].value == "Aspirin 100mg"

    condition_names = [item.value for item in result.conditions]
    assert "diabetes" in condition_names
    assert "hypertension" in condition_names

    lab_names = [item.name for item in result.lab_values]
    assert "hemoglobin" in lab_names
    assert "glucose" in lab_names

    assert result.uncertain_fields == ["patient_id"]


def test_extract_patient_id_same_line():
    document = DocumentResult(
        document_id="test-003",
        filename="patient.pdf",
        pages=[
            PageContent(
                page_number=1,
                text="Patient ID: pat_123456"
            )
        ],
    )

    result = extract_medical_information(document)

    assert result.patient_id is not None
    assert result.patient_id.value == "pat_123456"
    assert result.patient_id.source_page == 1


def test_extract_patient_id_next_line():
    document = DocumentResult(
        document_id="test-004",
        filename="patient.pdf",
        pages=[
            PageContent(
                page_number=2,
                text="""
                Patient ID
                pat_115e416db7d0

                Full name
                Lina Haddad
                """
            )
        ],
    )

    result = extract_medical_information(document)

    assert result.patient_id is not None
    assert result.patient_id.value == "pat_115e416db7d0"
    assert result.patient_id.source_page == 2
    assert result.patient_id.confidence == 0.95


def test_missing_information_is_flagged():
    document = DocumentResult(
        document_id="test-002",
        filename="empty.pdf",
        pages=[
            PageContent(
                page_number=1,
                text="Patient report with no medical details."
            )
        ],
    )

    result = extract_medical_information(document)

    assert result.patient_id is None
    assert result.medications == []
    assert result.conditions == []
    assert result.lab_values == []

    assert "patient_id" in result.uncertain_fields
    assert "medications" in result.uncertain_fields
    assert "conditions" in result.uncertain_fields
    assert "lab_values" in result.uncertain_fields