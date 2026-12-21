"""End-to-end scenario: the 18 steps of the required patient workflow.

Uses the real agents, the real DenseNet121 + Grad-CAM (on a *synthetic*
image, so only the plumbing is verified, not clinical quality), real
extraction/OCR, the real SQLite database and the real PDF generator.
"""

import pymupdf
import pytest

from tests.conftest import make_pdf, make_xray_png

REPORT_1 = """Medical Report
Patient Name: Lina Haddad
Date of examination: 2025-03-14
Allergies: Penicillin
Current medications:
- Losartan 50 mg once daily
- Metformin 500 mg twice daily
Medical conditions: Hypertension
Laboratory Results
Glucose: 126 mg/dL (70-99)
Creatinine: 1.1 mg/dL (0.6-1.3)
Impression: Mild cardiomegaly."""

REPORT_2 = """Follow-up Report
Patient Name: Lina Haddad
Date of examination: 2025-09-02
Current medications:
- Losartan 100 mg once daily
- Apixaban 5 mg twice daily
Type 2 diabetes
Laboratory Results
Glucose: 150 mg/dL (70-99)
Creatinine: 1.4 mg/dL (0.6-1.3)"""


def upload(api, pid, name, data, ctype="application/pdf"):
    return api.post(f"/patients/{pid}/files", files={"file": (name, data, ctype)})


def run_analysis(api, pid, **body):
    response = api.post(f"/patients/{pid}/analyses", json=body)
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    status = api.get(f"/analysis/{run_id}/status").json()
    assert status["status"] == "completed", status
    return run_id, status


@pytest.fixture()
def patient(api, drug_db):
    response = api.post(
        "/patients",
        json={"full_name": "Lina Haddad", "age": 54, "sex": "Female",
              "medications": ["Apixaban", "Bivalirudin"],
              "medical_conditions": ["Hypertension"], "allergies": ["Penicillin"]},
    )
    assert response.status_code == 201
    return response.json()


