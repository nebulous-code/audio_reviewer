# Ebook Reader — Design Plan

Add an EPUB reader to the Audio Reviewer so the novel text can be followed in the app while listening to the narration. The reader is a quiet neighbor panel: it has its own scroll, its own remembered position, and no coupling to the player. Turning the page stays manual — there is no follow-along sync, no linkage between audio chapters and book chapters, and none is planned.

This is an addition to the app described in `design-plan.md`; everything there stands. This doc covers only the reader.

## What an EPUB actually is

A zip archive containing XHTML chapter files, a manifest (OPF) that lists them and fixes their reading order (the spine), a navigation document with the table of contents, and the book's CSS and images. Rendering one is text rendering, not a document-format fight. This shapes the whole design: the problem is unzipping, walking the spine, and displaying XHTML — all of which are small.

## Where the file lives

The `.epub` drops into the same mounted audio directory, beside the WAVs and notes files. The scanner learns one extension: `.epub` is claimed as book text rather than flagged in the skipped-files banner. If more than one `.epub` is present, the app uses the natural-sort first and names the others in the banner, since one book at a time is the working model everywhere else in the app.

The reader has no write path. The EPUB is never modified, and nothing about it is stored in the audio directory — reading position lives in the browser's `localStorage`, per book file, exactly like audio resume positions. Both of you keep independent reading positions for free.

## Rendering approach

Three candidate routes, in recommended order:

**Epub.js — the starting choice.** The de-facto standard browser library for EPUB rendering; it powers a large share of web readers. The client hands it a URL to the `.epub`, it unzips in the browser (via JSZip), reads spine and TOC, and renders into a container element, paginated or as continuous scroll. It renders inside an iframe, which isolates the publisher's stylesheet from the app's theme in both directions, and it produces CFI position strings that serialize cleanly into `localStorage`. It ships as dist files usable from a plain script tag — vendored into `app/static/vendor/`, no CDN, no build step, which keeps the frontend philosophy intact. Known costs: the project is stable but sleepily maintained, and theming content inside its iframe takes some fiddling.

**foliate-js — the modern fallback.** The engine behind the Foliate desktop reader: dependency-free ES modules, cleaner engineering, broader format support (EPUB, MOBI, AZW3). It is a toolkit rather than a drop-in widget — thinner documentation, more assembly. It wins only if Epub.js hits a real wall.

**No library — the DIY route.** The backend is Python and an EPUB is a zip: stdlib `zipfile` plus a few lines of OPF parsing yields the spine and chapter list; an endpoint serves each chapter's XHTML with image and CSS paths rewritten; the frontend renders it in a sandboxed iframe with prev/next controls. Zero new dependencies and total styling control, at the cost of pagination (scroll-only) and owning the path-rewriting details. This is the fallback if vendored-library theming annoys us more than owning the rendering does.

Whichever route renders, the content sits in a sandboxed iframe. EPUB files can legally contain JavaScript, and there is no reason this app should ever execute any of it.

**Server involvement is minimal either way.** For Epub.js the backend only needs to serve the `.epub` bytes (the existing audio endpoint pattern, range-capable, already fits) and report the book's presence in the scan. The DIY route adds the unzip-and-serve endpoints. Nothing else in the API changes.

## Layout

The reader takes over the center panel — the design doc already designated it the flexible one. Chapter sidebar, notes thread, and transport stay exactly where they are.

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
| p  |   [ prev ]                        [ next ]     |                     |
| s  |                                                +---------------------+
| e  |   now-playing strip: title · timeline · status | composer            |
| d  |                                                |                     |
+----+------------------------------------------------+---------------------+
|  [-30] [-10]  ( Play )  [+10] [+30]   seek   speed                         |
+---------------------------------------------------------------------------+
```

**Collapsible chapter sidebar.** A toggle collapses the left panel to a thin rail, giving its width to the reader. The collapsed state persists in `localStorage`. Expanded, everything looks as it does today. This is a CSS-and-toggle change, not architecture.

**The now-playing panel compresses, not disappears.** With the reader occupying the center, the current chapter's title, note-tick timeline, and status control condense into a strip below the reader (or above it — see open decision 4). The timeline ticks stay visible: seeing where notes cluster while reading is part of the point of having text and audio side by side.

**Reader chrome.** A TOC dropdown built from the EPUB's own navigation document, prev/next chapter controls, and nothing else. The EPUB's chapter list is its own thing — it is *not* merged with the audio chapter sidebar, because front matter, part pages, and chapter splits mean the two lists will never line up one-to-one, and pretending otherwise is how "smart" linkage bugs get born.

**Mobile.** The stacked layout gains the reader as another section. It is bounded like the others so the notes panel keeps its guaranteed space; on a phone, reading and note-taking at the same time will be cramped, and that is accepted rather than fought — the reader is a desktop-first feature.

## What this deliberately does not do

- **No follow-along sync.** No mapping from playback position to text position, ever. The reader does not know what the player is doing.
- **No chapter pairing.** Audio chapters and EPUB chapters are separate lists with separate navigation.
- **No annotations in the text.** Notes stay timestamped against audio in the existing thread. Text-anchored notes are a different product.
- **No format zoo.** EPUB only. PDF is a page-image format and a different rendering problem; MOBI/AZW only matter if a file actually shows up, and conversion to EPUB is a better answer than a second render path.
- **No script execution from book content.** Sandboxed iframe regardless of route.

## Build shape (rough, in order)

1. Scanner claims `.epub`; serve the bytes; vendored Epub.js renders it in the center panel with TOC and prev/next. Reading position saved and restored.
2. Collapsible sidebar with persisted state.
3. Now-playing strip condensed under the reader; theming pass so the reader looks native to the app in the dark palette.
4. Mobile stacking adjustments.

Step 1 alone is the usable feature; a validation checkpoint with the real EPUB export of the novel belongs there before any polish, since publisher CSS quality varies wildly and decides how much theming work step 3 actually is.

## Open decisions

1. **Reader visibility: always on, or a mode toggle?** When an `.epub` exists, does the center panel always show the reader (now-playing permanently condensed to a strip), or is there a Reader/Player toggle that swaps the center between today's now-playing view and the book? Always-on is simpler and probably right if you will read most sessions; the toggle preserves today's roomier now-playing view for pure listening passes.

2. **Scroll or pages?** Epub.js can render continuous scroll per chapter or paginated spreads. You said you will turn pages yourself, which both models satisfy. Scroll is simpler and behaves better in a resizable panel; pagination feels more like a book and gives cleaner "where am I" positions. Pick one to start — switching later is cheap with Epub.js, costly on the DIY route (scroll-only).

3. **Does the book position sync between your devices?** Right now the plan is `localStorage`, so desktop and phone each remember their own spot, and the reviewer and the narrator never fight over a shared position. If you want *your* position to follow *you* across devices, position has to move server-side keyed by something (a per-browser name, or the first per-listener identity in the app). That is a real step up in plumbing for a book you said you will navigate manually — my recommendation is per-browser until it actually annoys you.

4. **Where does the condensed now-playing strip sit — below the reader text or above it?** Below keeps the text at the top of the panel where reading eyes start; above keeps the note-tick timeline adjacent to the transport region so all audio affordances cluster at the bottom of the screen. Cosmetic, but it decides the panel's visual anchor.

5. **Is the novel's EPUB export already in hand?** If the final EPUB does not exist yet and the file will be a draft export from your writing toolchain, it is worth knowing which tool produces it (Vellum, Calibre, Scrivener, Pandoc, …) — their CSS habits differ enough to change how much theming work the reader needs, and step 1's validation checkpoint should use whichever file is the real one.
