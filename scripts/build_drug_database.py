
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.drugs.dataset_builder import build_database  # noqa: E402
from app.drugs.lookup import DATABASE_FILE, PROJECT_ROOT  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "drug_interactions" / "raw"

if __name__ == "__main__":
    stats = build_database(RAW_DIR, DATABASE_FILE)
    print(f"Database created: {DATABASE_FILE}")
    print(", ".join(f"{k}: {v}" for k, v in stats.items()))
