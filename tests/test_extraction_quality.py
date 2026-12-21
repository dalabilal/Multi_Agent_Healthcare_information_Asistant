import pytest

from app.documents.information_extractor import evaluate_flag, extract_medical_information
from app.drugs.normalizer import parse_medication, parse_medications
from shared.schemas import DocumentResult

from tests.conftest import make_pdf


@pytest.mark.parametrize("junk", [
    "PAT-12345", "pat_049501afd88c", "report_final.pdf", "scan(3).PNG", "Take with food",
    "No medications", "None", "Hypertension", "Page 2 of 3", "TC-0042", "",
])
def test_junk_is_never_a_medication(junk):
    assert [m for m in parse_medications(junk, strict=True) if m.ingredient] == []


def test_dose_frequency_route_are_separate():
    m = parse_medication("Augmentin 625 mg BID PO")
    assert (m.ingredient, m.dose, m.frequency, m.route) == ("augmentin", "625 mg", "twice daily", "oral")
    m = parse_medication("Losartan 50 mg once daily")
    assert (m.ingredient, m.dose, m.frequency) == ("losartan", "50 mg", "once daily")
    assert parse_medication("Losartan").ingredient == m.ingredient  # ingredient identity ignores dose


def test_multiple_medications_on_one_line():
    parsed = parse_medications("Metformin 500mg twice daily; Aspirin 81 mg daily", strict=True)
    assert [(p.ingredient, p.dose, p.frequency) for p in parsed] == [
        ("metformin", "500 mg", "twice daily"), ("aspirin", "81 mg", "once daily")]


def test_flag_only_when_range_given():
    assert evaluate_flag("150", "70-99") == "high"
    assert evaluate_flag("60", "70-99") == "low"
    assert evaluate_flag("80", "70-99") == "normal"
    assert evaluate_flag("80", None) is None


REPORT = """Radiology and Clinical Report
Patient Name: Sara Nasser    Age: 61    Sex: Female
Date of examination: 14/03/2025
Allergies: Sulfa
Current medications:
- Losartan 50 mg once daily
- Metformin 500 mg twice daily
- TC-0042
- report_final.pdf
- Take with food
Discontinued medications:
- Warfarin 5 mg once daily
Medical history: Appendectomy 2010
Family history: Father had diabetes
No evidence of pneumonia.
Possible mild hypertension.
Laboratory Results
Glucose: 126 mg/dL (70-99)
Hemoglobin: 13.1 g/dL
"""


def _extract(text):
    from app.documents.pdf_extractor import extract_pdf
    import tempfile, os
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(make_pdf([text]))
    try:
        return extract_medical_information(extract_pdf(f.name))
    finally:
        os.unlink(f.name)


def test_realistic_report_extraction():
    doc = _extract(REPORT)
    assert doc.exam_date == "2025-03-14"
    meds = {m.normalized: m for m in doc.medications}
    assert set(meds) == {"losartan", "metformin", "warfarin"}
    assert meds["warfarin"].status == "discontinued"
    assert meds["losartan"].status in ("active", None)
    assert meds["metformin"].excerpt and "Metformin" in meds["metformin"].excerpt
    assert meds["metformin"].source_page == 1
    assert "sulfa" in [a.value.lower() for a in doc.allergies]
    conditions = " ".join(c.value.lower() for c in doc.conditions)
    assert "diabetes" not in conditions  # family history is not the patient's condition
    assert "pneumonia" not in conditions  # negated
    glucose = next(l for l in doc.lab_values if l.name.lower() == "glucose")
    assert glucose.value == "126" and glucose.reference_range == "70-99" and glucose.flag == "high"
    hb = next(l for l in doc.lab_values if "hemoglobin" in l.name.lower())
    assert hb.reference_range is None and hb.flag is None  # never invented
    ignored = " ".join(str(i) for i in doc.ignored_items)
    assert "TC-0042" in ignored or "report_final" in ignored


def test_empty_document_yields_nothing_invented():
    doc = _extract("Medical Report\nSee attached.")
    assert doc.medications == [] and doc.lab_values == [] and doc.allergies == []
