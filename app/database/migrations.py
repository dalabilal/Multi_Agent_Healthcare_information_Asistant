"""Versioned, additive SQLite migrations.

The database version is stored in ``PRAGMA user_version``. Each migration is
applied exactly once, inside a transaction, in order. Migrations only *add*
tables, columns and indexes and back-fill new columns from existing data, so
existing patients, runs and reports are preserved.

Before any pending migration runs against a database that already holds data,
a consistent copy of the database file is written next to it
(``<name>.bak-v<from>-<timestamp>``).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Migration 1: patient-centred architecture
# --------------------------------------------------------------------------

_MIGRATION_1_SQL = """
ALTER TABLE patients ADD COLUMN full_name  TEXT;
ALTER TABLE patients ADD COLUMN updated_at TEXT;

ALTER TABLE runs ADD COLUMN started_at   TEXT;
ALTER TABLE runs ADD COLUMN completed_at TEXT;

CREATE INDEX IF NOT EXISTS idx_patients_full_name
    ON patients (full_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_runs_patient
    ON runs (patient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reports_patient
    ON reports (patient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reports_run
    ON reports (run_id);

-- Every uploaded file belongs to exactly one existing patient.
CREATE TABLE IF NOT EXISTS patient_files (
    file_id          TEXT PRIMARY KEY,
    patient_id       TEXT NOT NULL,
    kind             TEXT NOT NULL CHECK (kind IN ('document', 'xray')),
    original_filename TEXT NOT NULL,
    stored_suffix    TEXT NOT NULL,
    mime_type        TEXT,
    size_bytes       INTEGER NOT NULL,
    content_sha256   TEXT NOT NULL,
    uploaded_at      TEXT NOT NULL,
    doc_patient_id   TEXT,
    identity_status  TEXT NOT NULL DEFAULT 'not_verified'
        CHECK (identity_status IN
            ('not_verified', 'verified', 'conflict', 'conflict_acknowledged')),
    identity_ack_at  TEXT,
    exam_date        TEXT,
    validation_json  TEXT NOT NULL DEFAULT '{}',
    extraction_json  TEXT,
    FOREIGN KEY (patient_id) REFERENCES patients (patient_id)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_patient_files_patient
    ON patient_files (patient_id, uploaded_at);
CREATE INDEX IF NOT EXISTS idx_patient_files_hash
    ON patient_files (patient_id, content_sha256);

-- Which files were the input of which analysis run.
CREATE TABLE IF NOT EXISTS run_files (
    run_id  TEXT NOT NULL,
    file_id TEXT NOT NULL,
    PRIMARY KEY (run_id, file_id),
    FOREIGN KEY (run_id)  REFERENCES runs (run_id) ON DELETE CASCADE,
    FOREIGN KEY (file_id) REFERENCES patient_files (file_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_run_files_file ON run_files (file_id);

-- Real execution status of every agent in a run.
CREATE TABLE IF NOT EXISTS run_agents (
    run_id           TEXT NOT NULL,
    agent_name       TEXT NOT NULL,
    status           TEXT NOT NULL,
    duration_seconds REAL,
    detail           TEXT,
    updated_at       TEXT NOT NULL,
    PRIMARY KEY (run_id, agent_name),
    FOREIGN KEY (run_id) REFERENCES runs (run_id) ON DELETE CASCADE
);

-- Structured facts extracted from documents / produced by models, each with
-- its provenance. Rows are never rewritten by a later analysis.
CREATE TABLE IF NOT EXISTS extracted_findings (
    finding_id          TEXT PRIMARY KEY,
    patient_id          TEXT NOT NULL,
    file_id             TEXT,
    run_id              TEXT,
    category            TEXT NOT NULL,
    label               TEXT NOT NULL,
    normalized_value    TEXT,
    details_json        TEXT NOT NULL DEFAULT '{}',
    page_number         INTEGER,
    excerpt             TEXT,
    confidence          REAL,
    verification_status TEXT NOT NULL,
    observed_date       TEXT,
    date_source         TEXT,
    created_at          TEXT NOT NULL,
    FOREIGN KEY (patient_id) REFERENCES patients (patient_id)
        ON DELETE CASCADE,
    FOREIGN KEY (file_id) REFERENCES patient_files (file_id)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_findings_patient_cat
    ON extracted_findings (patient_id, category);
CREATE INDEX IF NOT EXISTS idx_findings_file ON extracted_findings (file_id);
CREATE INDEX IF NOT EXISTS idx_findings_run  ON extracted_findings (run_id);

-- Differences between new information and the patient's earlier records.
-- They are proposals: nothing changes the patient profile until accepted.
CREATE TABLE IF NOT EXISTS detected_changes (
    change_id     TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL,
    run_id        TEXT,
    file_id       TEXT,
    category      TEXT NOT NULL,
    change_type   TEXT NOT NULL,
    subject       TEXT NOT NULL,
    previous_json TEXT,
    current_json  TEXT,
    message       TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'dismissed', 'informational')),
    created_at    TEXT NOT NULL,
    resolved_at   TEXT,
    FOREIGN KEY (patient_id) REFERENCES patients (patient_id)
        ON DELETE CASCADE,
    FOREIGN KEY (file_id) REFERENCES patient_files (file_id)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_changes_patient
    ON detected_changes (patient_id, status, created_at);
CREATE INDEX IF NOT EXISTS idx_changes_run ON detected_changes (run_id);

-- Chronological medical events of a patient.
CREATE TABLE IF NOT EXISTS timeline_events (
    event_id    TEXT PRIMARY KEY,
    patient_id  TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    event_date  TEXT NOT NULL,
    date_source TEXT NOT NULL DEFAULT 'recorded',
    title       TEXT NOT NULL,
    description TEXT,
    source_type TEXT,
    source_id   TEXT,
    run_id      TEXT,
    report_id   TEXT,
    file_id     TEXT,
    dedupe_key  TEXT,
    created_at  TEXT NOT NULL,
    FOREIGN KEY (patient_id) REFERENCES patients (patient_id)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_timeline_patient_date
    ON timeline_events (patient_id, event_date);
CREATE UNIQUE INDEX IF NOT EXISTS idx_timeline_dedupe
    ON timeline_events (patient_id, dedupe_key)
    WHERE dedupe_key IS NOT NULL;
"""


def _set_aside_incompatible_tables(conn: sqlite3.Connection, statements: list[str]) -> None:
    """Rename pre-existing tables whose columns differ from the new definition.

    A database can already hold a table with the same name from an earlier,
    different version of the app. ``CREATE TABLE IF NOT EXISTS`` would silently
    keep that old table and the following indexes would fail. The old table is
    kept (renamed ``<name>_legacy_v0``), never dropped.
    """
    reference = sqlite3.connect(":memory:")
    try:
        for statement in statements:
            match = re.match(r"CREATE TABLE IF NOT EXISTS (\w+)", statement, re.I)
            if not match:
                continue
            name = match.group(1)
            existing = {r[1] for r in conn.execute(f"PRAGMA table_info({name})")}
            if not existing:
                continue
            reference.execute(statement.replace("IF NOT EXISTS ", ""))
            wanted = {r[1] for r in reference.execute(f"PRAGMA table_info({name})")}
            if wanted <= existing:
                continue
            for _, index_name, *_rest in conn.execute(f"PRAGMA index_list({name})").fetchall():
                if not index_name.startswith("sqlite_autoindex"):
                    conn.execute(f"DROP INDEX IF EXISTS {index_name}")
            legacy = f"{name}_legacy_v0"
            n = 1
            while conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (legacy,)).fetchone():
                n += 1
                legacy = f"{name}_legacy_v0_{n}"
            conn.execute(f"ALTER TABLE {name} RENAME TO {legacy}")
            logger.warning("Table %s had an incompatible layout; kept as %s", name, legacy)
    finally:
        reference.close()


def _migration_1(conn: sqlite3.Connection) -> None:
    statements = _split_statements(_MIGRATION_1_SQL)
    _set_aside_incompatible_tables(conn, statements)
    for statement in statements:
        conn.execute(statement)

    # Back-fill the searchable name from the stored profile JSON.
    now = datetime.now(timezone.utc).isoformat()
    for row in conn.execute(
        "SELECT patient_id, profile_json, created_at FROM patients"
    ).fetchall():
        try:
            name = json.loads(row[1]).get("full_name")
        except (ValueError, AttributeError):
            name = None
        conn.execute(
            "UPDATE patients SET full_name = ?, updated_at = ? "
            "WHERE patient_id = ?",
            (name, row[2] or now, row[0]),
        )

    # Existing runs keep their data; use created/updated as lifecycle dates.
    conn.execute(
        "UPDATE runs SET started_at = created_at, "
        "completed_at = CASE WHEN status IN ('completed', 'failed') "
        "THEN updated_at END"
    )

    # Seed the timeline from history that already exists (idempotent).
    for row in conn.execute(
        "SELECT patient_id, created_at FROM patients"
    ).fetchall():
        _insert_event(
            conn,
            patient_id=row[0],
            event_type="patient_registered",
            event_date=row[1],
            title="Patient registered",
            source_type="patient",
            source_id=row[0],
            dedupe_key="registered",
        )

    for row in conn.execute(
        "SELECT run_id, patient_id, status, created_at, updated_at "
        "FROM runs WHERE patient_id IS NOT NULL"
    ).fetchall():
        if row[2] != "completed":
            continue
        _insert_event(
            conn,
            patient_id=row[1],
            event_type="analysis_run",
            event_date=row[4],
            title="Analysis completed",
            source_type="run",
            source_id=row[0],
            run_id=row[0],
            dedupe_key=f"run:{row[0]}",
        )

    for row in conn.execute(
        "SELECT report_id, run_id, patient_id, created_at FROM reports "
        "WHERE patient_id IS NOT NULL"
    ).fetchall():
        _insert_event(
            conn,
            patient_id=row[2],
            event_type="report_generated",
            event_date=row[3],
            title="Report generated",
            source_type="report",
            source_id=row[0],
            run_id=row[1],
            report_id=row[0],
            dedupe_key=f"report:{row[0]}",
        )


_MIGRATION_2_SQL = """
ALTER TABLE patients ADD COLUMN id_type     TEXT;
ALTER TABLE patients ADD COLUMN national_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_patients_identity
    ON patients (id_type, national_id)
    WHERE national_id IS NOT NULL;
"""


def _migration_2(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(patients)")}
    for statement in _split_statements(_MIGRATION_2_SQL):
        column = re.match(r"ALTER TABLE patients ADD COLUMN (\w+)", statement)
        if column and column.group(1) in columns:
            continue  # already added (e.g. a partially upgraded copy)
        conn.execute(statement)


def _insert_event(conn: sqlite3.Connection, **values) -> None:
    import uuid

    conn.execute(
        "INSERT OR IGNORE INTO timeline_events (event_id, patient_id, "
        "event_type, event_date, date_source, title, description, "
        "source_type, source_id, run_id, report_id, file_id, dedupe_key, "
        "created_at) VALUES (?, ?, ?, ?, 'recorded', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            f"evt_{uuid.uuid4().hex[:12]}",
            values["patient_id"],
            values["event_type"],
            values["event_date"],
            values["title"],
            values.get("description"),
            values.get("source_type"),
            values.get("source_id"),
            values.get("run_id"),
            values.get("report_id"),
            values.get("file_id"),
            values.get("dedupe_key"),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def _split_statements(script: str) -> list[str]:
    """Split a script on semicolons (no semicolons occur inside literals)."""
    cleaned = "\n".join(
        line for line in script.splitlines() if not line.strip().startswith("--")
    )
    return [part.strip() for part in cleaned.split(";") if part.strip()]


MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [_migration_1, _migration_2]
LATEST_VERSION = len(MIGRATIONS)


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------


def get_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def backup_database(db_path: str | Path, label: str) -> Path | None:
    """Write a consistent copy of a database file. Returns its path."""
    source = Path(db_path)
    if not source.exists() or source.stat().st_size == 0:
        return None

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = source.with_name(f"{source.name}.bak-{label}-{stamp}")

    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)  # safe even if the database is in use
    finally:
        dst.close()
        src.close()
    return target


def _has_user_data(conn: sqlite3.Connection) -> bool:
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    return any(
        name in tables
        and conn.execute(f"SELECT 1 FROM {name} LIMIT 1").fetchone()
        for name in ("patients", "runs", "reports")
    )


def migrate(db_path: str | Path) -> int:
    """Apply all pending migrations and return the resulting version."""
    path = Path(db_path)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        current = get_version(conn)
        if current >= LATEST_VERSION:
            return current

        if _has_user_data(conn):
            backup = backup_database(path, f"v{current}")
            logger.info("Database backed up to %s before migrating", backup)

        for version in range(current + 1, LATEST_VERSION + 1):
            conn.execute("BEGIN IMMEDIATE")
            try:
                MIGRATIONS[version - 1](conn)
                conn.execute(f"PRAGMA user_version = {version}")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                logger.exception("Migration %s failed; rolled back", version)
                raise
            logger.info("Applied database migration %s", version)

        return LATEST_VERSION
    finally:
        conn.close()
