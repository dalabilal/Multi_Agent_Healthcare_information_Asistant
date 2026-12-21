import pytest

from tests.conftest import make_pdf, make_scanned_pdf, make_xray_png


def mk(api, name="Lina Haddad", **extra):
    body = {"full_name": name, "age": 54, "sex": "Female", **extra}
    return api.post("/patients", json=body)


def up(api, pid, name, data, ctype="application/pdf"):
    return api.post(f"/patients/{pid}/files", files={"file": (name, data, ctype)})


def test_patient_ids_unique_and_permanent(api):
    a = mk(api).json()
    b = mk(api, "Other Name").json()
    assert a["patient_id"] != b["patient_id"] and a["patient_id"].startswith("pat_")
    updated = api.patch(f"/patients/{a['patient_id']}", json={"full_name": "Lina H. Haddad", "age": 55}).json()
    assert updated["patient_id"] == a["patient_id"] and updated["age"] == 55
    assert api.get(f"/patients/{a['patient_id']}").json()["full_name"] == "Lina H. Haddad"


def test_client_cannot_choose_patient_id(api):
    response = api.post("/patients", json={"full_name": "X Y", "age": 1, "patient_id": "pat_custom"})
    assert response.status_code in (201, 422)
    if response.status_code == 201:
        assert response.json()["patient_id"] != "pat_custom"


def test_search_by_name_and_id(api):
    a = mk(api, "Lina Haddad").json()
    mk(api, "Omar Saleh", age=40, sex="Male")
    assert [p["full_name"] for p in api.get("/patients", params={"search": "lina"}).json()] == ["Lina Haddad"]
    assert [p["patient_id"] for p in api.get("/patients", params={"search": a["patient_id"]}).json()] == [a["patient_id"]]
    assert api.get("/patients", params={"search": "zzz"}).json() == []
    # wildcard characters are literal
    assert api.get("/patients", params={"search": "%"}).json() == []


def test_duplicate_guard_requires_confirmation(api):
    mk(api)
    again = mk(api)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "possible_duplicate"
    confirmed = api.post("/patients", params={"confirm_duplicate": "true"},
                         json={"full_name": "Lina Haddad", "age": 54, "sex": "Female"})
    assert confirmed.status_code == 201


def test_delete_patient_cascades(api, drug_db):
    pid = mk(api).json()["patient_id"]
    keep = mk(api, "Keep Me", age=30).json()["patient_id"]
    up(api, pid, "r.pdf", make_pdf(["Medical Report\nPatient Name: Lina Haddad\nCurrent medications:\n- Losartan 50 mg once daily"]))
    assert api.delete(f"/patients/{pid}").status_code == 204
    assert api.get(f"/patients/{pid}").status_code == 404
    assert api.get(f"/patients/{pid}/files").status_code in (200, 404)
    assert api.get(f"/patients/{keep}").status_code == 200


def test_unknown_patient_404(api):
    assert api.get("/patients/pat_nope").status_code == 404
    assert up(api, "pat_nope", "r.pdf", make_pdf(["x"])).status_code == 404


# ---- uploads -----------------------------------------------------------
def test_upload_without_id_is_accepted_not_verified(api):
    pid = mk(api).json()["patient_id"]
    r = up(api, pid, "no_id.pdf", make_pdf(["Medical Report\nPatient Name: Lina Haddad\nAllergies: Penicillin"]))
    assert r.status_code == 201
    body = r.json()
    assert body["identity_status"] == "not_verified"
    assert any(w["code"] == "patient_id_missing" and not w.get("blocking") for w in body["warnings"])


def test_conflicting_id_blocks_until_acknowledged(api, drug_db):
    pid = mk(api).json()["patient_id"]
    pdf = make_pdf(["Medical Report\nPatient ID: PAT-99999\nCurrent medications:\n- Metformin 500 mg twice daily"])
    # first give the patient an own document ID so that a different one conflicts
    own = make_pdf([f"Medical Report\nPatient ID: {pid}\nAllergies: none known"])
    f_own = up(api, pid, "own.pdf", own).json()
    assert f_own["identity_status"] == "verified"
    f_other = up(api, pid, "other.pdf", pdf).json()
    assert f_other["identity_status"] == "conflict"
    assert any(w["code"] == "patient_id_conflict" and w["blocking"] for w in f_other["warnings"])
    # the patient is never silently re-assigned
    assert f_other["patient_id"] == pid
    blocked = api.post(f"/patients/{pid}/analyses", json={})
    assert blocked.status_code == 409
    verdict = api.post(f"/patients/{pid}/validate").json()
    assert verdict["can_proceed"] is False and verdict["blocking"]
    ack = api.post(f"/patients/{pid}/files/{f_other['file_id']}/acknowledge-identity")
    assert ack.status_code == 200
    assert api.get(f"/patients/{pid}/files/{f_other['file_id']}").json()["identity_status"] == "conflict_acknowledged"
    assert api.post(f"/patients/{pid}/validate").json()["blocking"] == []