def test_full_patient_workflow(api, patient, drug_db):
    pid = patient["patient_id"]
    # 1-2. patient created, unique ID, kept stable
    assert pid.startswith("pat_")
    other = api.post("/patients", json={"full_name": "Other Person", "age": 40}).json()
    assert other["patient_id"] != pid

    # 3. PDF without a Patient ID -> accepted and linked to the patient
    first = upload(api, pid, "report1.pdf", make_pdf([REPORT_1]))
    assert first.status_code == 201, first.text
    first = first.json()
    assert first["patient_id"] == pid
    assert first["identity_status"] == "not_verified"
    assert any(w["code"] == "patient_id_missing" for w in first["warnings"])
    assert first["extraction"]["exam_date"] == "2025-03-14"

    # 4. X-ray
    xray = upload(api, pid, "chest.png", make_xray_png(), "image/png")
    assert xray.status_code == 201, xray.text
    xray = xray.json()

    # 5. both associated with the selected patient (and not with the other)
    assert {f["file_id"] for f in api.get(f"/patients/{pid}/files").json()} == {
        first["file_id"], xray["file_id"]}
    assert api.get(f"/patients/{other['patient_id']}/files").json() == []
    assert api.get(f"/patients/{other['patient_id']}/files/{first['file_id']}").status_code == 404
    assert len(api.get("/patients").json()) == 2  # uploads never created a patient

    # 6-7. analysis: all agents ran with this patient's context
    run1, status1 = run_analysis(api, pid)
    assert status1["patient_id"] == pid
    assert {"xray_agent", "document_agent", "patient_history_agent",
            "drug_interaction_agent", "evidence_agent"} <= set(status1["completed_agents"])
    assert {a["agent_name"] for a in status1["agents"]} >= {"xray_agent", "document_agent", "report_agent"}
    assert {f["file_id"] for f in status1["input_files"]} == {first["file_id"], xray["file_id"]}

    detail1 = api.get(f"/patients/{pid}/analyses/{run1}").json()
    report1 = detail1["report"]
    assert report1["patient_id"] == pid and report1["run_id"] == run1
    assert report1["patient_profile"]["patient_id"] == pid

    # 8. extraction
    doc = report1["document_findings"][0]
    assert doc["filename"] == "report1.pdf"  # original name, not stored name
    assert {m["normalized"] for m in doc["medications"]} == {"losartan", "metformin"}

    # 9. drug interactions (profile Apixaban+Bivalirudin are in the test dataset)
    pairs = {(d["drug_a"], d["drug_b"]): d for d in report1["drug_interactions"]}
    found = [d for d in report1["drug_interactions"] if d["evaluation_status"] == "interaction_found"]
    assert len(found) == 1 and {found[0]["drug_a"], found[0]["drug_b"]} == {"apixaban", "bivalirudin"}
    assert found[0]["severity"] is None
    assert len(pairs) == len(report1["drug_interactions"])  # no duplicate pairs

    # 10. X-ray inference + Grad-CAM, with real stages and stored images
    result = report1["xray_results"][0]
    assert result["model_name"] == "DenseNet121" and len(result["labels"]) == 18
    stages = {s["key"]: s["status"] for s in result["pipeline"]}
    assert stages == {"upload": "completed", "validation": "completed",
                      "preprocessing": "completed", "inference": "completed",
                      "gradcam": "completed", "final": "completed"}
    for artifact in result["explainability"]["artifacts"]:
        image = api.get(f"/analysis/{run1}/artifacts/{artifact['name']}")
        assert image.status_code == 200 and image.headers["content-type"] == "image/png"

    # 11. saved analysis and report
    assert api.get(f"/reports/{report1['report_id']}").status_code == 200
    pdf = api.get(f"/reports/{report1['report_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    # 12-13. another report, second analysis
    second = upload(api, pid, "report2.pdf", make_pdf([REPORT_2])).json()
    run2, _ = run_analysis(api, pid)
    assert run2 != run1

    # 14. previous analysis still available and unchanged
    runs = {r["run_id"]: r for r in api.get(f"/patients/{pid}/analyses").json()}
    assert set(runs) == {run1, run2}
    assert api.get(f"/patients/{pid}/analyses/{run1}").json()["report"]["report_id"] == report1["report_id"]
    assert runs[run1]["report_id"] != runs[run2]["report_id"]
    assert {f["file_id"] for f in runs[run2]["input_files"]} == {
        first["file_id"], second["file_id"], xray["file_id"]}

    # change detection compared report 2 with what was known (proposals only)
    changes = api.get(f"/patients/{pid}/changes").json()
    types = {(c["category"], c["change_type"], c["subject"]) for c in changes}
    assert ("medication", "dose_change", "losartan") in types
    assert ("medication", "new_medication", "apixaban") in types or \
           ("medication", "previously_recorded", "apixaban") in types
    lab = next(c for c in changes if c["change_type"] == "lab_value_changed" and c["subject"] == "glucose")
    assert lab["previous"]["value"] == "126" and lab["current"]["value"] == "150"
    assert lab["current"]["difference"] == 24
    assert lab["current"]["reference_range"] == "70-99" and lab["current"]["flag"] == "high"
    # the saved profile was NOT modified automatically
    assert "Losartan 50 mg once daily" not in api.get(f"/patients/{pid}").json()["medications"]

    # 15. timeline
    events = api.get(f"/patients/{pid}/timeline", params={"order": "asc"}).json()
    kinds = [e["event_type"] for e in events]
    assert "patient_registered" in kinds  # clinical dates may precede registration
    for expected in ("document_uploaded", "xray_uploaded", "lab_results", "xray_analyzed",
                     "medication_change", "analysis_run", "report_generated"):
        assert expected in kinds
    exam_labs = [e for e in events if e["event_type"] == "lab_results"]
    assert [e["event_date"][:10] for e in exam_labs] == ["2025-03-14", "2025-09-02"]
    assert all(e["date_source"] == "document_exam_date" for e in exam_labs)
    assert all(e["source_id"] for e in events)
    assert [e["event_date"] for e in events] == sorted(e["event_date"] for e in events)

    # 16-17. smart chat answers from THIS patient's records only
    answer = api.post(f"/patients/{pid}/chat",
                      json={"question": "What medications is this patient currently taking?"}).json()
    assert answer["status"] == "answered" and "Apixaban" in answer["answer"]
    assert any(c["filename"] == "report2.pdf" for c in answer["citations"])
    labs = api.post(f"/patients/{pid}/chat",
                    json={"question": "Compare the latest laboratory results with previous results"}).json()
    assert "150" in labs["answer"] and "126" in labs["answer"]
    leak = api.post(f"/patients/{other['patient_id']}/chat",
                    json={"question": "What medications is this patient taking?"}).json()
    assert "Losartan" not in str(leak) and "Apixaban" not in str(leak)

    # 18. the PDF can be rendered and read back
    pdf = api.get(f"/reports/{api.get(f'/analysis/{run2}/status').json()['report_id']}/pdf").content
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        text = "\n".join(page.get_text() for page in document)
    assert pid in text and "Healthcare Analysis Report" in text
