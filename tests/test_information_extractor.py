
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

    assert result.uncertain_fields == []


def test_missing_information_is_flagged():
    document = DocumentResult(
        document_id="test-002",
        filename="empty.pdf",
        pages=[
            PageContent(page_number=1, text="Patient report with no medical details.")
        ],
    )

    result = extract_medical_information(document)

    assert result.medications == []
    assert result.conditions == []
    assert result.lab_values == []

    assert "medications" in result.uncertain_fields
    assert "conditions" in result.uncertain_fields
    assert "lab_values" in result.uncertain_fields
