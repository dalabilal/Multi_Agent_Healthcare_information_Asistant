"""Optional, unique identity number (national ID / passport).

The generated patient_id stays the primary key. The identity number is
optional, unique when present, stored outside profile_json and only ever
returned masked. All numbers here are invented test values.
"""
import sqlite3

from app.config import settings
from app.database.migrations import LATEST_VERSION, get_version, migrate
from app.services.patient_service import mask_identity, normalize_identity


def _create(api, **body):
    return api.post("/patients", json={"full_name": "Test Person", **body})


def test_identity_is_optional(api):
    response = _create(api)
    assert response.status_code == 201
    body = response.json()
    assert body["patient_id"].startswith("pat_")
    assert body["national_id_masked"] is None and body["id_type"] is None


def test_identity_is_stored_normalized_and_returned_masked(api):
    body = _create(api, national_id="123-456 789").json()
    assert body["id_type"] == "national_id"
    assert body["national_id_masked"] == "•••••6789"
    assert "national_id" not in body
    assert "123456789" not in str(api.get(f"/patients/{body['patient_id']}").json())


def test_same_number_is_rejected_even_when_duplicates_are_confirmed(api):
    first = _create(api, national_id="123456789").json()["patient_id"]
    response = api.post(
        "/patients?confirm_duplicate=true",
        json={"full_name": "Someone Else", "national_id": "123 456 789"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "identity_exists"
    assert response.json()["detail"]["existing_patient_id"] == first


def test_same_number_with_a_different_type_is_a_different_identity(api):
    assert _create(api, national_id="AB12345", id_type="passport").status_code == 201
    assert _create(api, full_name="B", national_id="12345").status_code == 201


def test_invalid_numbers_are_rejected(api):
    response = _create(api, national_id="12a45")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_identity"
    assert _create(api, national_id="1234", id_type="national_id").status_code == 422


def test_name_age_sex_warning_still_works_without_identity(api):
    assert _create(api, age=40, sex="Male").status_code == 201
    response = _create(api, age=40, sex="Male")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "possible_duplicate"


def test_update_adds_changes_and_removes_the_number(api):
    pid = _create(api).json()["patient_id"]
    added = api.patch(f"/patients/{pid}", json={"national_id": "987654321"}).json()
    assert added["national_id_masked"] == "•••••4321"

    other = _create(api, full_name="Other").json()["patient_id"]
    clash = api.patch(f"/patients/{other}", json={"national_id": "987654321"})
    assert clash.status_code == 409 and clash.json()["detail"]["existing_patient_id"] == pid

    # Saving its own number again is not a clash; other fields still update.
    same = api.patch(f"/patients/{pid}", json={"national_id": "987654321", "age": 50})
    assert same.status_code == 200 and same.json()["age"] == 50

    kept = api.patch(f"/patients/{pid}", json={"age": 51}).json()
    assert kept["national_id_masked"] == "•••••4321"      # left out = unchanged

    removed = api.patch(f"/patients/{pid}", json={"national_id": ""}).json()
    assert removed["national_id_masked"] is None and removed["id_type"] is None
    assert _create(api, full_name="Reuse", national_id="987654321").status_code == 201


def test_search_matches_only_the_full_number(api):
    pid = _create(api, national_id="555666777").json()["patient_id"]
    found = api.get("/patients", params={"search": "555-666-777"}).json()
    assert [p["patient_id"] for p in found] == [pid]
    assert api.get("/patients", params={"search": "5556"}).json() == []


def test_number_never_reaches_profile_json_or_overview(api):
    pid = _create(api, national_id="111222333").json()["patient_id"]
    conn = sqlite3.connect(settings.database_path)
    profile_json, number = conn.execute(
        "SELECT profile_json, national_id FROM patients WHERE patient_id = ?", (pid,)
    ).fetchone()
    assert number == "111222333" and "111222333" not in profile_json
    overview = api.get(f"/patients/{pid}/overview").json()
    assert overview["patient"]["national_id_masked"] == "•••••2333"
    assert "111222333" not in str(overview)


def test_migration_adds_identity_columns_to_an_existing_database(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE patients (patient_id TEXT PRIMARY KEY, profile_json TEXT NOT NULL, created_at TEXT NOT NULL);"
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, patient_id TEXT, status TEXT NOT NULL, state_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"
        "CREATE TABLE reports (report_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, patient_id TEXT, report_json TEXT NOT NULL, created_at TEXT NOT NULL);"
        "INSERT INTO patients VALUES ('pat_000000000001', '{\"patient_id\": \"pat_000000000001\"}', '2025-01-01');"
    )
    conn.commit()
    conn.close()
    assert migrate(path) == LATEST_VERSION
    conn = sqlite3.connect(path)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(patients)")}
    assert {"id_type", "national_id"} <= columns
    assert get_version(conn) == LATEST_VERSION
    assert conn.execute("SELECT national_id FROM patients").fetchone()[0] is None


def test_helpers():
    assert normalize_identity(None, " ") == (None, None)
    assert normalize_identity("passport", "ab 12345") == ("passport", "AB12345")
    assert mask_identity("12345") == "•••45"
