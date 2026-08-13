"""Rename a chapter: audio file, notes sidecar, sidecar header, state key.

One operation; completed steps are rolled back on failure so the audio and
its notes can never end up under different names.
"""

import re
from pathlib import Path

from . import notes as notes_mod
from . import state as state_mod
from .scan import notes_path_for


class RenameError(Exception):
    pass


def validate_new_name(old_path: Path, new_name: str) -> Path:
    if not new_name or new_name != new_name.strip("\x00"):
        raise RenameError("Name must not be empty")
    if "/" in new_name or "\\" in new_name:
        raise RenameError("Name must not contain path separators")
    if new_name.startswith("."):
        raise RenameError("Name must not start with a dot")
    new_path = old_path.with_name(new_name)
    if new_path.suffix.lower() != old_path.suffix.lower():
        raise RenameError(f"Name must keep the {old_path.suffix} extension")
    if new_path.exists():
        raise RenameError("A file with that name already exists")
    return new_path


def rename_chapter(root: Path, old_path: Path, new_name: str) -> str:
    """Rename atomically-enough: roll back completed steps on any failure.

    Returns the new filename.
    """
    new_path = validate_new_name(old_path, new_name)
    old_notes = notes_path_for(old_path)
    new_notes = notes_path_for(new_path)
    if new_notes.exists():
        raise RenameError("A notes file with that name already exists")

    done: list = []  # (undo_fn) in completion order
    try:
        old_path.rename(new_path)
        done.append(lambda: new_path.rename(old_path))

        if old_notes.exists():
            old_notes.rename(new_notes)
            done.append(lambda: new_notes.rename(old_notes))

            # Rewrite the "# Notes — <name>" header line to the new name.
            text = new_notes.read_text(encoding="utf-8")
            new_text, n = re.subn(
                rf"^# Notes — {re.escape(old_path.stem)}\s*$",
                f"# Notes — {new_path.stem}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
            if n:
                notes_mod._atomic_write(new_notes, new_text)
                done.append(lambda: notes_mod._atomic_write(new_notes, text))

        state_mod.rename_key(root, old_path.name, new_path.name)
        done.append(lambda: state_mod.rename_key(root, new_path.name, old_path.name))
    except BaseException:
        for undo in reversed(done):
            try:
                undo()
            except OSError:
                pass  # best-effort rollback; the original error matters more
        raise

    return new_path.name
