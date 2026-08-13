# Audio Reviewer — Design Plan

A small self-hosted web app for reviewing narrated audiobook chapters and leaving timestamped notes back to the narrator. Runs in a single Docker container, reads and writes a shared audio directory mounted from the host, and stores notes as plain markdown checklists that live next to the audio.

Both people use the same app. The reviewer listens and leaves notes; the narrator works through the same notes in the same interface, checks them off as they fix them, and can add notes of their own. There is no separate reviewer and narrator mode.

## The actual content

The target directory at design time:

| File | Duration | Size |
|---|---|---|
| Intro .wav | 0:53 | 9 MB |
| Part 1.wav | 0:02 | 1 MB |
| Part 2 .wav | 0:02 | 1 MB |
| Part 3 .wav | 0:02 | 1 MB |
| CH01.wav | 11:14 | 119 MB |
| CH01 Edited.wav | 11:16 | 120 MB |
| CH02.wav | 16:02 | 170 MB |
| CH02 Edited.wav | 16:04 | 170 MB |
| Outro.wav | 0:37 | 7 MB |

Every file is 44.1 kHz, 16-bit stereo PCM — 1411 kbps, CD quality. Chapters run 11 to 16 minutes. The directory is flat, with no subdirectories, and it is not under version control.

The working pattern this app is built around: the narrator records a chapter, the reviewer listens and leaves notes, the narrator produces a second edited file from those notes, and the raw take usually gets moved off to an archive folder. Filenames are the narrator's and are not guaranteed to be consistent — "Edited" today could be "Edit" or "Updated" next time — so nothing in this design parses meaning out of a filename. Ordering and naming get fixed by renaming files, from inside the app.

## Goals

- Play the WAV files in the shared directory, one chapter at a time, with the chapter list always visible.
- Take notes in a message-style composer where the note's timestamp is the playback position at the moment of writing.
- Write those notes to a markdown checklist beside the audio, always kept sorted by audio timestamp regardless of the order the notes were written in.
- Let notes be checked off as they are handled, from inside the app, persisting as `- [x]` in the file.
- Make each note's timestamp clickable, so reading a note and hearing the spot it refers to is one action.
- Skip backward and forward by 10 and 30 seconds as the primary navigation, with playback speed presets for faster passes.
- Track a per-chapter review status: Unreviewed, Reviewed, Approved.
- Rename chapter files from inside the app, so inconsistent exports can be corrected into a sensible order without leaving the browser.
- Require no setup beyond editing a volume path in `docker-compose.yml`.

## Non-goals for the first version

- No accounts and no login. This is a LAN app on a trusted network.
- No transcription, waveform rendering, or audio processing.
- No database. The filesystem is the only durable state.
- No mobile-first layout. Three panels over a transport bar is the target; it should survive a tablet, but phone layout is not a requirement.
- No modification, moving, or deletion of audio content. The app renames audio files on request, but never alters their bytes, never moves them between folders, and never deletes them. Archiving finished takes stays a manual job in a file manager.
- No support for chapters embedded inside a single long file. One audio file is one chapter.
- No inference from filenames. The app does not detect takes, pair a raw file with its edit, or strip suffixes.

## Architecture

A single container running one process: a Python web server serving the static frontend, a small JSON API, and the audio bytes.

**Backend — Python 3.12 with FastAPI on uvicorn.** The server is a few hundred lines: directory scan, range-capable audio serving, and markdown read/parse/write. Python fits because the interesting logic is text munging, and because WAV duration comes free from the standard library.

**Frontend — plain HTML, CSS, and JavaScript with no build step.** One `index.html`, one `app.js`, one `styles.css`, served as static files, driving a native `<audio>` element. A framework and an npm build stage inside the image would cost more than they return here, and this way a frontend change is a browser refresh rather than a rebuild.

