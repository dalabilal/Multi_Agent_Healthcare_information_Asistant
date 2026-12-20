
import sqlite3
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent

RAW_DIR = PROJECT_ROOT / "data" / "drug_interactions" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "drug_interactions" / "processed"

DRUGS_FILE = RAW_DIR / "drug_information_1258.csv"
INTERACTIONS_FILE = RAW_DIR / "drug_interaction.csv"
DATABASE_FILE = OUTPUT_DIR / "drug_interactions.db"


def build_database():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    drugs = pd.read_csv(DRUGS_FILE)
    interactions = pd.read_csv(INTERACTIONS_FILE)

    # Prepare drug information.
    drugs = drugs.rename(columns={"id": "drugbank_id"})

    drugs = drugs[
        ["drugbank_id", "name", "target", "enzyme", "smile"]
    ].copy()

    drugs["name"] = drugs["name"].str.strip()

    # Prepare interaction records.
    interactions = interactions[
        ["index", "mechanism", "action", "drugA", "drugB"]
    ].copy()

    interactions = interactions.rename(
        columns={
            "index": "interaction_id",
            "drugA": "drug_a",
            "drugB": "drug_b",
        }
    )

    interactions["drug_a"] = interactions["drug_a"].str.strip()
    interactions["drug_b"] = interactions["drug_b"].str.strip()

    # Exclude interactions where a drug is paired with itself.
    self_interactions = (
        interactions["drug_a"].str.casefold()
        == interactions["drug_b"].str.casefold()
    )
    removed_self_interactions = int(self_interactions.sum())
    interactions = interactions.loc[~self_interactions].copy()

    # Normalize pair order so A+B and B+A are treated equally.
    pairs = interactions.apply(
        lambda row: sorted(
            [row["drug_a"], row["drug_b"]],
            key=str.casefold,
        ),
        axis=1,
    )

    interactions["drug_a"] = pairs.str[0]
    interactions["drug_b"] = pairs.str[1]

    # Remove only exact logical duplicates.
    # Different mechanisms/actions for the same pair are preserved.
    interactions["_mechanism_key"] = (
        interactions["mechanism"].fillna("").str.strip().str.casefold()
    )
    interactions["_action_key"] = (
        interactions["action"].fillna("").str.strip().str.casefold()
    )

    interactions = interactions.drop_duplicates(
        subset=[
            "drug_a",
            "drug_b",
            "_mechanism_key",
            "_action_key",
        ]
    ).drop(columns=["_mechanism_key", "_action_key"])

    # Build SQLite database.
    with sqlite3.connect(DATABASE_FILE) as connection:
        drugs.to_sql(
            "drugs",
            connection,
            if_exists="replace",
            index=False,
        )

        interactions.to_sql(
            "interactions",
            connection,
            if_exists="replace",
            index=False,
        )

        connection.execute(
            "CREATE UNIQUE INDEX idx_drugbank_id "
            "ON drugs(drugbank_id)"
        )

        connection.execute(
            "CREATE INDEX idx_drug_name "
            "ON drugs(name COLLATE NOCASE)"
        )

        connection.execute(
            "CREATE INDEX idx_interaction_drug_a "
            "ON interactions(drug_a COLLATE NOCASE)"
        )

        connection.execute(
            "CREATE INDEX idx_interaction_drug_b "
            "ON interactions(drug_b COLLATE NOCASE)"
        )

        connection.commit()

    print("Database created successfully!")
    print(f"Location: {DATABASE_FILE}")
    print(f"Drugs: {len(drugs)}")
    print(f"Interactions: {len(interactions)}")
    print(f"Removed self-interaction rows: {removed_self_interactions}")


if __name__ == "__main__":
    build_database()
