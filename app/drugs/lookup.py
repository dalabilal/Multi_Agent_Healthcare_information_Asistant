import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_FILE = Path(__file__).parent / "drug_data.json"


@lru_cache(maxsize=1)
def _load_data() -> dict[str, Any]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def normalize_drug(text: str) -> dict[str, Any] | None:
    """Match free text (brand name, generic name, with dose) to a known drug."""
    words = " ".join(re.findall(r"[a-z]+", text.lower()))

    for drug in _load_data()["drugs"]:
        for name in [drug["name"], *drug["aliases"]]:
            if re.search(rf"\b{re.escape(name)}\b", words):
                return drug

    return None


def find_interaction(drug_a: str, drug_b: str) -> dict[str, Any] | None:
    """Return the dataset record for a pair of drug names, in either order."""
    pair = {drug_a, drug_b}

    for interaction in _load_data()["interactions"]:
        if {interaction["drug_a"], interaction["drug_b"]} == pair:
            return interaction

    return None
