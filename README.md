# Audio Reviewer

A small self-hosted web app for reviewing audiobook narration chapter by chapter: play the WAV files from a shared folder, leave timestamped notes into markdown checklists that live beside the audio, check notes off as they are handled, and track per-chapter review status. Built for a two-person loop — one person narrates, the other reviews — with no accounts, no database, and no build step. See `docs/design-plan.md` for the full design.

Notes are plain markdown, kept sorted by audio timestamp no matter what order they were written in:

```markdown
# Notes — CH 1

- [x] 1:24: Mispronounced "Aeryn" — it should be AIR-in, not AY-rin.
- [ ] 5:47: Big breath right before "the door opened". Easy trim.
```

## Run

Edit the volume path in `docker-compose.yml` to point at your audio folder (or set `AUDIO_DIR`), then:

```
docker compose up -d
```

Open `http://<host>:7500`. Set `PUID`/`PGID` to the owner of the audio folder (`id -u` / `id -g`) so notes files are written with the right ownership.

The app has no authentication — run it on a trusted LAN, or put an authenticating reverse proxy in front of it.

To build from source instead of pulling the image, replace the `image:` line with `build: { context: ., target: base }`.

## Development

Run against a scratch copy of an audio folder (never your masters) with live reload:

```
SCRATCH_AUDIO=/path/to/copy docker compose -f docker-compose.dev.yml up --build -d
```

Run the tests inside the dev container:

```
docker compose -f docker-compose.dev.yml exec -u 1000:1000 -w /srv audio-reviewer python -m pytest tests
```

CI runs the test suite on every push and publishes `ghcr.io/nebulous-code/audio_reviewer:latest` from `main` once tests pass.

## Layout

- `app/main.py` — FastAPI app: JSON API, range-capable audio serving, static frontend
- `app/scan.py` — directory scan, natural sort, WAV durations, skipped/orphan detection
- `app/notes.py` — notes markdown parse/serialize, sorted insert, atomic writes
- `app/state.py` — `.review-state.json` review status store
- `app/rename.py` — rename transaction (audio + sidecar + header + state key, with rollback)
- `app/paths.py` — path validation; every request filename goes through here
- `app/static/` — the frontend: one HTML file, one JS file, one stylesheet
