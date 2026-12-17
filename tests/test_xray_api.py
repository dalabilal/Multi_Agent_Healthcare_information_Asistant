
import re

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.file_store import resolve_upload


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_path",
        str(tmp_path / "test.db"),
    )
    monkeypatch.setattr(
        settings,
        "upload_dir",
        str(tmp_path / "uploads"),
    )

    with TestClient(app) as test_client:
        yield test_client


def test_upload_xray_successfully(client):
    image_bytes = b"\x89PNG\r\n\x1a\nfake-image-content"

    response = client.post(
        "/xray/upload",
        files={
            "file": (
                "chest_xray.png",
                image_bytes,
                "image/png",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["filename"] == "chest_xray.png"

    xray_id = data["xray_id"]

    assert re.fullmatch(r"[0-9a-f]{32}", xray_id)

    saved_path = resolve_upload(xray_id, {".png"})

    assert saved_path is not None
    assert saved_path.exists()
    assert saved_path.read_bytes() == image_bytes


def test_upload_xray_accepts_jpeg(client):
    image_bytes = b"\xff\xd8\xff fake-jpeg-content"

    response = client.post(
        "/xray/upload",
        files={
            "file": (
                "chest_xray.jpg",
                image_bytes,
                "image/jpeg",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["filename"] == "chest_xray.jpg"
    assert resolve_upload(data["xray_id"], {".jpg"}) is not None


def test_upload_xray_rejects_unsupported_file_type(client):
    response = client.post(
        "/xray/upload",
        files={
            "file": (
                "report.pdf",
                b"PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 415


def test_upload_xray_rejects_empty_file(client):
    response = client.post(
        "/xray/upload",
        files={
            "file": (
                "empty.png",
                b"",
                "image/png",
            )
        },
    )

    assert response.status_code == 400


def test_upload_xray_rejects_oversized_file(client):
    image_bytes = b"\x89PNG\r\n\x1a\n" + (
        b"x" * (10 * 1024 * 1024)
    )

    response = client.post(
        "/xray/upload",
        files={
            "file": (
                "large.png",
                image_bytes,
                "image/png",
            )
        },
    )

    assert response.status_code == 413
