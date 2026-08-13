# Ebook Reader — Design Plan

Add an EPUB reader to the Audio Reviewer so the novel text can be followed in the app while listening to the narration. The reader is a quiet neighbor: it has its own scroll, its own remembered position, and no coupling to the player. Turning the page stays manual — there is no follow-along sync, no linkage between audio chapters and book chapters, and none is planned.

This is an addition to the app described in `design-plan.md`; everything there stands except where this doc reshapes the center panel and transport bar.

## What an EPUB actually is

A zip archive containing XHTML chapter files, a manifest (OPF) that lists them and fixes their reading order (the spine), a navigation document with the table of contents, and the book's CSS and images. Rendering one is text rendering, not a document-format fight. This shapes the whole design: the problem is unzipping, walking the spine, and displaying XHTML — all of which are small.

## Where the file lives

The `.epub` drops into the same mounted audio directory, beside the WAVs and notes files. The scanner learns one extension: `.epub` is claimed as book text rather than flagged in the skipped-files banner. If more than one `.epub` is present, the app uses the natural-sort first and names the others in the banner, since one book at a time is the working model everywhere else in the app.

The reader has no write path. The EPUB is never modified, and nothing about it is stored in the audio directory — reading position lives in the browser's `localStorage`, per book file, exactly like audio resume positions. The reviewer and the narrator keep independent reading positions for free.

## Rendering approach

The reader renders as **continuous scroll** — each book chapter scrolls vertically, which behaves well in a resizable panel and matches how the notes panel already works. Three candidate implementations, in order:

**Epub.js — the starting choice.** The de-facto standard browser library for EPUB rendering; it powers a large share of web readers. The client hands it a URL to the `.epub`, it unzips in the browser (via JSZip), reads spine and TOC, and renders into a container element in scrolled mode. It renders inside an iframe, which isolates the publisher's stylesheet from the app's theme in both directions, and it produces CFI position strings that serialize cleanly into `localStorage`. It ships as dist files usable from a plain script tag — vendored into `app/static/vendor/`, no CDN, no build step, which keeps the frontend philosophy intact. Known costs: the project is stable but sleepily maintained, and theming content inside its iframe takes some fiddling.

**foliate-js — the modern fallback.** The engine behind the Foliate desktop reader: dependency-free ES modules, cleaner engineering, broader format support (EPUB, MOBI, AZW3). It is a toolkit rather than a drop-in widget — thinner documentation, more assembly. It wins only if Epub.js hits a real wall.

**No library — the DIY route.** The backend is Python and an EPUB is a zip: stdlib `zipfile` plus a few lines of OPF parsing yields the spine and chapter list; an endpoint serves each chapter's XHTML with image and CSS paths rewritten; the frontend renders it in a sandboxed iframe with prev/next controls. Zero new dependencies and total styling control. Since the design has settled on scroll, this route gives up nothing except owning the path-rewriting details; it is the fallback if vendored-library theming annoys us more than owning the rendering does.

Whichever route renders, the content sits in a sandboxed iframe. EPUB files can legally contain JavaScript, and there is no reason this app should ever execute any of it.

**Server involvement is minimal either way.** For Epub.js the backend only needs to serve the `.epub` bytes (the existing audio endpoint pattern, range-capable, already fits) and report the book's presence in the scan. The DIY route adds the unzip-and-serve endpoints. Nothing else in the API changes.

## Layout

When an `.epub` exists, the reader owns the center panel outright — there is no Reader/Player mode toggle. The old now-playing panel is gone entirely, in both modes: its contents live in the transport bar, which is now the single home for now-playing information whether or not a book is present. Without an `.epub`, the center panel just shows a quiet hint that dropping one beside the audio enables the reader.

```
+---------------------------------------------------------------------------+
|  Audio Reviewer                                             [ settings ]   |
+----+------------------------------------------------+---------------------+
| [>]| BOOK TEXT                          [ TOC  v ]  | NOTES               |
|    |                                                | ...                 |
| c  |   It was the kind of morning that made         |                     |
| o  |   the road feel longer than it was. Aeryn      |                     |
| l  |   shouldered her pack and ...                  |                     |
| l  |                                                |                     |
| a  |                                                |                     |
| p  |                                                |                     |
| s  |   [ prev ]                        [ next ]     +---------------------+
| e  |                                                | composer            |
| d  |                                                |                     |
+----+------------------------------------------------+---------------------+
| CH 1  ·  3 open of 4                                                       |
| [-30] [-10]  ( Play )  [+10] [+30]                                         |
| 3:42  ----|--o------|-----------|------------------------------  11:16     |
| Speed: [1x] [1.25x] [1.5x] [2x]      Status: [ Reviewed        v ]         |
+---------------------------------------------------------------------------+
```