**No database, and no third-party audio library.** Chapter durations come from the stdlib `wave` module, which reads the header of a PCM WAV directly. `mutagen` is worth adding only if non-WAV files ever actually appear; for the real content it would be a dependency doing nothing the standard library does not already do.

### Why range requests matter

Seeking in an HTML `<audio>` element requires the server to answer `Range` requests and advertise `Accept-Ranges: bytes`. Without it, the 10 and 30 second skip buttons stall or silently refuse to move, which breaks the single most important feature in the app. Starlette's `FileResponse` handles ranges in current versions, but that needs confirming against the pinned version during implementation, with a hand-rolled range handler as the fallback. This is the first thing to test end to end, before any UI work, and it must be tested against a real 170 MB chapter rather than a short clip.

## Directory and file layout

The container mounts the audiobook directory read-write at `/audio`. Read-write is required, because notes are written back into the same folder.

```
/audio/                          (host: your audiobook folder)
  CH 1.wav
  CH 1.notes.md
  CH 2.wav
  CH 2.notes.md
  ...
  .review-state.json
```

The mount root is the book. There is no book picker and no subdirectory scan — one book at a time, which matches how the folder is actually used.

Each audio file gets a sidecar notes file named `<audio basename>.notes.md`. One file per chapter means the narrator opens exactly the chapter they are re-recording, the file stays short enough to read top to bottom, and two chapters can never collide on a write. Notes files are created lazily, so a chapter with no notes has no file.

Filenames are used verbatim as chapter names, minus the extension, including any trailing spaces. Path parameters are URL-encoded and compared after resolution, so spaces, trailing spaces, and unicode in filenames are handled rather than worked around.

### Ordering

Chapters are ordered by a natural sort of the filename with the extension stripped, treating digit runs as numbers so `CH 9` precedes `CH 10` without needing leading zeros. Decimals count as one number, so `CH 10.5` lands between 10 and 11 rather than before both.

The app imposes no naming convention and offers no reordering UI beyond rename. The filename is the order; rename is how you change it.

### Rescanning

The chapter list re-sorts itself without being asked. An in-app rename returns the full re-sorted list, so the sidebar is correct the moment the rename commits, and the poll described under review status picks up files added, removed, or renamed outside the app within a few seconds.

A **Rescan** button in the sidebar header forces that refresh immediately, for when a file has just landed and you would rather not wait for the next poll. It re-runs the directory scan and nothing else — no state is rebuilt and no file is touched — so it is always safe to press.

### Takes

The folder can hold both a raw take and the narrator's edit of the same chapter. The app treats every audio file as an independent chapter with its own notes file and its own status, and does no pairing — a file named `CH01 Edited.wav` is simply a chapter called `CH01 Edited`, with no relationship to `CH01` that the app knows or cares about. This is deliberate. Detecting takes would mean guessing at suffix conventions that are not stable, and guessing wrong is worse than not guessing.

The practical consequence is that **notes do not carry across takes**. Notes on the raw file stay on the raw file, and when the edited file appears it starts clean, as Unreviewed, ready for a second pass. Since the raw take is usually archived out of the folder once it has been edited, the two rarely coexist for long.

Because "Edited" is a fact the filename already carries, it is not a review status. See below.

### Files the app does not play

WAV is the supported format: it is what exists, it seeks precisely because constant bitrate makes byte offset a linear function of time, and the standard library reads its duration. The app also accepts `.mp3`, `.m4a`, `.flac`, `.ogg`, and `.opus`, because range serving and `<audio>` playback are format-agnostic and refusing them would be work rather than savings. Those files play, but appear with an "untested format" badge and no duration, and the app makes no promise about seek accuracy on them. `.m4b` is refused outright with a clear message rather than loaded as a single flat chapter with its embedded markers silently ignored.

Files with any other extension are skipped, and a dismissible banner names them so a file never goes missing without explanation.

