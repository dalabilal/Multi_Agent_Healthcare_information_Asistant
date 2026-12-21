"""Shared fixtures. No test depends on files outside the repository."""

import io
import sqlite3
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.config import settings
from app.drugs import lookup
from app.main import app


@pytest.fixture(autouse=True)
def _no_writes_to_real_data_dir(tmp_path_factory, monkeypatch):
    """No test may create files in the project's real data/ directory."""
    base = tmp_path_factory.mktemp("default_storage")
    monkeypatch.setattr(settings, "database_path", str(base / "default.db"))
    monkeypatch.setattr(settings, "upload_dir", str(base / "uploads"))
    monkeypatch.setattr(settings, "artifact_dir", str(base / "artifacts"))
    monkeypatch.setattr(settings, "medical_sources_online", False)  # tests never use the network
    monkeypatch.setattr(settings, "use_llm_medical_qa", False)
    monkeypatch.setattr(settings, "redis_url", "")
    monkeypatch.setattr(settings, "use_vector_store", False)  # no model download in tests
    monkeypatch.setattr(settings, "chroma_path", str(base / "chroma"))
    from app.services import cache, medical_knowledge
    medical_knowledge.reset_vector_state()
    cache.reset_for_tests()  # no cached answers leak between tests


@pytest.fixture()
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test.db"))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "artifact_dir", str(tmp_path / "artifacts"))
    return tmp_path


@pytest.fixture()
def api(isolated_storage):
    with TestClient(app) as client:
        yield client


@pytest.fixture()
def drug_db(tmp_path, monkeypatch):
    """A tiny DrugBank-shaped database used ONLY by tests (clearly synthetic).

    Pairs here are test records, not clinical claims.
    """
    path = tmp_path / "drug_interactions.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE drugs (drugbank_id TEXT, name TEXT, target TEXT, enzyme TEXT, smile TEXT);
        CREATE TABLE interactions (interaction_id INTEGER, drug_a TEXT, drug_b TEXT,
                                   mechanism TEXT, action TEXT);
        INSERT INTO drugs VALUES ('DB-T1','Apixaban','','',''),('DB-T2','Bivalirudin','','',''),
                                 ('DB-T3','Losartan','','',''),('DB-T4','Metformin','','','');
        INSERT INTO interactions VALUES (1,'Apixaban','Bivalirudin','TEST mechanism A','increase');
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(lookup, "DATABASE_FILE", path)
    lookup._load_database_drugs.cache_clear()
    yield path
    lookup._load_database_drugs.cache_clear()


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        y = 72
        for line in text.splitlines():
            page.insert_text((72, y), line, fontsize=11)
            y += 16
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf(lines: list[str]) -> bytes:
    """An image-only PDF (no text layer) so OCR must be used."""
    img = Image.new("RGB", (1240, 70 * len(lines) + 80), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    for i, line in enumerate(lines):
        draw.text((60, 40 + 70 * i), line, fill="black", font=font)
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=620, height=img.height / 2)
    page.insert_image(page.rect, stream=buffer.getvalue())
    data = doc.tobytes()
    doc.close()
    return data


def make_xray_png() -> bytes:
    """A synthetic chest-like image. NOT a real radiograph; used for plumbing tests."""
    rng = np.random.default_rng(0)
    y, x = np.mgrid[0:512, 0:512]
    img = 120 + 60 * np.exp(-(((x - 256) / 180) ** 2 + ((y - 256) / 220) ** 2))
    img = img + rng.normal(0, 12, (512, 512))
    img[:, :80] *= 0.6
    buffer = io.BytesIO()
    Image.fromarray(np.clip(img, 0, 255).astype("uint8")).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture(scope="session")
def xray_image_path(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("xray") / "synthetic_chest.png"
    path.write_bytes(make_xray_png())
    return str(path)
