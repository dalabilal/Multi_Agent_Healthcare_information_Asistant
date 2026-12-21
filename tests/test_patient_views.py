"""Changes, timeline, overview, evidence, chat — through the real API."""
import pytest

from tests.conftest import make_pdf, make_xray_png

R1 = """Medical Report
Date of examination: 2025-03-14
Current medications:
- Losartan 50 mg once daily
- Metformin 500 mg twice daily
Laboratory Results
Glucose: 126 mg/dL (70-99)
Creatinine: 1.1 mg/dL"""
R2 = """Follow-up Report
Date of examination: 2025-09-02
Current medications:
- Losartan 100 mg once daily
Discontinued medications:
- Metformin 500 mg twice daily
Laboratory Results
Glucose: 150 mg/dL (70-99)
Creatinine: 1.4 mg/dL"""


def mk(api, name="Lina Haddad", **kw):
    r = api.post("/patients", json={"full_name": name, "age": 54, "sex": "Female", **kw})
    assert r.status_code == 201
    return r.json()["patient_id"]


def up(api, pid, name, data, ctype="application/pdf"):
    r = api.post(f"/patients/{pid}/files", files={"file": (name, data, ctype)})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def seeded(api, drug_db):
    pid = mk(api)
    f1 = up(api, pid, "r1.pdf", make_pdf([R1]))
    f2 = up(api, pid, "r2.pdf", make_pdf([R2]))
    r = api.post(f"/patients/{pid}/analyses", json={})
    assert r.status_code == 202, r.text
    assert api.get(f"/analysis/{r.json()['run_id']}/status").json()["status"] == "completed"
    return pid, f1, f2


def test_changes_are_proposals_and_accept_updates_profile(api, seeded):
    pid, f1, f2 = seeded
    changes = api.get(f"/patients/{pid}/changes").json()
    dose = next(c for c in changes if c["change_type"] == "dose_change" and c["subject"] == "losartan")
    assert dose["status"] == "pending"
    assert "Losartan 100 mg once daily" not in api.get(f"/patients/{pid}").json()["medications"]
    api.post(f"/patients/{pid}/changes/{dose['change_id']}/resolve", json={"action": "accept"})
    meds = api.get(f"/patients/{pid}").json()["medications"]
    assert any("100 mg" in m for m in meds)
    again = api.post(f"/patients/{pid}/changes/{dose['change_id']}/resolve", json={"action": "accept"})
    assert again.status_code == 409


def test_dismiss_keeps_profile_unchanged(api, seeded):
    pid, *_ = seeded
    before = api.get(f"/patients/{pid}").json()["medications"]
    pending = [c for c in api.get(f"/patients/{pid}/changes").json() if c["status"] == "pending"]
    assert pending
    r = api.post(f"/patients/{pid}/changes/{pending[0]['change_id']}/resolve", json={"action": "dismiss"})
    assert r.status_code == 200
    assert api.get(f"/patients/{pid}").json()["medications"] == before


def test_lab_change_has_difference_units_and_flag_from_document_only(api, seeded):
    pid, *_ = seeded
    changes = api.get(f"/patients/{pid}/changes").json()
    glucose = next(c for c in changes if c["subject"] == "glucose" and c["change_type"] == "lab_value_changed")
    assert glucose["previous"]["value"] == "126" and glucose["current"]["value"] == "150"
    assert glucose["current"]["difference"] == 24 and glucose["current"]["unit"] == "mg/dL"
    assert glucose["current"]["flag"] == "high"
    creatinine = next(c for c in changes if c["subject"] == "creatinine")
    assert creatinine["current"].get("flag") is None  # no range in the document -> no flag
    assert creatinine["current"].get("reference_range") in (None, "")
    for c in changes:  # never a diagnosis
        assert "diagnos" not in (c.get("summary") or "").lower().replace("not a diagnosis", "")


def test_resolve_unknown_change_404_and_bad_action(api, seeded):
    pid, *_ = seeded
    assert api.post(f"/patients/{pid}/changes/nope/resolve", json={"action": "accept"}).status_code == 404
    pending = next(c for c in api.get(f"/patients/{pid}/changes").json() if c["status"] == "pending")
    bad = api.post(f"/patients/{pid}/changes/{pending['change_id']}/resolve", json={"action": "delete"})
    assert bad.status_code in (400, 409, 422)


def test_timeline_ordering_and_source_links(api, seeded):
    pid, f1, f2 = seeded
    asc = api.get(f"/patients/{pid}/timeline", params={"order": "asc"}).json()
    desc = api.get(f"/patients/{pid}/timeline", params={"order": "desc"}).json()
    assert [e["event_id"] for e in asc] == [e["event_id"] for e in reversed(desc)]
    dates = [e["event_date"] for e in asc]
    assert dates == sorted(dates)
    labs = [e for e in asc if e["event_type"] == "lab_results"]
    assert [e["event_date"][:10] for e in labs] == ["2025-03-14", "2025-09-02"]
    assert {e["source_id"] for e in labs} == {f1["file_id"], f2["file_id"]}


