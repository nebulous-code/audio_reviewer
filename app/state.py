"""Review status shared state: .review-state.json at the mount root.

Keyed by audio filename. Entries for files no longer present are kept, so a
file moved out and back does not lose its status.
"""

import json
import threading
from pathlib import Path

from .notes import _atomic_write

STATUSES = ("unreviewed", "reviewed", "approved")
DEFAULT_STATUS = "unreviewed"

_lock = threading.Lock()


def _state_path(root: Path) -> Path:
    return root / ".review-state.json"


def load(root: Path) -> dict:
    try:
        data = json.loads(_state_path(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def get_status(root: Path, filename: str) -> str:
    status = load(root).get(filename)
    return status if status in STATUSES else DEFAULT_STATUS


def set_status(root: Path, filename: str, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status: {status}")
    with _lock:
        data = load(root)
        data[filename] = status
        _atomic_write(_state_path(root), json.dumps(data, indent=2) + "\n")


def rename_key(root: Path, old: str, new: str) -> None:
    """Move a status entry to a new filename key (used by rename)."""
    with _lock:
        data = load(root)
        if old in data:
            data[new] = data.pop(old)
            _atomic_write(_state_path(root), json.dumps(data, indent=2) + "\n")