**Orphaned notes.** Archiving is done by hand, so when a raw take is moved out of the folder its `.notes.md` sidecar is easy to leave behind, sitting there with no audio to attach to. The app lists orphans in the same banner, naming each one. That listing is the safety net for manual archiving: it is how you find out you moved the audio and forgot its notes, which is otherwise silent.

## Notes file format

The markdown file is the single source of truth. There is no JSON shadow copy — what the app reads is what is in the file, so an edit made outside the app is picked up rather than overwritten.

```markdown
# Notes — CH 1

- [x] 1:24: Mispronounced "Aeryn" — it should be AIR-in, not AY-rin.
- [ ] 5:47: Big breath right before "the door opened". Easy trim.
- [ ] 10:57: This paragraph reads flatter than the one before it.
  Worth another take if you have the energy, but not a blocker.
```

A line matching `- [ ]` or `- [x]` followed by a timestamp opens a note. Indented lines below it continue that note's body, which is standard markdown list continuation and keeps long notes readable in any editor. Everything above the first checklist item is preserved as a header block and written back untouched, so a standing comment at the top of a file survives.

Notes carry no author and no real-world date. Two people who know each other's writing can tell their own notes apart, and a checklist reads better at one line per note.

Parsing is tolerant and writing is canonical. The parser accepts `H:MM:SS`, `MM:SS`, or `M:SS`, and accepts `:`, `-`, or an em dash as the separator after the timestamp. The writer always emits one form. Timestamps are written as `MM:SS` unless some note in that file is at or past an hour, in which case the whole file is written as `H:MM:SS` so a single file is never internally inconsistent. At 11 to 16 minutes a chapter, these files will be `MM:SS` throughout.

Anything that fails to parse is preserved in place rather than dropped.

**Sorted insert.** On send, the server reads the file, parses it, inserts the new note at the position its timestamp dictates, and rewrites the whole file. A note at 1:00, then 10:00, then 5:00 lands on disk in 1 / 5 / 10 order. Notes at an identical timestamp keep insertion order — the sort is stable, and a new note goes after existing notes at the same second.

**Checking off** rewrites that one line's `[ ]` to `[x]` and leaves position untouched. Checked notes stay in place, greyed in the thread rather than hidden or moved, so the file stays in timestamp order and what is already handled stays visible in the region the narrator is working on.

**Write safety.** Every write is a read-modify-write against current file contents, serialized behind a per-path lock, and committed by writing a temporary file in the same directory and then `os.replace`-ing it over the target, so a crash mid-write cannot truncate a notes file. Before rewriting, the server re-checks the file contents; if the file changed underneath, it re-reads and re-applies rather than clobbering.

**Concurrent edits.** Notes are addressed by position, and a sorted insert renumbers positions, so an edit or delete sends the note's expected current content alongside its index. If the content at that index no longer matches, the server returns a conflict and the client refetches instead of modifying the wrong note. This matters because two browsers can have the same chapter open.

## Review status

Each chapter carries one of three statuses:

- **Unreviewed** — the reviewer has not listened to it yet. The default for any file with no recorded status, which means a newly exported file appears as Unreviewed with no action needed.
- **Reviewed** — the reviewer has listened and left notes. The narrator's turn.
- **Approved** — it is done.

There is deliberately no "Edited" status. When the narrator produces an edited file it lands in the folder as a new, Unreviewed chapter, which is exactly the signal that status would have carried — and unlike a status, it cannot get out of sync with what is actually on disk. From Unreviewed the reviewer either does a second pass and leaves notes, or listens once and toggles straight to Approved.

Status is set from a compact pill on each sidebar row, which opens the three-option menu on click, and from a control in the now-playing panel for the current chapter. Grey, amber, and green distinguish the three at a glance, so the sidebar answers "what is left" without reading.

Status lives in `.review-state.json` at the mount root, keyed by filename, dot-prefixed so it stays out of the way in a file browser. It is shared state, deliberately — it is how the two people hand work back and forth. Resume position and speed preference are **not** stored there; those are per-listener, so they stay in each browser's `localStorage`, keyed by filename. Entries for files no longer in the folder are kept rather than pruned, so temporarily moving a file out and back does not lose its status.

