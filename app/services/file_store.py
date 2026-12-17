import re
import uuid
from pathlib import Path

from app.config import settings

_FILE_ID = re.compile(r"[0-9a-f]{32}")


def save_upload(content: bytes, suffix: str) -> str:
    """Store an uploaded file and return its ID (never its path)."""
    directory = Path(settings.upload_dir)
    directory.mkdir(parents=True, exist_ok=True)

    file_id = uuid.uuid4().hex
    (directory / f"{file_id}{suffix}").write_bytes(content)
    return file_id


def resolve_upload(file_id: str, allowed_suffixes: set[str]) -> Path | None:
    """Find the stored file for an ID, or None if it does not exist."""
    if not _FILE_ID.fullmatch(file_id):
        return None

    for path in Path(settings.upload_dir).glob(f"{file_id}.*"):
        if path.suffix.lower() in allowed_suffixes:
            return path

    return None