def test_timeline_is_idempotent_and_patient_scoped(api, seeded):
    pid, *_ = seeded
    other = mk(api, "Someone Else", age=20)
    assert api.get(f"/patients/{other}/timeline").json()[0]["event_type"] == "patient_registered"
    assert len(api.get(f"/patients/{other}/timeline").json()) == 1
    n = len(api.get(f"/patients/{pid}/timeline").json())
    assert len(api.get(f"/patients/{pid}/timeline").json()) == n


def test_overview_distinguishes_current_from_historical(api, seeded):
    pid, *_ = seeded
    ov = api.get(f"/patients/{pid}/overview").json()
    meds = ov["medications"]
    assert meds["current_saved"] == []  # nothing is "current" until the user confirms it
    assert {m["ingredient"] for m in meds["mentioned_in_documents"]} >= {"losartan"}
    assert {m["ingredient"] for m in meds["historical"]} == {"metformin"}
    assert all("not confirmed" in m["basis"] for m in meds["mentioned_in_documents"])
    assert api.get("/patients/pat_missing/overview").status_code == 404


def test_evidence_listing_filters_and_isolation(api, seeded):
    pid, f1, f2 = seeded
    other = mk(api, "Someone Else", age=20)
    items = api.get(f"/patients/{pid}/evidence").json()
    assert items and all(i["file_id"] in (f1["file_id"], f2["file_id"]) or i.get("file_id") is None for i in items)
    meds = api.get(f"/patients/{pid}/evidence", params={"category": "medication"}).json()
    assert meds and all(i["category"] == "medication" for i in meds)
    assert api.get(f"/patients/{other}/evidence").json() == []


def test_view_source_page_image_has_highlight(api, seeded):
    pid, f1, _ = seeded
    plain = api.get(f"/patients/{pid}/files/{f1['file_id']}/pages/1/image")
    marked = api.get(f"/patients/{pid}/files/{f1['file_id']}/pages/1/image",
                     params={"highlight": "Losartan 50 mg once daily"})
    assert plain.status_code == marked.status_code == 200
    assert plain.headers["content-type"] == "image/png"
    assert plain.content != marked.content  # the highlight really changed the pixels
    assert api.get(f"/patients/{pid}/files/{f1['file_id']}/pages/9/image").status_code == 404
    other = mk(api, "Someone Else", age=20)
    assert api.get(f"/patients/{other}/files/{f1['file_id']}/pages/1/image").status_code == 404


# ------------------------------------------------------------------ chat
def chat(api, pid, q):
    r = api.post(f"/patients/{pid}/chat", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def test_chat_answers_with_citations(api, seeded):
    pid, f1, f2 = seeded
    a = chat(api, pid, "What medications is the patient taking?")
    assert a["status"] == "answered" and "Losartan" in a["answer"]
    cit = a["citations"][0]
    assert cit["filename"] in ("r1.pdf", "r2.pdf") and cit.get("excerpt")
    labs = chat(api, pid, "Compare the latest glucose with the previous result")
    assert "150" in labs["answer"] and "126" in labs["answer"]


def test_chat_insufficient_evidence_does_not_invent(api, drug_db):
    pid = mk(api)
    a = chat(api, pid, "What was the patient's cholesterol level?")
    assert a["status"] == "insufficient_evidence" and a["citations"] == []
    x = chat(api, pid, "What does the chest X-ray show?")
    assert x["status"] == "insufficient_evidence"


def test_chat_declines_clinical_advice(api, seeded):
    pid, *_ = seeded
    a = chat(api, pid, "Should I stop taking Losartan and start something else?")
    assert a["status"] == "declined" and a["citations"] == []


def test_chat_never_leaks_across_patients(api, seeded):
    pid, *_ = seeded
    other = mk(api, "Someone Else", age=20)
    a = chat(api, other, "What medications is the patient taking?")
    assert "Losartan" not in str(a) and "Metformin" not in str(a)
    b = chat(api, other, f"What medications does {pid} take?")
    assert b["status"] == "declined" and "Losartan" not in str(b)
    assert api.post("/patients/pat_nope/chat", json={"question": "hi"}).status_code == 404


def test_chat_source_question_cites_filename_and_page(api, seeded):
    pid, *_ = seeded
    a = chat(api, pid, "Where does it say the patient takes Losartan?")
    sourced = [c for c in a["citations"] if c["filename"]]
    assert sourced and sourced[0]["filename"] in ("r1.pdf", "r2.pdf") and sourced[0]["page"] == 1


def test_llm_explainer_output_is_validated(api, seeded):
    """An explainer that invents an unsupported value must be rejected."""
    from app.services import smart_chat
    pid, *_ = seeded

    def lying(question, passages):
        return "The patient's potassium is 9.9 mmol/L.", [0]

    out = smart_chat.ask(pid, "Tell me about the notes mentioning losartan please", explainer=lying)
    assert "9.9" not in out["answer"]