Because status is shared and the sidebar should not go stale while the other person is working, the client polls a single lightweight endpoint every few seconds for per-chapter note counts, open counts, status, and notes-file mtimes, and refreshes only what changed. Polling is enough at this scale; websockets would be machinery for a two-person app.

## Renaming

The narrator's exports are not consistently named, and the filename is what determines both display name and order, so renaming has to be a first-class action rather than a shell chore.

Clicking a chapter's name in the sidebar turns it into an inline text field. Enter commits, Escape cancels. The server performs the rename as one operation covering everything keyed to that name:

1. Rename the audio file.
2. Rename its `.notes.md` sidecar, if one exists.
3. Rewrite the `# Notes — <name>` header line inside that sidecar to match.
4. Move the entry in `.review-state.json` to the new key.

If any step fails, the completed steps are rolled back, so a rename never leaves the audio and its notes under different names. The client migrates its own `localStorage` resume key on success, and if the renamed chapter is the one currently playing, it swaps the audio source and restores the playback position rather than resetting to zero.

Validation: the new name must be non-empty, must keep the same extension, must contain no path separators, must not begin with a dot, and must not collide with an existing file. Rename is the only operation in the app that touches an audio file, and it changes only the name.

Renaming several files in a row is the expected case, so committing a rename leaves the list focused and re-sorted, ready for the next one, rather than resetting the sidebar or interrupting playback.

## Layout

Three columns above a full-width transport bar.

```
+---------------------------------------------------------------------------+
|  Audio Reviewer                                             [ settings ]   |
+-------------------+---------------------------------------+---------------+
| CHAPTERS  [scan]  | CH 1                                   | NOTES         |
|                   | 11:16  ·  4 notes  ·  3 open          | 3 open of 4   |
| CH 0 Intro        |                                       |               |
|  0:53   Approved  | +-----------------------------------+ | [x] 1:24      |
|>CH 1              | |  |  |       |          |          | | Mispronounced |
|  11:16  Reviewed  | +-----------------------------------+ | "Aeryn" ...   |
| CH 2              |   note markers — click one to seek    |               |
|  16:04  Unrev.    |                                       | [ ] 5:47      |
| CH 10.5           | Status: [ Reviewed              v ]   | Big breath... |
|  0:02   Unrev.    |                                       |               |
| Outro             |                                       | [ ] 10:57     |
|  0:37   Unrev.    |                                       | Reads flat... |
|                   |                                       +---------------+
|                   |                                       | [ 3:42 ] (o)  |
|                   |                                       | Type a note.. |
|                   |                                       |        [Send] |
+-------------------+---------------------------------------+---------------+
| [<<30]  [<10]   ( > Play )   [10>]  [30>]                                  |
| 3:42  -----o--------------------------------------------------------  11:16|
| Speed:   [1x]  [1.25x]  [1.5x]  [2x]                                       |
+---------------------------------------------------------------------------+
```

**Left — chapters.** Around 300px, scrolling independently of the other panels, with the Rescan button pinned in its header. Each row shows the filename, duration, a status pill, and an open-note count. Clicking the name starts an inline rename; clicking anywhere else on the row plays the chapter. The playing chapter is marked, and a chapter with a saved resume position shows a thin progress line beneath it.

A scrolling list is the whole answer to a long book. There is no status filter and no collapsing of finished chapters — a novel's worth of rows scrolls fine, and the status pills already make outstanding work scannable without hiding anything.

**Center — now playing.** Takes the remaining width. Holds the chapter title, a timeline strip with a tick per note so problem clusters are visible at a glance, a metadata line, and the status control. Clicking a tick seeks there and highlights the matching note on the right. This is the flexible panel; if it reads as dead space in use, the notes column widens and absorbs it.

