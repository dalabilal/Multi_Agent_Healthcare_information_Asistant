"""Build the drug-interaction SQLite database from the Kaggle CSV files.

Works with the DrugBank-style Kaggle dataset (``drug_information_*.csv`` +
``drug_interaction.csv``) and tolerates other common column names. Only the
interaction file is required; the drug list is derived from it if missing.

    python scripts/build_drug_database.py
"""

from __future__ import annotations

import csv
import re
import sqlite3
from pathlib import Path

# canonical field -> accepted CSV header spellings (compared case/format-insensitively)
_INTERACTION_COLUMNS = {
    "drug_a": ["druga", "drug1", "drugone", "drugname1", "drug_a", "firstdrug", "name1"],
    "drug_b": ["drugb", "drug2", "drugtwo", "drugname2", "drug_b", "seconddrug", "name2"],
    "mechanism": ["mechanism", "interactiondescription", "description", "interaction", "effect"],
    "action": ["action", "severity", "risk", "level"],
    "interaction_id": ["index", "id", "interactionid"],
}
_DRUG_COLUMNS = {
    "drugbank_id": ["id", "drugbankid", "drugbank_id"],
    "name": ["name", "drugname", "drug"],
    "target": ["target"],
    "enzyme": ["enzyme"],
    "smile": ["smile", "smiles"],
}


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


def _read(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _pick_mapping(headers: list[str], spec: dict[str, list[str]]) -> dict[str, str]:
    by_key = {_key(h): h for h in headers}
    found: dict[str, str] = {}
    for field, aliases in spec.items():
        for alias in aliases:
            if _key(alias) in by_key:
                found[field] = by_key[_key(alias)]
                break
    return found


def find_csvs(raw_dir: Path) -> tuple[Path | None, Path | None]:
    """Return (interaction_csv, drug_csv) found in ``raw_dir`` by their columns."""
    interactions = drugs = None
    for path in sorted(raw_dir.glob("*.csv")) if raw_dir.is_dir() else []:
        try:
            headers, _ = _read(path)
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
        mapping = _pick_mapping(headers, _INTERACTION_COLUMNS)
        if {"drug_a", "drug_b"} <= mapping.keys():
            interactions = interactions or path
        elif {"name"} <= _pick_mapping(headers, _DRUG_COLUMNS).keys():
            drugs = drugs or path
    return interactions, drugs


def build_database(raw_dir: Path, database_file: Path) -> dict[str, int]:
    interaction_csv, drug_csv = find_csvs(raw_dir)
    if interaction_csv is None:
        raise FileNotFoundError(
            f"No interaction CSV (with two drug-name columns) found in {raw_dir}")

    headers, rows = _read(interaction_csv)
    m = _pick_mapping(headers, _INTERACTION_COLUMNS)

    seen: set[tuple[str, str, str, str]] = set()
    interactions: list[tuple] = []
    self_pairs = 0
    for n, row in enumerate(rows, 1):
        a, b = (row[m["drug_a"]] or "").strip(), (row[m["drug_b"]] or "").strip()
        if not a or not b:
            continue
        if a.casefold() == b.casefold():
            self_pairs += 1
            continue
        a, b = sorted([a, b], key=str.casefold)
        mechanism = (row.get(m.get("mechanism", ""), "") or "").strip()
        action = (row.get(m.get("action", ""), "") or "").strip()
        dedupe = (a.casefold(), b.casefold(), mechanism.casefold(), action.casefold())
        if dedupe in seen:
            continue
        seen.add(dedupe)
        raw_id = row.get(m.get("interaction_id", ""), "") or n
        try:
            interaction_id = int(raw_id)
        except (TypeError, ValueError):
            interaction_id = n
        interactions.append((interaction_id, a, b, mechanism, action))

    drugs: list[tuple] = []
    if drug_csv is not None:
        d_headers, d_rows = _read(drug_csv)
        dm = _pick_mapping(d_headers, _DRUG_COLUMNS)
        used: set[str] = set()
        for row in d_rows:
            name = (row.get(dm["name"], "") or "").strip()
            if not name:
                continue
            drug_id = (row.get(dm.get("drugbank_id", ""), "") or "").strip() or name
            if drug_id in used:
                continue
            used.add(drug_id)
            drugs.append((drug_id, name, row.get(dm.get("target", ""), ""),
                          row.get(dm.get("enzyme", ""), ""), row.get(dm.get("smile", ""), "")))
    else:
        names = {x for _, a, b, *_ in interactions for x in (a, b)}
        drugs = [(name, name, "", "", "") for name in sorted(names, key=str.casefold)]

    database_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = database_file.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    with sqlite3.connect(tmp) as conn:
        conn.executescript("""
            CREATE TABLE drugs (drugbank_id TEXT, name TEXT, target TEXT, enzyme TEXT, smile TEXT);
            CREATE TABLE interactions (interaction_id INTEGER, drug_a TEXT, drug_b TEXT,
                                       mechanism TEXT, action TEXT);
        """)
        conn.executemany("INSERT INTO drugs VALUES (?,?,?,?,?)", drugs)
        conn.executemany("INSERT INTO interactions VALUES (?,?,?,?,?)", interactions)
        conn.executescript("""
            CREATE UNIQUE INDEX idx_drugbank_id ON drugs(drugbank_id);
            CREATE INDEX idx_drug_name ON drugs(name COLLATE NOCASE);
            CREATE INDEX idx_interaction_drug_a ON interactions(drug_a COLLATE NOCASE);
            CREATE INDEX idx_interaction_drug_b ON interactions(drug_b COLLATE NOCASE);
        """)
    tmp.replace(database_file)  # atomic: a half-built file is never used
    return {"drugs": len(drugs), "interactions": len(interactions), "self_pairs_removed": self_pairs}
