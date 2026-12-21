"""Create a consistent backup of the SQLite database and, optionally, uploads.

    python -m scripts.backup_database [--output-dir backups] [--include-files]

Uses SQLite's online backup API, so it is safe while the API is running.
Restore by stopping the API and copying the backup over the database file.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.database.migrations import backup_database


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="backups")
    parser.add_argument("--include-files", action="store_true",
                        help="also archive uploaded files and analysis images")
    args = parser.parse_args(argv)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    source = Path(settings.database_path)
    produced = backup_database(source, "manual")
    if produced is None:
        print(f"Nothing to back up: {source} does not exist or is empty.", file=sys.stderr)
        return 1
    target = out / f"{source.stem}-{stamp}.db"
    shutil.move(str(produced), target)
    print(f"Database backup: {target}")

    if args.include_files:
        for label, directory in (("uploads", settings.upload_dir), ("artifacts", settings.artifact_dir)):
            if Path(directory).is_dir():
                archive = shutil.make_archive(str(out / f"{label}-{stamp}"), "gztar", directory)
                print(f"{label.title()} archive: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
