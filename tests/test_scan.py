import wave

from app import scan


def make_wav(path, seconds=1, rate=8000):
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * rate * seconds)


def test_natural_sort_numbers():
    names = ["CH 10", "CH 2", "CH 1"]
    assert sorted(names, key=scan.natural_key) == ["CH 1", "CH 2", "CH 10"]


def test_natural_sort_decimal():
    names = ["CH 11", "CH 10.5", "CH 10", "CH 2"]
    assert sorted(names, key=scan.natural_key) == [
        "CH 2", "CH 10", "CH 10.5", "CH 11"]


def test_natural_sort_case_insensitive():
    assert sorted(["b file", "A file"], key=scan.natural_key) == ["A file", "b file"]


def test_scan_chapters_and_skipped(tmp_path):
    make_wav(tmp_path / "CH 2.wav")
    make_wav(tmp_path / "CH 1.wav")
    (tmp_path / "book.m4b").write_bytes(b"x")
    (tmp_path / "cover.jpg").write_bytes(b"x")
    (tmp_path / ".hidden.wav").write_bytes(b"x")

    result = scan.scan(tmp_path)
    assert [c["filename"] for c in result["chapters"]] == ["CH 1.wav", "CH 2.wav"]
    reasons = {s["filename"]: s["reason"] for s in result["skipped"]}
    assert "m4b" in reasons["book.m4b"]
    assert "cover.jpg" in reasons
    assert result["chapters"][0]["duration"] == 1.0
    assert result["chapters"][0]["status"] == "unreviewed"


def test_scan_trailing_space_names(tmp_path):
    make_wav(tmp_path / "Intro .wav")
    result = scan.scan(tmp_path)
    assert result["chapters"][0]["filename"] == "Intro .wav"
    assert result["chapters"][0]["name"] == "Intro "


def test_scan_note_counts(tmp_path):
    make_wav(tmp_path / "c.wav")
    (tmp_path / "c.notes.md").write_text(
        "# Notes — c\n\n- [x] 1:00: done one\n- [ ] 2:00: open one\n")
    chapter = scan.scan(tmp_path)["chapters"][0]
    assert chapter["note_count"] == 2
    assert chapter["open_count"] == 1


def test_scan_orphans(tmp_path):
    make_wav(tmp_path / "kept.wav")
    (tmp_path / "kept.notes.md").write_text("# Notes — kept\n")
    (tmp_path / "archived.notes.md").write_text("# Notes — archived\n")
    result = scan.scan(tmp_path)
    assert result["orphans"] == ["archived.notes.md"]


def test_scan_untested_format_flag(tmp_path):
    make_wav(tmp_path / "a.wav")
    (tmp_path / "b.mp3").write_bytes(b"x")
    by_name = {c["filename"]: c for c in scan.scan(tmp_path)["chapters"]}
    assert by_name["a.wav"]["untested_format"] is False
    assert by_name["b.mp3"]["untested_format"] is True
    assert by_name["b.mp3"]["duration"] is None


def test_scan_no_ebook(tmp_path):
    make_wav(tmp_path / "a.wav")
    assert scan.scan(tmp_path)["ebook"] is None


def test_scan_claims_first_ebook_banners_extras(tmp_path):
    make_wav(tmp_path / "a.wav")
    (tmp_path / "Book Two.epub").write_bytes(b"x")
    (tmp_path / "Book One.epub").write_bytes(b"x")
    result = scan.scan(tmp_path)
    assert result["ebook"] == "Book One.epub"
    reasons = {s["filename"]: s["reason"] for s in result["skipped"]}
    assert "additional ebook" in reasons["Book Two.epub"]
    # the claimed epub is neither a chapter nor a skipped file
    assert all(c["filename"] != "Book One.epub" for c in result["chapters"])
    assert "Book One.epub" not in reasons
