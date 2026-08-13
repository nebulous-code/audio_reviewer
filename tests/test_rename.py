import json

import pytest

from app import rename, state
from app.scan import notes_path_for


def setup_chapter(tmp_path, name="CH 1.wav", with_notes=True, status=None):
    audio = tmp_path / name
    audio.write_bytes(b"RIFFfake")
    if with_notes:
        notes_path_for(audio).write_text(
            f"# Notes — {audio.stem}\n\n- [ ] 1:00: a note\n")
    if status:
        state.set_status(tmp_path, name, status)
    return audio


def test_rename_moves_everything(tmp_path):
    audio = setup_chapter(tmp_path, status="reviewed")
    new_name = rename.rename_chapter(tmp_path, audio, "CH 01.wav")
    assert new_name == "CH 01.wav"
    assert (tmp_path / "CH 01.wav").exists()
    assert not audio.exists()
    notes_text = (tmp_path / "CH 01.notes.md").read_text()
    assert notes_text.startswith("# Notes — CH 01\n")
    assert "a note" in notes_text
    assert state.get_status(tmp_path, "CH 01.wav") == "reviewed"
    assert state.get_status(tmp_path, "CH 1.wav") == "unreviewed"


def test_rename_without_notes(tmp_path):
    audio = setup_chapter(tmp_path, with_notes=False)
    rename.rename_chapter(tmp_path, audio, "renamed.wav")
    assert (tmp_path / "renamed.wav").exists()
    assert not (tmp_path / "renamed.notes.md").exists()


def test_rename_rejects_bad_names(tmp_path):
    audio = setup_chapter(tmp_path)
    for bad in ["", ".hidden.wav", "a/b.wav", "a\\b.wav", "changed.mp3"]:
        with pytest.raises(rename.RenameError):
            rename.rename_chapter(tmp_path, audio, bad)
    assert audio.exists()  # untouched after every rejection


def test_rename_rejects_collision(tmp_path):
    audio = setup_chapter(tmp_path)
    setup_chapter(tmp_path, name="taken.wav", with_notes=False)
    with pytest.raises(rename.RenameError):
        rename.rename_chapter(tmp_path, audio, "taken.wav")
    assert audio.exists()


def test_rename_rolls_back_on_failure(tmp_path, monkeypatch):
    audio = setup_chapter(tmp_path, status="reviewed")

    def boom(root, old, new):
        raise OSError("induced failure")

    monkeypatch.setattr(rename.state_mod, "rename_key", boom)
    with pytest.raises(OSError):
        rename.rename_chapter(tmp_path, audio, "CH 01.wav")

    # Everything is back under the old name.
    assert audio.exists()
    assert notes_path_for(audio).exists()
    assert notes_path_for(audio).read_text().startswith("# Notes — CH 1\n")
    assert not (tmp_path / "CH 01.wav").exists()
    assert not (tmp_path / "CH 01.notes.md").exists()
    saved = json.loads((tmp_path / ".review-state.json").read_text())
    assert saved == {"CH 1.wav": "reviewed"}
