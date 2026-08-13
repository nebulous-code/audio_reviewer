"""Directory scan: chapters in natural sort order, skipped files, orphans."""

import re
import wave
from pathlib import Path

from . import notes as notes_mod
from . import state as state_mod

AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus"}
REFUSED_EXTS = {".m4b"}
EBOOK_EXT = ".epub"
NOTES_SUFFIX = ".notes.md"

# A number with an optional single decimal part counts as one token, so
# "CH 10.5" sorts between "CH 10" and "CH 11".
_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


def natural_key(stem: str):
    parts = _NUM_RE.split(stem)
    key = []
    for i, part in enumerate(parts):
        if i % 2:  # odd indices are the number captures
            key.append((1, float(part), ""))
        elif part:
            key.append((0, 0.0, part.lower()))
    return key


def wav_duration(path: Path) -> "float | None":
    try:
        with wave.open(str(path)) as w:
            rate = w.getframerate()
            return w.getnframes() / rate if rate else None
    except (wave.Error, OSError, EOFError):
        return None


def notes_path_for(audio_path: Path) -> Path:
    return audio_path.with_name(audio_path.stem + NOTES_SUFFIX)


def note_counts(notes_path: Path) -> "tuple[int, int]":
    """(total, open) for a notes file; (0, 0) if it does not exist."""
    try:
        text = notes_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return 0, 0
    parsed = notes_mod.parse(text)
    total = len(parsed.notes)
    open_count = sum(1 for n in parsed.notes if not n.done)
    return total, open_count


def scan(root: Path) -> dict:
    chapters = []
    skipped = []
    ebooks = []
    audio_stems = set()

    entries = [p for p in root.iterdir() if p.is_file() and not p.name.startswith(".")]
    statuses = state_mod.load(root)

    for path in entries:
        ext = path.suffix.lower()
        if path.name.endswith(NOTES_SUFFIX):
            continue  # sidecars are paired below
        if ext == EBOOK_EXT:
            ebooks.append(path.name)
            continue
        if ext in REFUSED_EXTS:
            skipped.append({"filename": path.name, "reason": "m4b is not supported; embedded chapters would be ignored"})
            continue
        if ext not in AUDIO_EXTS:
            skipped.append({"filename": path.name, "reason": "not a recognized audio format"})
            continue

        audio_stems.add(path.stem)
        duration = wav_duration(path) if ext == ".wav" else None
        total, open_count = note_counts(notes_path_for(path))
        status = statuses.get(path.name)
        chapters.append({
            "filename": path.name,
            "name": path.stem,
            "size": path.stat().st_size,
            "duration": duration,
            "untested_format": ext != ".wav",
            "note_count": total,
            "open_count": open_count,
            "status": status if status in state_mod.STATUSES else state_mod.DEFAULT_STATUS,
        })

    orphans = sorted(
        p.name for p in entries
        if p.name.endswith(NOTES_SUFFIX) and p.name[: -len(NOTES_SUFFIX)] not in audio_stems
    )

    # One book at a time: the natural-sort first epub is the book text; any
    # extras are surfaced in the banner rather than silently ignored.
    ebooks.sort(key=lambda n: natural_key(Path(n).stem))
    for extra in ebooks[1:]:
        skipped.append({"filename": extra, "reason": "additional ebook; only the first is used"})

    chapters.sort(key=lambda c: natural_key(c["name"]))
    return {
        "chapters": chapters,
        "skipped": sorted(skipped, key=lambda s: s["filename"]),
        "orphans": orphans,
        "ebook": ebooks[0] if ebooks else None,
    }
