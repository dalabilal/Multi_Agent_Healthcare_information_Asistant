"""PDF content/layout checks on a report produced by the real pipeline."""
import pymupdf
import pytest

from app.services.pdf_report import generate_report_pdf
from shared.schemas import (
    ChangeRecord, DrugInteraction, FinalReport, PatientProfile, ReportInputFile,
)


def text_of(pdf: bytes) -> tuple[str, int]:
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return "\n".join(p.get_text() for p in doc), len(doc)


def test_minimal_report_renders_all_sections():
    pdf = generate_report_pdf(FinalReport(report_id="r1", patient_id="pat_x"))
    text, pages = text_of(pdf)
    for heading in ("1. Patient Overview", "2. Summary and Alerts", "3. Document Findings",
                    "4. Changes Since Previous Records", "5. Medication Interactions",
                    "6. X-ray Analysis", "7. Evidence and Verification",
                    "8. Limitations and Agent Execution"):
        assert heading in text
    assert f"Page 1 of {pages}" in text.replace("\n", " ")
    assert "No X-ray image was analysed" in text  # honest empty state


def test_large_report_paginates_with_repeated_headers_and_page_numbers():
    report = FinalReport(
        report_id="r2", patient_id="pat_x",
        patient_profile=PatientProfile(patient_id="pat_x", full_name="A Very Long Name " * 3),
        input_files=[ReportInputFile(file_id="f", filename="x" * 90 + ".pdf", kind="document")],
        changes=[ChangeRecord(category="lab", change_type="lab_value_changed", subject=f"test{i}",
                              message="changed " * 20, previous={"value": "1"}, current={"value": "2"})
                 for i in range(80)],
        drug_interactions=[DrugInteraction(drug_a=f"a{i}", drug_b=f"b{i}", evaluation_status="not_evaluated",
                                           reason="not in dataset") for i in range(60)],
    )
    text, pages = text_of(generate_report_pdf(report))
    assert pages >= 4
    assert text.count("Category") >= 2  # change-table header repeated on later pages
    assert f"Page {pages} of {pages}" in text.replace("\n", " ")


def test_html_and_special_characters_are_escaped():
    report = FinalReport(report_id="r3", patient_summary="<b>bold</b> & <script>x</script>",
                         alerts=["A < B & C"])
    text, _ = text_of(generate_report_pdf(report))
    assert "<b>bold</b>" in text and "A < B & C" in text


def test_interaction_states_are_labelled_honestly():
    report = FinalReport(report_id="r4", drug_interactions=[
        DrugInteraction(drug_a="x", drug_b="y", evaluation_status="no_interaction_found"),
        DrugInteraction(drug_a="p", drug_b="q", evaluation_status="not_evaluated", reason="q missing"),
    ])
    text, _ = text_of(generate_report_pdf(report))
    assert "No interaction found in dataset" in text and "Not evaluated" in text
    assert "does not prove the combination is safe" in text
    assert "interaction_found: True" not in text


def test_full_pipeline_pdf_has_images_and_pipeline(api, drug_db):
    from tests.conftest import make_pdf, make_xray_png
    pid = api.post("/patients", json={"full_name": "Pdf Test", "age": 40}).json()["patient_id"]
    api.post(f"/patients/{pid}/files", files={"file": ("c.png", make_xray_png(), "image/png")})
    api.post(f"/patients/{pid}/files", files={"file": ("r.pdf", make_pdf(["Medical Report\nCurrent medications:\n- Losartan 50 mg once daily"]), "application/pdf")})
    run = api.post(f"/patients/{pid}/analyses", json={}).json()["run_id"]
    rid = api.get(f"/analysis/{run}/status").json()["report_id"]
    pdf = api.get(f"/reports/{rid}/pdf").content
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        images = sum(len(p.get_images()) for p in doc)
        text = "\n".join(p.get_text() for p in doc)
    assert images >= 3  # original, heatmap, overlay
    assert "Processing pipeline" in text and "Grad-CAM" in text and "Pdf Test" in text
