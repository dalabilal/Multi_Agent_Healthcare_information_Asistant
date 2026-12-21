import sqlite3

from app.config import settings
from app.database import db as db_module
from app.database.migrations import LATEST_VERSION, get_version, migrate

def _legacy_db(path):
    conn = sqlite3.connect(path)
    # use the real v0 schema so the test mirrors production
    conn.executescript(db_module.SCHEMA)
    conn.execute("INSERT INTO patients VALUES ('pat_old1', '{\"patient_id\": \"pat_old1\", \"full_name\": \"Old Patient\", \"age\": 60}', '2024-01-01T00:00:00+00:00')")
    conn.execute("INSERT INTO runs VALUES ('run_old1','pat_old1','completed','{}','2024-01-02T00:00:00+00:00','2024-01-02T00:05:00+00:00')")
    conn.execute("INSERT INTO reports VALUES ('rep_old1','run_old1','pat_old1','{\"x\": 1}','2024-01-02T00:05:00+00:00')")
    conn.commit()
    conn.close()


def test_fresh_database_reaches_latest_version(tmp_path):
    path = tmp_path / "fresh.db"
    conn = sqlite3.connect(path)
    conn.executescript(db_module.SCHEMA)
    conn.close()
    assert migrate(path) == LATEST_VERSION
    conn = sqlite3.connect(path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"patient_files", "run_files", "run_agents", "extracted_findings",
            "detected_changes", "timeline_events"} <= tables
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_legacy_data_survives_migration_and_is_backed_up(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_db(path)
    assert migrate(path) == LATEST_VERSION
    conn = sqlite3.connect(path)
    row = conn.execute("SELECT patient_id, full_name FROM patients").fetchone()
    assert row == ("pat_old1", "Old Patient")  # name backfilled into full_name
    assert conn.execute("SELECT report_json FROM reports WHERE report_id='rep_old1'").fetchone()[0] == '{"x": 1}'
    run = conn.execute("SELECT status, started_at, completed_at FROM runs").fetchone()
    assert run[0] == "completed" and run[1] and run[2]
    assert "patient_registered" in {r[0] for r in conn.execute("SELECT event_type FROM timeline_events")}
    backups = list(tmp_path.glob("legacy.db.bak-*"))
    assert len(backups) == 1
    old = sqlite3.connect(backups[0])
    assert old.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 1


def test_migration_is_idempotent(tmp_path):
    path = tmp_path / "idem.db"
    _legacy_db(path)
    migrate(path)
    before = get_version(sqlite3.connect(path))
    migrate(path)
    migrate(path)
    conn = sqlite3.connect(path)
    assert get_version(conn) == before == LATEST_VERSION
    assert conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 1
    # the backfilled registration event is not duplicated
    assert conn.execute(
        "SELECT COUNT(*) FROM timeline_events WHERE event_type='patient_registered'").fetchone()[0] == 1
    assert len(list(tmp_path.glob("idem.db.bak-*"))) == 1  # no backup when nothing to migrate


def test_init_db_uses_configured_path(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "x.db"))
    db_module.init_db()
    assert get_version(sqlite3.connect(tmp_path / "x.db")) == LATEST_VERSION


def test_backup_script_creates_restorable_copy(tmp_path, monkeypatch, capsys):
    from scripts import backup_database as script
    path = tmp_path / "app.db"
    _legacy_db(path)
    monkeypatch.setattr(settings, "database_path", str(path))
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "none"))
    assert script.main(["--output-dir", str(tmp_path / "bk")]) == 0
    copies = list((tmp_path / "bk").glob("app-*.db"))
    assert len(copies) == 1
    assert sqlite3.connect(copies[0]).execute("SELECT COUNT(*) FROM patients").fetchone()[0] == 1
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "missing.db"))
    assert script.main(["--output-dir", str(tmp_path / "bk")]) == 1


def test_preexisting_incompatible_table_is_set_aside_not_fatal(tmp_path):
    path = tmp_path / "odd.db"
    _legacy_db(path)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE patient_files (file_id TEXT PRIMARY KEY, patient_id TEXT, note TEXT)")
    conn.execute("CREATE INDEX idx_patient_files_patient ON patient_files (patient_id)")
    conn.execute("INSERT INTO patient_files VALUES ('f1','pat_old1','keep me')")
    conn.commit()
    conn.close()
    assert migrate(path) == LATEST_VERSION
    conn = sqlite3.connect(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(patient_files)")}
    assert "content_sha256" in cols
    assert conn.execute("SELECT note FROM patient_files_legacy_v0").fetchone()[0] == "keep me"
