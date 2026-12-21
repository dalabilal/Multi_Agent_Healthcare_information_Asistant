"""Images produced by analysis runs (X-ray originals, Grad-CAM heatmaps)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from app.config import settings

_RUN_ID = re.compile(r"run_[0-9a-f]{12}")
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,120}")


def run_dir(run_id: str, create: bool = False) -> Path:
    if not _RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid run ID.")
    directory = Path(settings.artifact_dir) / run_id
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    return directory


def resolve_artifact(run_id: str, name: str) -> Path | None:
    """Find a stored artifact; names are validated so paths cannot escape."""
    if not _RUN_ID.fullmatch(run_id) or not _NAME.fullmatch(name) or ".." in name:
        return None
    path = Path(settings.artifact_dir) / run_id / name
    return path if path.is_file() else None


def delete_run_artifacts(run_id: str) -> None:
    if _RUN_ID.fullmatch(run_id):
        shutil.rmtree(Path(settings.artifact_dir) / run_id, ignore_errors=True)