**Right — notes thread.** Around 400px. Notes render in timestamp order, matching the file. Each note shows a real checkbox, a clickable timestamp, and the body text. Clicking the checkbox writes through to the file immediately and greys the note in place. Clicking the timestamp seeks the player there without changing the note. The composer is pinned to the bottom, message-app style: a timestamp chip, a growing textarea, and Send.

**Bottom — transport.** Full width, fixed. Skip buttons flank play/pause as `-30 / -10 / play / +10 / +30`, so left-to-right matches direction of travel. Elapsed and total bracket the seek bar. Speed presets are toggle buttons rather than a dropdown, so 1.5x and 2x are one click.

### On load

The app opens on the first Unreviewed chapter in sort order, which is the daily case: whatever landed overnight is what you came to review. If every chapter is Reviewed or Approved it falls back to the last chapter this browser played, and to the first chapter if there is no such record. An empty folder gets an empty state rather than a broken player.

The chapter loads paused, at its saved resume position if this browser has one and at zero otherwise. It never autoplays — browsers block unprompted playback anyway, and starting audio the moment a tab opens is the wrong behavior even where it works.

## Note-taking behavior

Focusing the composer pauses playback and freezes the timestamp chip at the current position. The common case becomes a single motion: hear the problem, click into the box, type, send, and the note is stamped where you stopped rather than wherever the audio drifted to while you were typing.

This is a setting, defaulted on, read from one place in the client and stored in `localStorage`. Nothing about the implementation assumes it — the composer asks for a stamp and the player decides whether to pause — so exposing a toggle later is adding a checkbox to the settings panel, not a refactor.

The chip is editable. Clicking it accepts a corrected `MM:SS` or `H:MM:SS`, and a re-stamp control resets it to the player's current position, for when you paused a few seconds late.

Sending posts the note, clears the composer, re-renders the thread in sorted order, and leaves playback paused. Resuming is a deliberate keystroke, so a follow-up note does not mean chasing the audio.

Notes can be edited and deleted from the thread. Both run the same read-modify-write path as insert, with the conflict check described above.

### Keyboard

Keyboard handling is suppressed while the composer or an inline rename field has focus, except for Escape and Send.

- `Space` — play/pause
- `J` / `L` — back 10 / forward 10
- `Shift+J` / `Shift+L` — back 30 / forward 30
- `N` — focus the composer, pausing playback
- `Ctrl+Enter` — send from inside the composer
- `Escape` — blur the composer without sending
- `[` / `]` — step speed down / up through the presets

## API

Every path parameter is resolved and confirmed to sit inside the mount before use, so `../` cannot escape to the host filesystem. A path resolving outside the root is a 400, not a 404.

- `GET /api/chapters` — ordered chapters with filename, duration, format support flag, note count, open count, and status; plus skipped files and orphaned notes files. This is also what the Rescan button calls; it needs no endpoint of its own.
- `GET /api/audio/<name>` — the audio bytes, range-capable, correct content type.
- `GET /api/notes/<name>` — parsed notes as `{ index, seconds, timestamp, done, text }`, plus the preserved header block.
- `POST /api/notes/<name>` — body `{ seconds, text }`; inserts sorted, returns the full updated list.
- `PUT /api/notes/<name>/<index>` — body carries the expected current note and the fields to change (`done`, `text`, or `seconds`); re-sorts if the timestamp moved; 409 on mismatch.
- `DELETE /api/notes/<name>/<index>` — same expectation check.
- `PUT /api/status/<name>` — body `{ status }`.
- `POST /api/rename/<name>` — body `{ newName }`; renames audio, sidecar, notes header, and state key as one rolled-back-on-failure operation.
- `GET /api/state` — the polling endpoint: per-chapter note counts, open counts, statuses, and notes mtimes in one response.

Mutating responses return the full updated note list, so the client never has to reconstruct order after a sorted insert.

## Docker

One service, one image, one volume.

