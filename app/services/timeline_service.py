"""Chronological patient timeline."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.db import get_connection

# Event types are a closed vocabulary so the UI can style them reliably.
EVENT_TYPES = {
    "patient_registered",
    "document_uploaded",
    "xray_uploaded",
    "lab_results",
    "xray_analyzed",
    "medication_change",
    "condition_new",
    "analysis_run",
    "report_generated",
    "profile_updated",
    "change_resolved",
}


def normalize_date(value: str | None) -> str:
    """Return a full ISO-8601 UTC timestamp (date-only values get 00:00)."""
    if not value:
        return datetime.now(timezone.utc).isoformat()
    value = value.strip()
    if len(value) == 10:
        return f"{value}T00:00:00+00:00"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc).isoformat()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def add_event(
    conn: sqlite3.Connection,
    *,
    patient_id: str,
    event_type: str,
    title: str,
    event_date: str | None = None,
    date_source: str = "recorded",
    description: str | None = None,
    source_type: str | None = None,
    source_id: str | None = None,
    run_id: str | None = None,
    report_id: str | None = None,
    file_id: str | None = None,
    dedupe_key: str | None = None,
) -> str | None:
    """Insert an event inside the caller's transaction (idempotent by key)."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unknown timeline event type: {event_type}")

    event_id = f"evt_{uuid.uuid4().hex[:12]}"
    cursor = conn.execute(
        "INSERT OR IGNORE INTO timeline_events (event_id, patient_id, event_type, "
        "event_date, date_source, title, description, source_type, source_id, "
        "run_id, report_id, file_id, dedupe_key, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            event_id,
            patient_id,
            event_type,
            normalize_date(event_date),
            date_source,
            title,
            description,
            source_type,
            source_id,
            run_id,
            report_id,
            file_id,
            dedupe_key,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return event_id if cursor.rowcount else None


def list_events(
    patient_id: str,
    event_types: list[str] | None = None,
    newest_first: bool = True,
) -> list[dict[str, Any]]:
    query = (
        "SELECT t.*, f.original_filename AS file_name FROM timeline_events t "
        "LEFT JOIN patient_files f ON f.file_id = t.file_id "
        "WHERE t.patient_id = ?"
    )
    params: list[Any] = [patient_id]
    if event_types:
        query += f" AND t.event_type IN ({','.join('?' * len(event_types))})"
        params.extend(event_types)
    query += " ORDER BY t.event_date " + ("DESC" if newest_first else "ASC")
    query += ", t.created_at " + ("DESC" if newest_first else "ASC")

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    events = []
    for row in rows:
        events.append(
            {
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "event_date": row["event_date"],
                "date_source": row["date_source"],
                "title": row["title"],
                "description": row["description"],
                "source_type": row["source_type"],
                "source_id": row["source_id"],
                "source_name": row["file_name"],
                "file_id": row["file_id"],
                "run_id": row["run_id"],
                "report_id": row["report_id"],
            }
        )
    return events
