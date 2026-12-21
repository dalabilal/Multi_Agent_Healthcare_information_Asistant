
import json
import logging
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any


DATA_FILE = Path(__file__).parent / "drug_data.json"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_FILE = (
    PROJECT_ROOT
    / "data"
    / "drug_interactions"
    / "processed"
    / "drug_interactions.db"
)


@lru_cache(maxsize=1)
def _load_data() -> dict[str, Any]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def _normalize_text(text: str) -> str:
    """Normalize text for case-insensitive drug-name matching."""
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _matches_name(text: str, name: str) -> bool:
    """Check whether a drug name appears as a complete phrase."""
    normalized_text = _normalize_text(text)
    normalized_name = _normalize_text(name)

    if not normalized_name:
        return False

    return bool(
        re.search(
            rf"(?<!\w){re.escape(normalized_name)}(?!\w)",
            normalized_text,
        )
    )


_BUILD_TRIED = False


def ensure_database() -> bool:
    """Build the SQLite database from the raw Kaggle CSVs once, if needed."""
    global _BUILD_TRIED
    if DATABASE_FILE.exists():
        return True
    raw_dir = DATABASE_FILE.parent.parent / "raw"
    if _BUILD_TRIED or not raw_dir.is_dir():
        return False
    _BUILD_TRIED = True
    try:
        from app.drugs.dataset_builder import build_database

        build_database(raw_dir, DATABASE_FILE)
        _load_database_drugs.cache_clear()
        return True
    except Exception:  # missing/unsupported CSVs: stay on the curated list
        logging.getLogger(__name__).exception("Could not build the drug interaction database")
        return False


@lru_cache(maxsize=4)
def _drugs_from_file(path: str, mtime: float) -> list[dict[str, Any]]:
    with sqlite3.connect(path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT drugbank_id, name FROM drugs ORDER BY LENGTH(name) DESC").fetchall()
    return [dict(row) for row in rows]


def _load_database_drugs() -> list[dict[str, Any]]:
    """Load drug names and DrugBank IDs from the SQLite database."""
    if not ensure_database():
        return []
    return _drugs_from_file(str(DATABASE_FILE), DATABASE_FILE.stat().st_mtime)


_load_database_drugs.cache_clear = _drugs_from_file.cache_clear  # type: ignore[attr-defined]


def normalize_drug(text: str) -> dict[str, Any] | None:
    """
    Match free text to a known drug.

    Existing JSON entries are checked first to preserve their aliases
    and RxCUI identifiers. SQLite provides additional DrugBank entries.
    """
    if not text or not text.strip():
        return None

    # Preserve existing verified entries and their aliases.
    for drug in _load_data()["drugs"]:
        for name in [drug["name"], *drug["aliases"]]:
            if _matches_name(text, name):
                return drug

    # Search the expanded DrugBank dataset.
    for drug in _load_database_drugs():
        if _matches_name(text, drug["name"]):
            return {
                "name": drug["name"].casefold(),
                "rxcui": None,
                "aliases": [],
                "drugbank_id": drug["drugbank_id"],
                "source": "drugbank_dataset",
            }

    return None


def find_interactions(
    drug_a: str,
    drug_b: str,
) -> list[dict[str, Any]]:
    """
    Return all interaction records for a pair, regardless of order.

    Existing JSON records are returned first. SQLite records are
    returned as additional records from the expanded dataset.
    """
    pair = {drug_a.casefold(), drug_b.casefold()}

    if len(pair) != 2:
        return []

    results = []

    # Keep the existing JSON records.
    for interaction in _load_data()["interactions"]:
        existing_pair = {
            interaction["drug_a"].casefold(),
            interaction["drug_b"].casefold(),
        }

        if existing_pair == pair:
            results.append(interaction)

    # Retrieve all matching SQLite records.
    if ensure_database():
        with sqlite3.connect(DATABASE_FILE) as connection:
            connection.row_factory = sqlite3.Row

            rows = connection.execute(
                """
                SELECT interaction_id, drug_a, drug_b, mechanism, action
                FROM interactions
                WHERE
                    (drug_a = ? COLLATE NOCASE AND drug_b = ? COLLATE NOCASE)
                    OR
                    (drug_a = ? COLLATE NOCASE AND drug_b = ? COLLATE NOCASE)
                ORDER BY interaction_id
                """,
                (drug_a, drug_b, drug_b, drug_a),
            ).fetchall()

        for row in rows:
            results.append(
                {
                    "id": f"drugbank_dataset:{row['interaction_id']}",
                    "drug_a": row["drug_a"].casefold(),
                    "drug_b": row["drug_b"].casefold(),
                    "severity": None,
                    "description": " ".join(
                        part for part in (
                            f"Mechanism: {row['mechanism']}." if row["mechanism"] else "",
                            f"Action: {row['action']}." if row["action"] else "",
                        ) if part
                    ) or "An interaction is recorded for this pair in the dataset.",
                    "mechanism": row["mechanism"],
                    "action": row["action"],
                    "source_name": "Kaggle DrugBank interaction dataset",
                    "source_url": None,
                }
            )

    return results


def find_interaction(
    drug_a: str,
    drug_b: str,
) -> dict[str, Any] | None:
    """
    Backward-compatible lookup returning the first matching record.

    Use find_interactions() when all records are required.
    """
    records = find_interactions(drug_a, drug_b)
    return records[0] if records else None
