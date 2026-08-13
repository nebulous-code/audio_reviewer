"""Audio Reviewer server: static frontend, JSON API, range-capable audio."""

import logging
import os
import tempfile
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import notes as notes_mod
from . import rename as rename_mod
from . import scan as scan_mod
from . import state as state_mod
from .paths import AUDIO_DIR, resolve_inside_root

log = logging.getLogger("audio_reviewer")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Audio Reviewer")

MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}


@app.on_event("startup")
def check_mount_writable() -> None:
    """Warn loudly at startup if the mount cannot be written.

    The failure mode this catches is confusing otherwise: audio plays fine
    (reads work) but the first note Send fails (writes do not).
    """
    if not AUDIO_DIR.is_dir():
        log.warning("AUDIO_DIR %s does not exist or is not a directory", AUDIO_DIR)
        return
    try:
        with tempfile.NamedTemporaryFile(dir=AUDIO_DIR, prefix=".write-probe-"):
            pass
        log.info("AUDIO_DIR %s is writable (uid=%s gid=%s)", AUDIO_DIR, os.getuid(), os.getgid())
    except OSError as exc:
        log.warning(
            "AUDIO_DIR %s is NOT writable (uid=%s gid=%s): %s -- "
            "audio will play but saving notes will fail. Check PUID/PGID "
            "against the owner of the host folder.",
            AUDIO_DIR, os.getuid(), os.getgid(), exc,
        )


def _audio_path(name: str) -> Path:
    path = resolve_inside_root(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No such file")
    return path


def _note_payload(nf: notes_mod.NotesFile) -> dict:
    long = any(n.seconds >= 3600 for n in nf.notes)
    return {
        "header": nf.header,
        "notes": [
            {
                "index": i,
                "seconds": n.seconds,
                "timestamp": notes_mod.format_timestamp(n.seconds, long),
                "done": n.done,
                "text": n.text,
            }
            for i, n in enumerate(nf.notes)
        ],
    }


def _expect_note(nf: notes_mod.NotesFile, index: int, expected: dict) -> notes_mod.Note:
    """Find the note a mutation targets; 409 if it is not what the client saw."""
    if not 0 <= index < len(nf.notes):
        raise notes_mod.ConflictError("No note at that index")
    note = nf.notes[index]
    if note.seconds != expected.get("seconds") or note.text != expected.get("text"):
        raise notes_mod.ConflictError("Note changed underneath; refetch")
    return note


@app.get("/api/chapters")
def get_chapters() -> dict:
    return scan_mod.scan(AUDIO_DIR)


@app.get("/api/state")
def get_state() -> dict:
    """Polling endpoint: enough to keep the sidebar and thread fresh."""
    result = scan_mod.scan(AUDIO_DIR)
    entries = {}
    for chapter in result["chapters"]:
        notes_path = scan_mod.notes_path_for(AUDIO_DIR / chapter["filename"])
        try:
            notes_mtime = notes_path.stat().st_mtime
        except FileNotFoundError:
            notes_mtime = None
        entries[chapter["filename"]] = {
            "status": chapter["status"],
            "note_count": chapter["note_count"],
            "open_count": chapter["open_count"],
            "notes_mtime": notes_mtime,
        }
    return {"chapters": entries}


@app.get("/api/audio/{name}")
def get_audio(name: str) -> FileResponse:
    path = _audio_path(name)
    media_type = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    # FileResponse handles Range requests (206); validated with curl against
    # a 170 MB WAV.
    return FileResponse(path, media_type=media_type)


@app.get("/api/ebook/{name}")
def get_ebook(name: str) -> FileResponse:
    path = _audio_path(name)
    if path.suffix.lower() != ".epub":
        raise HTTPException(status_code=400, detail="Not an epub")
    return FileResponse(path, media_type="application/epub+zip")


@app.get("/api/notes/{name}")
def get_notes(name: str) -> dict:
    path = _audio_path(name)
    nf = notes_mod.load(scan_mod.notes_path_for(path), path.stem)
    return _note_payload(nf)


@app.post("/api/notes/{name}")
def add_note(name: str, body: dict = Body(...)) -> dict:
    path = _audio_path(name)
    seconds = body.get("seconds")
    text = (body.get("text") or "").strip()
    if not isinstance(seconds, (int, float)) or seconds < 0:
        raise HTTPException(status_code=400, detail="seconds must be a non-negative number")
    if not text:
        raise HTTPException(status_code=400, detail="Note text is empty")

    def apply(nf: notes_mod.NotesFile) -> None:
        notes_mod.insert_sorted(nf, notes_mod.Note(seconds=int(seconds), done=False, text=text))

    nf = notes_mod.mutate(scan_mod.notes_path_for(path), path.stem, apply)
    return _note_payload(nf)


@app.put("/api/notes/{name}/{index}")
def edit_note(name: str, index: int, body: dict = Body(...)) -> dict:
    path = _audio_path(name)
    expected = body.get("expected") or {}
    changes = body.get("changes") or {}

    def apply(nf: notes_mod.NotesFile) -> None:
        note = _expect_note(nf, index, expected)
        if "done" in changes:
            note.done = bool(changes["done"])
        if "text" in changes:
            text = str(changes["text"]).strip()
            if not text:
                raise notes_mod.ConflictError("Note text is empty")
            note.text = text
        if "seconds" in changes:
            seconds = changes["seconds"]
            if not isinstance(seconds, (int, float)) or seconds < 0:
                raise notes_mod.ConflictError("Bad timestamp")
            nf.notes.remove(note)
            note.seconds = int(seconds)
            notes_mod.insert_sorted(nf, note)

    try:
        nf = notes_mod.mutate(scan_mod.notes_path_for(path), path.stem, apply)
    except notes_mod.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _note_payload(nf)


@app.delete("/api/notes/{name}/{index}")
def delete_note(name: str, index: int, body: dict = Body(...)) -> dict:
    path = _audio_path(name)
    expected = body.get("expected") or {}

    def apply(nf: notes_mod.NotesFile) -> None:
        note = _expect_note(nf, index, expected)
        nf.notes.remove(note)

    try:
        nf = notes_mod.mutate(scan_mod.notes_path_for(path), path.stem, apply)
    except notes_mod.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _note_payload(nf)


@app.put("/api/status/{name}")
def put_status(name: str, body: dict = Body(...)) -> dict:
    path = _audio_path(name)
    status = body.get("status")
    if status not in state_mod.STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {state_mod.STATUSES}")
    state_mod.set_status(AUDIO_DIR, path.name, status)
    return {"filename": path.name, "status": status}


@app.post("/api/rename/{name}")
def post_rename(name: str, body: dict = Body(...)) -> dict:
    path = _audio_path(name)
    new_name = (body.get("newName") or "").strip()
    try:
        result_name = rename_mod.rename_chapter(AUDIO_DIR, path, new_name)
    except rename_mod.RenameError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"filename": result_name, **scan_mod.scan(AUDIO_DIR)}


static_dir = Path(__file__).parent / "static"
app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
