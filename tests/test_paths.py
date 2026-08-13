import pytest
from fastapi import HTTPException

from app import paths


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "AUDIO_DIR", tmp_path)
    return tmp_path


def test_plain_name_resolves(root):
    assert paths.resolve_inside_root("CH 1.wav") == root / "CH 1.wav"


def test_trailing_space_name_resolves(root):
    assert paths.resolve_inside_root("Intro .wav").name == "Intro .wav"


@pytest.mark.parametrize("bad", [
    "", ".", "..", ".hidden", ".review-state.json",
    "../escape.wav", "a/b.wav", "a\\b.wav", "sub/../../etc/passwd", "nul\x00.wav",
])
def test_bad_names_rejected(root, bad):
    with pytest.raises(HTTPException) as exc:
        paths.resolve_inside_root(bad)
    assert exc.value.status_code == 400


def test_symlink_out_of_root_rejected(root, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.wav"
    outside.write_bytes(b"x")
    (root / "link.wav").symlink_to(outside)
    with pytest.raises(HTTPException):
        paths.resolve_inside_root("link.wav")