**The transport bar absorbs now-playing.** Top-left corner of the transport: the current chapter name paired with its note count (`CH 1 · 3 open of 4`). Note ticks embed directly into the seek bar as markers at their timestamps (the `|` marks above), replacing the old separate timeline strip — clicking a tick still seeks there and highlights the note in the thread. If embedding markers in the seek bar fights the range input too hard, the ticks are dropped rather than resurrected as a separate strip. The review status control sits on the speed row, to the right of the speed presets.

**Collapsible chapter sidebar.** A toggle collapses the left panel to a thin rail, giving its width to the reader. The collapsed state persists in `localStorage`. Expanded, everything looks as it does today. This is a CSS-and-toggle change, not architecture.

**Reader chrome.** A TOC dropdown built from the EPUB's own navigation document, prev/next chapter controls, and nothing else. The EPUB's chapter list is its own thing — it is *not* merged with the audio chapter sidebar, because front matter, part pages, and chapter splits mean the two lists will never line up one-to-one, and pretending otherwise is how "smart" linkage bugs get born.

**Mobile.** The stacked layout gains the reader as another section. It is bounded like the others so the notes panel keeps its guaranteed space; on a phone, reading and note-taking at the same time will be cramped, and that is accepted rather than fought — the reader is a desktop-first feature.

## Reading position

Per-browser, in `localStorage`, keyed by the epub filename — desktop and phone each remember their own spot, and the reviewer and the narrator never fight over a shared position. Moving positions server-side so one person's spot follows them across devices would need a per-listener identity the app deliberately does not have; that plumbing waits until per-browser actually annoys someone.

## What this deliberately does not do

- **No follow-along sync.** No mapping from playback position to text position, ever. The reader does not know what the player is doing.
- **No chapter pairing.** Audio chapters and EPUB chapters are separate lists with separate navigation.
- **No annotations in the text.** Notes stay timestamped against audio in the existing thread. Text-anchored notes are a different product.
- **No format zoo.** EPUB only. PDF is a page-image format and a different rendering problem; MOBI/AZW only matter if a file actually shows up, and conversion to EPUB is a better answer than a second render path.
- **No script execution from book content.** Sandboxed iframe regardless of route.

## Development setup

Local-only, both gitignored: a `docker-compose.local.yml` running the dev image on port **7501** (so the production container on 7500 keeps serving), pointed at a local directory in the repo containing copies of a few real chapter WAVs plus a generated lorem-ipsum EPUB of about a dozen pages. The generated EPUB is deliberately plain — real-EPUB validation against the novel's actual export happens separately (open question 2).

## Build shape (rough, in order)

1. Scanner claims `.epub`; serve the bytes; vendored Epub.js renders it in the center panel with TOC and prev/next, scrolled mode. Reading position saved and restored.
2. Transport bar absorbs now-playing: chapter + note count top-left, status control right of speed, note ticks embedded in the seek bar (or dropped).
3. Collapsible sidebar with persisted state.
4. Theming pass so the reader looks native in the dark palette; mobile stacking adjustments.

Step 1 alone is the usable feature; validation runs against the real export, not just generated fixtures.

## The real export

The book's EPUB comes from Atticus or Reedsy. The real file was inspected during design: a clean, conventional package — one OPF, one navigation document, ~46 spine sections with opaque generated filenames, and a single `style.css` carrying the exporter's theme. Two facts from that inspection shape the work:

- **The stylesheet hardcodes light-theme colors** (fixed hex grays, no `prefers-color-scheme`), so unmodified it would render dark-gray text on this app's dark background. The reader therefore registers a theme override inside the rendering iframe — background, text color, and link color forced to the app's palette — rather than trusting the book's CSS. This was the anticipated risk; the inspection converts it from unknown to known work.
- **Embedded custom fonts** (EBGaramond family) ship in the file. They can render as-is; nothing needs stripping.

Validation for every build step uses this real file. Generated minimal EPUBs exist only as programmatic test fixtures for the scanner and serving endpoints.

## Open decisions

None. The design is settled: always-on reader, continuous scroll, per-browser reading position, transport bar absorbs now-playing with `CH 1 · 3 open of 4` pairing top-left, note ticks embedded in the seek bar or dropped, real-export validation against the Atticus/Reedsy file.
