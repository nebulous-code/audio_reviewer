import threading

import pytest

from app import notes


SAMPLE = """# Notes — CH 1

- [x] 1:24: Mispronounced "Aeryn" — it should be AIR-in, not AY-rin.
- [ ] 5:47: Big breath right before "the door opened". Easy trim.
- [ ] 10:57: This paragraph reads flatter than the one before it.
  Worth another take if you have the energy, but not a blocker.
"""


def test_parse_sample():
    nf = notes.parse(SAMPLE)
    assert nf.header == '# Notes — CH 1\n\n'
    assert [n.seconds for n in nf.notes] == [84, 347, 657]
    assert [n.done for n in nf.notes] == [True, False, False]
    assert nf.notes[2].text == (
        "This paragraph reads flatter than the one before it.\n"
        "Worth another take if you have the energy, but not a blocker."
    )


def test_roundtrip_is_stable():
    once = notes.serialize(notes.parse(SAMPLE))
    twice = notes.serialize(notes.parse(once))
    assert once == twice
    assert once == SAMPLE  # sample is already canonical


def test_tolerant_timestamp_separators():
    for sep in [":", " -", " —", ""]:
        nf = notes.parse(f"- [ ] 2:03{sep} fix this")
        assert nf.notes[0].seconds == 123
        assert nf.notes[0].text == "fix this"


def test_hms_and_ms_forms():
    nf = notes.parse("- [ ] 1:02:03: long file\n- [ ] 4:05: short")
    assert nf.notes[0].seconds == 3723
    assert nf.notes[1].seconds == 245


def test_hour_file_serializes_all_long():
    nf = notes.parse("- [ ] 2:03: early\n- [ ] 1:02:03: late")
    out = notes.serialize(nf)
    assert "0:02:03: early" in out
    assert "1:02:03: late" in out


def test_unparseable_lines_are_preserved():
    text = "# Header line\nfree text above notes\n\n- [ ] 1:00: a note\nstray unindented line\n"
    nf = notes.parse(text)
    assert "free text above notes" in nf.header
    assert "stray unindented line" in nf.notes[0].text
    assert "stray unindented line" in notes.serialize(nf)


def test_insert_sorted_out_of_order():
    nf = notes.NotesFile(header="")
    for sec in [60, 600, 300]:
        notes.insert_sorted(nf, notes.Note(seconds=sec, done=False, text=f"at {sec}"))
    assert [n.seconds for n in nf.notes] == [60, 300, 600]


def test_insert_sorted_tie_goes_after():
    nf = notes.NotesFile(header="")
    notes.insert_sorted(nf, notes.Note(seconds=60, done=False, text="first"))
    notes.insert_sorted(nf, notes.Note(seconds=60, done=False, text="second"))
    assert [n.text for n in nf.notes] == ["first", "second"]


def test_mutate_creates_file_with_header(tmp_path):
    path = tmp_path / "CH 1.notes.md"
    notes.mutate(path, "CH 1", lambda nf: notes.insert_sorted(
        nf, notes.Note(seconds=90, done=False, text="hello")))
    content = path.read_text()
    assert content.startswith("# Notes — CH 1\n\n")
    assert "- [ ] 1:30: hello" in content


def test_mutate_checkoff_preserves_position(tmp_path):
    path = tmp_path / "c.notes.md"
    path.write_text(SAMPLE)

    def checkoff(nf):
        nf.notes[1].done = True

    notes.mutate(path, "c", checkoff)
    lines = path.read_text().splitlines()
    assert lines[2].startswith("- [x] 1:24")
    assert lines[3].startswith("- [x] 5:47")


def test_mutate_survives_outside_edit(tmp_path):
    """If the file changes between read and write, mutate re-applies."""
    path = tmp_path / "c.notes.md"
    path.write_text(SAMPLE)
    calls = {"n": 0}

    def racy(nf):
        calls["n"] += 1
        if calls["n"] == 1:
            # Simulate an outside editor writing between our read and write.
            path.write_text(SAMPLE + "- [ ] 15:00: outside note\n")
        notes.insert_sorted(nf, notes.Note(seconds=120, done=False, text="mine"))

    notes.mutate(path, "c", racy)
    content = path.read_text()
    assert "outside note" in content
    assert "2:00: mine" in content
    assert calls["n"] == 2


def test_mutate_concurrent_inserts(tmp_path):
    path = tmp_path / "c.notes.md"
    threads = [
        threading.Thread(target=notes.mutate, args=(
            path, "c", (lambda s: lambda nf: notes.insert_sorted(
                nf, notes.Note(seconds=s, done=False, text=f"n{s}")))(sec)))
        for sec in range(10, 0, -1)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    parsed = notes.parse(path.read_text())
    assert [n.seconds for n in parsed.notes] == list(range(1, 11))


def test_format_timestamp():
    assert notes.format_timestamp(84) == "1:24"
    assert notes.format_timestamp(657) == "10:57"
    assert notes.format_timestamp(3723) == "1:02:03"
    assert notes.format_timestamp(84, long=True) == "0:01:24"


def test_parse_timestamp_str():
    assert notes.parse_timestamp_str("1:24") == 84
    assert notes.parse_timestamp_str("1:02:03") == 3723
    assert notes.parse_timestamp_str("garbage") is None
