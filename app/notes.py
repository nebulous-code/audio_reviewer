"""Notes file parsing, serialization, and safe mutation.

The markdown file is the single source of truth. Parsing is tolerant
(several timestamp forms, stray lines preserved); writing is canonical
(one checklist line per note, sorted by timestamp, stable for ties).
"""

import os
import re
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

# "- [ ] 5:47: text" / "- [x] 1:05:47 — text". The optional third time part
# only matches digits, so "5:47: Big breath" parses as MM:SS + separator.
NOTE_RE = re.compile(
    r"^- \[(?P<done> |x|X)\] "
    r"(?P<a>\d{1,2}):(?P<b>\d{2})(?::(?P<c>\d{2}))?"
    r"\s*[:\-—]?\s?"
    r"(?P<text>.*)$"
)

TS_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


class ConflictError(Exception):
    """Raised when a mutation's expectation about current content fails."""


@dataclass
class Note:
    seconds: int
    done: bool
    text: str  # may be multiline; continuation lines joined with \n


@dataclass
class NotesFile:
    header: str  # preserved verbatim, including trailing newlines
    notes: list = field(default_factory=list)


def parse_timestamp(a: str, b: str, c: "str | None") -> int:
    if c is not None:
        return int(a) * 3600 + int(b) * 60 + int(c)
    return int(a) * 60 + int(b)


def parse_timestamp_str(ts: str) -> "int | None":
    m = TS_RE.match(ts.strip())
    if not m:
        return None
    return parse_timestamp(m.group(1), m.group(2), m.group(3))


def format_timestamp(seconds: int, long: bool = False) -> str:
    seconds = int(seconds)
    if long or seconds >= 3600:
        return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


def parse(text: str) -> NotesFile:
    """Split a notes file into a verbatim header and a list of notes.

    Everything before the first checklist line is the header. Lines after a
    note that do not start a new note become continuation lines of that note,
    so nothing is ever dropped.
    """
    header_lines: list = []
    notes: list = []
    current: "Note | None" = None

    for line in text.splitlines():
        m = NOTE_RE.match(line)
        if m:
            current = Note(
                seconds=parse_timestamp(m.group("a"), m.group("b"), m.group("c")),
                done=m.group("done").lower() == "x",
                text=m.group("text").strip(),
            )
            notes.append(current)
        elif current is not None:
            current.text += "\n" + line.strip()
        else:
            header_lines.append(line)

    for note in notes:
        note.text = note.text.strip()

    header = "\n".join(header_lines)
    if header:
        header += "\n"
    return NotesFile(header=header, notes=notes)


def serialize(nf: NotesFile) -> str:
    """Render canonical form: sorted checklist, one file-wide timestamp format."""
    long = any(n.seconds >= 3600 for n in nf.notes)
    out = [nf.header] if nf.header else []
    for note in nf.notes:
        box = "x" if note.done else " "
        lines = note.text.split("\n")
        out.append(f"- [{box}] {format_timestamp(note.seconds, long)}: {lines[0]}\n")
        for cont in lines[1:]:
            if cont:
                out.append(f"  {cont}\n")
    return "".join(out)


def insert_sorted(nf: NotesFile, note: Note) -> int:
    """Insert keeping timestamp order; a tie goes after existing notes at
    the same second. Returns the index the note landed at."""
    idx = len(nf.notes)
    for i, existing in enumerate(nf.notes):
        if existing.seconds > note.seconds:
            idx = i
            break
    nf.notes.insert(idx, note)
    return idx


def default_header(chapter_name: str) -> str:
    return f"# Notes — {chapter_name}\n\n"


# -- safe file mutation -------------------------------------------------------

_locks: "defaultdict[str, threading.Lock]" = defaultdict(threading.Lock)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _atomic_write(path: Path, content: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def load(path: Path, chapter_name: str) -> NotesFile:
    text = _read(path)
    if not text:
        return NotesFile(header=default_header(chapter_name))
    return parse(text)


def mutate(path: Path, chapter_name: str, fn) -> NotesFile:
    """Read-modify-write under a per-path lock with a content re-check.

    `fn(NotesFile)` mutates in place and may raise ConflictError. If the
    file changed on disk between read and write (an outside editor), the
    read and mutation are re-applied against the fresh content. Content
    comparison rather than mtime: it cannot miss a write that lands within
    filesystem timestamp granularity.
    """
    with _locks[str(path)]:
        for _ in range(5):
            text = _read(path)
            nf = parse(text) if text else NotesFile(header=default_header(chapter_name))
            fn(nf)
            if _read(path) != text:
                continue  # file changed underneath us; re-read and re-apply
            _atomic_write(path, serialize(nf))
            return nf
        raise ConflictError("File kept changing during write")
