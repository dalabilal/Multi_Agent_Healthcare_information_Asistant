"""Live, persisted execution status of each agent in a run."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.database.db import get_connection

logger = logging.getLogger(__name__)


def record_agent(
    run_id: str | None,
    agent_name: str,
    status: str,
    duration_seconds: float | None = None,
    detail: str | None = None,
) -> None:
    """Upsert an agent's status. Never raises: progress must not break a run."""
    if not run_id:
        return
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO run_agents (run_id, agent_name, status, duration_seconds, "
                "detail, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(run_id, agent_name) DO UPDATE SET status = excluded.status, "
                "duration_seconds = excluded.duration_seconds, detail = excluded.detail, "
                "updated_at = excluded.updated_at",
                (run_id, agent_name, status, duration_seconds, detail,
                 datetime.now(timezone.utc).isoformat()),
            )
    except Exception:  # pragma: no cover - e.g. run row not present in unit tests
        logger.debug("Could not record progress for %s", agent_name, exc_info=True)


def list_agents(run_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT agent_name, status, duration_seconds, detail, updated_at "
            "FROM run_agents WHERE run_id = ? ORDER BY updated_at, agent_name",
            (run_id,),
        ).fetchall()
    return [dict(r) for r in rows]
