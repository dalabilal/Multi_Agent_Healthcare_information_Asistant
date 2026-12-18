
import pytest
from fastapi.testclient import TestClient
from app.services import analysis_service
from app.config import settings
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "database_path", str(tmp_path / "test.db")
    )
    monkeypatch.setattr(
        settings, "upload_dir", str(tmp_path / "uploads")
    )

    with TestClient(app) as test_client:
        yield test_client


def test_create_patient_with_full_name(client):
    response = client.post(
        "/patients",
        json={
            "full_name": "Maymona Khanfar",
            "age": 25,
            "sex": "Female",
            "medications": ["Aspirin"],
        },
    )

    assert response.status_code == 201

    patient = response.json()
    assert patient["patient_id"].startswith("pat_")
    assert patient["full_name"] == "Maymona Khanfar"
    assert patient["age"] == 25
    assert patient["medications"] == ["Aspirin"]


def test_list_patients(client):
    first = client.post(
        "/patients",
        json={"full_name": "Patient One", "age": 30},
    )
    second = client.post(
        "/patients",
        json={"full_name": "Patient Two", "age": 40},
    )

    response = client.get("/patients")

    assert response.status_code == 200

    patients = response.json()
    assert len(patients) == 2
    assert patients[0]["patient_id"] == second.json()["patient_id"]
    assert patients[1]["patient_id"] == first.json()["patient_id"]


def test_list_patients_returns_empty_list(client):
    response = client.get("/patients")

    assert response.status_code == 200
    assert response.json() == []


def test_get_patient(client):
    created = client.post(
        "/patients",
        json={"full_name": "Patient Three", "age": 35},
    ).json()

    response = client.get(f"/patients/{created['patient_id']}")

    assert response.status_code == 200
    assert response.json()["patient_id"] == created["patient_id"]
    assert response.json()["full_name"] == "Patient Three"


def test_get_nonexistent_patient_returns_404(client):
    response = client.get("/patients/pat_nonexistent")

    assert response.status_code == 404
    assert response.json()["detail"] == "Patient not found"


def test_create_patient_without_full_name(client):
    response = client.post(
        "/patients",
        json={"age": 50},
    )

    assert response.status_code == 201
    assert response.json()["full_name"] is None

def test_get_patient_analyses_returns_empty_list(client):
    patient = client.post(
        "/patients",
        json={"full_name": "Patient Without Analyses", "age": 30},
    ).json()

    response = client.get(
        f"/patients/{patient['patient_id']}/analyses"
    )

    assert response.status_code == 200
    assert response.json() == []


def test_get_patient_analyses_returns_404_for_nonexistent_patient(client):
    response = client.get("/patients/pat_nonexistent/analyses")

    assert response.status_code == 404
    assert response.json()["detail"] == "Patient not found"


def test_get_patient_analyses_returns_runs(client):
    patient = client.post(
        "/patients",
        json={"full_name": "Patient With Analyses", "age": 35},
    ).json()

    first_run_id = analysis_service.create_run(patient["patient_id"])
    second_run_id = analysis_service.create_run(patient["patient_id"])

    response = client.get(
        f"/patients/{patient['patient_id']}/analyses"
    )

    assert response.status_code == 200

    analyses = response.json()
    assert len(analyses) == 2
    assert {item["run_id"] for item in analyses} == {
        first_run_id,
        second_run_id,
    }
    assert all(
        item["patient_id"] == patient["patient_id"]
        for item in analyses
    )