def test_validation_endpoint_reports_blocking_without_running(api):
    pid = mk(api).json()["patient_id"]
    up(api, pid, "a.pdf", make_pdf(["Medical Report\nPatient ID: PAT-11111"]))
    up(api, pid, "b.pdf", make_pdf(["Medical Report\nPatient ID: PAT-22222"]))
    verdict = api.post(f"/patients/{pid}/validate")
    assert verdict.status_code == 200 and verdict.json()["can_proceed"] is False
    assert api.get(f"/patients/{pid}/analyses").json() == []


@pytest.mark.parametrize("name,data,ctype,code", [
    ("empty.pdf", b"", "application/pdf", 400),
    ("fake.pdf", b"not a pdf at all", "application/pdf", 422),
    ("fake.png", b"not an image", "image/png", 422),
    ("notes.txt", b"hello", "text/plain", 415),
    ("run.exe", b"MZ", "application/octet-stream", 415),
    ("wrongtype.pdf", b"%PDF-1.4", "image/png", 415),
])
def test_rejected_uploads(api, name, data, ctype, code):
    pid = mk(api).json()["patient_id"]
    assert up(api, pid, name, data, ctype).status_code == code
    assert api.get(f"/patients/{pid}/files").json() == []


def test_oversized_upload_rejected(api):
    pid = mk(api).json()["patient_id"]
    big = b"%PDF-1.4" + b"0" * (10 * 1024 * 1024 + 1)
    assert up(api, pid, "big.pdf", big).status_code == 413


def test_duplicate_upload_is_flagged_and_excluded(api):
    pid = mk(api).json()["patient_id"]
    data = make_pdf(["Medical Report\nPatient Name: Lina Haddad\nAllergies: Penicillin"])
    first = up(api, pid, "a.pdf", data).json()
    second = up(api, pid, "a_copy.pdf", data).json()
    assert second["duplicate_of"]["file_id"] == first["file_id"]
    assert any(w["code"] == "duplicate_upload" for w in second["warnings"])


def test_scanned_pdf_uses_ocr(api):
    pid = mk(api).json()["patient_id"]
    data = make_scanned_pdf(["Medical Report", "Allergies: Penicillin", "Current medications:", "Losartan 50 mg once daily"])
    r = up(api, pid, "scan.pdf", data)
    assert r.status_code == 201, r.text
    ex = r.json()["extraction"]
    assert ex["ocr_used"] is True
    assert "losartan" in {m["normalized"] for m in ex["medications"]}


def test_file_belongs_to_one_patient_only(api):
    a = mk(api).json()["patient_id"]
    b = mk(api, "Second Person", age=33).json()["patient_id"]
    f = up(api, a, "a.pdf", make_pdf(["Medical Report"])).json()
    assert api.get(f"/patients/{b}/files/{f['file_id']}").status_code == 404
    assert api.get(f"/patients/{b}/files/{f['file_id']}/content").status_code == 404
    assert api.delete(f"/patients/{b}/files/{f['file_id']}").status_code in (204, 404)
    assert api.get(f"/patients/{a}/files/{f['file_id']}").status_code == 200


def test_file_deletion_then_gone(api):
    pid = mk(api).json()["patient_id"]
    f = up(api, pid, "a.pdf", make_pdf(["Medical Report"])).json()
    assert api.delete(f"/patients/{pid}/files/{f['file_id']}").status_code == 204
    assert api.get(f"/patients/{pid}/files").json() == []


def test_xray_upload_reports_image_info(api):
    pid = mk(api).json()["patient_id"]
    r = up(api, pid, "chest.png", make_xray_png(), "image/png")
    assert r.status_code == 201 and r.json()["kind"] == "xray"
    assert r.json()["image_info"]


def test_unreviewed_conflict_document_does_not_leak_into_views(api):
    pid = mk(api).json()["patient_id"]
    f = up(api, pid, "other.pdf", make_pdf(
        ["Medical Report\nPatient ID: PAT-99999\nCurrent medications:\n- Metformin 500 mg twice daily"])).json()
    assert f["identity_status"] == "conflict"
    assert api.get(f"/patients/{pid}/evidence").json() == []
    assert "Metformin" not in str(api.get(f"/patients/{pid}/overview").json()["medications"])
    answer = api.post(f"/patients/{pid}/chat", json={"question": "What medications is the patient taking?"}).json()
    assert "Metformin" not in str(answer)
    api.post(f"/patients/{pid}/files/{f['file_id']}/acknowledge-identity")
    assert api.get(f"/patients/{pid}/evidence").json() != []
