"""Where uploaded documents live on disk (``STORAGE_DIR``, by default data/uploads).

New uploads record their path relative to the storage folder, so a backup restored on
another Mac (or another user folder) still finds every file. Older records hold absolute
paths: those still work, and when the absolute path is gone the file is looked up at the
same place inside the current storage folder.
"""
from __future__ import annotations

from pathlib import Path

from .config import get_settings


def resolve(storage_path: str, root: Path | None = None) -> Path:
    root = root or get_settings().storage_dir
    path = Path(storage_path)
    if not path.is_absolute():
        return root / path
    if path.exists():
        return path
    return root / path.parent.name / path.name


def record(path: Path) -> str:
    """The value to store for a file saved under the storage folder."""
    root = get_settings().storage_dir
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)
