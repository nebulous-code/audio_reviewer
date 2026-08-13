"""Path validation: every filename from a request goes through here.

The mount root is the only place the app may read or write. A name that
resolves outside it (via ../, absolute paths, or symlink tricks) is a 400.
"""

import os
from pathlib import Path

from fastapi import HTTPException

AUDIO_DIR = Path(os.environ.get("AUDIO_DIR", "/audio"))


def resolve_inside_root(name: str) -> Path:
    """Resolve a request-supplied filename to a path inside the mount root.

    Raises HTTPException(400) if the result escapes the root. Does not
    require the file to exist -- callers decide whether absence is a 404.
    """
    if not name or name.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    if "/" in name or "\\" in name or "\x00" in name:
        raise HTTPException(status_code=400, detail="Invalid filename")

    root = AUDIO_DIR.resolve()
    candidate = (root / name).resolve()
    # The file itself may be a symlink; what matters is that the path we
    # operate on stays under the root once resolved.
    if candidate.parent != root:
        raise HTTPException(status_code=400, detail="Path escapes audio directory")
    return root / name