```yaml
services:
  audio-reviewer:
    image: ghcr.io/nebulous-code/audio_reviewer:latest
    ports:
      - "7500:8000"
    volumes:
      - /path/to/your/audiobook/folder:/audio
    environment:
      AUDIO_DIR: /audio
      PUID: "1000"
      PGID: "1000"
    restart: unless-stopped
```

Reachable at `http://<server-ip>:7500` from the local network. The server binds all interfaces; exposing it beyond the LAN should come with authentication in front of it first.

The container runs as a non-root user taking uid and gid from `PUID` and `PGID`, matching ownership of the audiobook folder so notes files land owned by the host user rather than root. Getting this wrong is the most likely first-run problem, and its signature is confusing: audio plays fine because reads succeed, and the first Send fails because writes do not. The server therefore probes the mount for writability at startup and logs a clear warning, rather than letting the first note discover it.

The image is a slim Python base with dependencies installed and the app copied in. No build stage, since there is no frontend to compile.

## Security

The app has no authentication and is intended to be bound to the LAN. Beyond path validation on every parameter, the server refuses to read or write anything outside the mount, and refuses to write file content to any path not ending in `.notes.md` or `.review-state.json`. Renaming is the single operation permitted to touch an audio file; there is no code path that writes to, truncates, or deletes audio content.

## Build order

1. Container, mount, and a range-capable audio endpoint. Confirm seeking works in the browser against a real 170 MB chapter before anything else. This is the load-bearing assumption and the largest real file.
2. Directory scan, natural sort, duration via `wave`, chapter list, click to play.
3. Transport bar: play/pause, the four skip buttons, seek bar, speed presets, resume position.
4. Notes read, parse, and render, including checkboxes and clickable timestamps.
5. Composer, sorted insert, atomic write, check-off write-through.
6. Rename, since inconsistently named exports need it before the chapter list is genuinely usable.
7. Review status: state file, sidebar pills, polling endpoint.
8. Note markers on the timeline, edit and delete, keyboard shortcuts.

Steps 1 through 5 are the usable app. Steps 6 through 8 can land after, though step 6 is worth pulling forward if the ordering annoys.

## Risks

**Large WAV files in the browser.** A chapter is 120 to 170 MB. Realtime playback only needs 1411 kbps, which is nothing on a LAN, so bandwidth is not the concern — browser buffering behavior is. Browsers handle large PCM WAVs less gracefully than compressed formats, and heavy seeking can mean repeated partial refetches. This is why step 1 tests against the largest real file rather than a clip. If it does misbehave, the fix costs nothing in quality: FLAC is lossless and roughly halves the bytes, and mono halves them again for single-voice narration, and both are just export settings on the narrator's end.

**Timestamp drift between takes.** A note at 5:47 in the raw take does not point at the same words in the edited take if anything before it was trimmed. This is accepted rather than solved: notes stay with the file they were written against, the edited file starts clean, and the raw take is archived once it is done with.

**Rename as a multi-file operation.** A rename touches the audio, the sidecar, the sidecar's header, and the state file, and a partial failure would separate a chapter from its notes. The rollback is the mitigation, and it is worth testing deliberately — including renaming the file that is currently playing, and renaming a chapter with no notes file yet.

**Two browsers on the same chapter.** The content re-check and the expected-content check keep the file correct under concurrent writes, and polling keeps the views close to current, but there is still a window of a few seconds where one person's screen does not reflect the other's last action. Acceptable for two people who are rarely in the same chapter at the same moment.

**Notes files intermixed with masters.** The `.notes.md` files land in the same publishing folder as the audio. That is the point, but it does mean the folder holding the deliverable masters also holds working notes, which matters if that folder is ever synced or handed to a distributor wholesale.

## Open questions

None. The design is settled. What remained to prove in code — that range requests and seeking work against a real 170 MB WAV, and that the mount is writable as the mapped uid from inside the container — was proven during the build.
