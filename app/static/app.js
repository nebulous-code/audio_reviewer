/* Audio Reviewer frontend. Plain JS, no build step.
 *
 * State lives in `S`; render functions redraw one panel each. The server is
 * the source of truth for chapters and notes; localStorage holds only
 * per-listener things (resume position, speed, settings, last played).
 */

"use strict";

const S = {
  chapters: [],
  skipped: [],
  orphans: [],
  ebook: null,          // filename of the claimed epub, if any
  current: null,        // filename of the selected chapter
  notes: [],            // notes of the current chapter, as served
  playing: false,
  frozenStamp: null,    // seconds captured when the composer took focus
  chipOverride: null,   // seconds typed into the chip by hand
  seekbarDrag: false,
  bannerDismissed: false,
  notesMtimes: {},      // filename -> notes_mtime from the last poll
  statusMenu: null,     // open status menu element, if any
  book: null,           // epub.js Book for the open ebook
  rendition: null,      // epub.js Rendition
};

const SPEEDS = [1, 1.25, 1.5, 2];

const $ = (id) => document.getElementById(id);
const els = {
  chapterList: $("chapter-list"),
  banner: $("banner"),
  bannerText: $("banner-text"),
  centerEmpty: $("center-empty"),
  centerNoBook: $("center-no-book"),
  notesList: $("notes-list"),
  notesCount: $("notes-count"),
  chip: $("chip"),
  restamp: $("restamp"),
  composerText: $("composer-text"),
  sendBtn: $("send-btn"),
  player: $("player"),
  playpause: $("playpause"),
  seekbar: $("seekbar"),
  timeElapsed: $("time-elapsed"),
  timeTotal: $("time-total"),
  settingsPanel: $("settings-panel"),
  settingAutopause: $("setting-autopause"),
  center: $("center"),
  reader: $("reader"),
  readerView: $("reader-view"),
  readerToc: $("reader-toc"),
  transportInfo: $("transport-info"),
  transportStatus: $("transport-status"),
  seekTicks: $("seek-ticks"),
};

/* ---------- helpers ---------- */

function fmtTime(seconds) {
  seconds = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function parseTime(str) {
  const m = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(str.trim());
  if (!m) return null;
  if (m[3] !== undefined) return (+m[1]) * 3600 + (+m[2]) * 60 + (+m[3]);
  return (+m[1]) * 60 + (+m[2]);
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    const err = new Error(detail.detail || res.statusText);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

function currentChapter() {
  return S.chapters.find((c) => c.filename === S.current) || null;
}

const store = {
  resumeKey: (f) => `resume:${f}`,
  getResume: (f) => parseFloat(localStorage.getItem(store.resumeKey(f))) || 0,
  setResume: (f, t) => localStorage.setItem(store.resumeKey(f), String(t)),
  moveResume(oldF, newF) {
    const v = localStorage.getItem(store.resumeKey(oldF));
    if (v !== null) {
      localStorage.setItem(store.resumeKey(newF), v);
      localStorage.removeItem(store.resumeKey(oldF));
    }
    if (localStorage.getItem("lastPlayed") === oldF) {
      localStorage.setItem("lastPlayed", newF);
    }
  },
};

/* ---------- chapters / sidebar ---------- */

async function loadChapters({ keepSelection = true } = {}) {
  const data = await api("/api/chapters");
  S.chapters = data.chapters;
  S.skipped = data.skipped;
  S.orphans = data.orphans;
  setEbook(data.ebook);
  renderSidebar();
  renderBanner();

  if (S.chapters.length === 0) {
    els.centerEmpty.hidden = false;
    els.centerNoBook.hidden = true;
    S.current = null;
    return;
  }
  els.centerEmpty.hidden = true;

  if (!keepSelection || !currentChapter()) {
    selectChapter(pickInitialChapter().filename, { autoplay: false });
  } else {
    renderTransportInfo();
  }
}

function pickInitialChapter() {
  const unreviewed = S.chapters.find((c) => c.status === "unreviewed");
  if (unreviewed) return unreviewed;
  const last = localStorage.getItem("lastPlayed");
  const lastChapter = S.chapters.find((c) => c.filename === last);
  return lastChapter || S.chapters[0];
}

function renderSidebar() {
  els.chapterList.textContent = "";
  for (const c of S.chapters) {
    const li = document.createElement("li");
    li.className = "chapter-row" + (c.filename === S.current ? " current" : "");
    li.dataset.filename = c.filename;

    const name = document.createElement("span");
    name.className = "chapter-name";
    name.textContent = c.name;
    name.title = "Click to rename";
    name.addEventListener("click", (e) => {
      e.stopPropagation();
      startRename(li, c);
    });

    const sub = document.createElement("div");
    sub.className = "chapter-sub";

    const dur = document.createElement("span");
    dur.textContent = c.duration != null ? fmtTime(c.duration) : "--:--";
    sub.appendChild(dur);

    const pill = document.createElement("button");
    pill.className = "status-pill";
    pill.dataset.status = c.status;
    pill.textContent = c.status;
    pill.addEventListener("click", (e) => {
      e.stopPropagation();
      openStatusMenu(pill, c);
    });
    sub.appendChild(pill);

    if (c.open_count > 0) {
      const badge = document.createElement("span");
      badge.className = "open-badge";
      badge.textContent = `${c.open_count} open`;
      sub.appendChild(badge);
    }

    if (c.untested_format) {
      const fmt = document.createElement("span");
      fmt.className = "format-badge";
      fmt.title = "Not WAV; playback and seek accuracy untested";
      fmt.textContent = "untested format";
      sub.appendChild(fmt);
    }

    li.appendChild(name);
    li.appendChild(sub);

    const resume = store.getResume(c.filename);
    if (resume > 0 && c.duration) {
      const bar = document.createElement("div");
      bar.className = "chapter-progress";
      const fill = document.createElement("div");
      fill.style.width = `${Math.min(100, (resume / c.duration) * 100)}%`;
      bar.appendChild(fill);
      li.appendChild(bar);
    }

    li.addEventListener("click", () => {
      selectChapter(c.filename, { autoplay: true });
      // On mobile, picking a chapter is done with the list; jump to where
      // the listening happens.
      if (isMobile()) setTab(S.ebook ? "book" : "notes");
    });
    els.chapterList.appendChild(li);
  }
}

function renderBanner() {
  const parts = [];
  if (S.skipped.length) {
    parts.push("Skipped files: " + S.skipped.map((s) => `${s.filename} (${s.reason})`).join("; "));
  }
  if (S.orphans.length) {
    parts.push("Notes files with no matching audio: " + S.orphans.join(", "));
  }
  if (!parts.length || S.bannerDismissed) {
    els.banner.hidden = true;
    return;
  }
  els.bannerText.textContent = parts.join("\n");
  els.banner.hidden = false;
}

/* ---------- selection / player ---------- */

async function selectChapter(filename, { autoplay = false, position = null } = {}) {
  if (S.current === filename && els.player.src) {
    // Clicking the already-selected chapter just resumes playback.
    if (autoplay) els.player.play().catch(() => {});
    return;
  }
  if (S.current && S.current !== filename) saveResume();
  S.current = filename;
  localStorage.setItem("lastPlayed", filename);
  closeStatusMenu();
  clearComposerStamp();

  els.player.src = `/api/audio/${encodeURIComponent(filename)}`;
  const target = position !== null ? position : store.getResume(filename);
  if (target > 0) {
    els.player.addEventListener("loadedmetadata", function once() {
      els.player.removeEventListener("loadedmetadata", once);
      if (target < els.player.duration) els.player.currentTime = target;
    });
  }
  if (autoplay) els.player.play().catch(() => {});

  renderSidebar();
  renderTransportInfo();
  await loadNotes();
}

function renderTransportInfo() {
  const c = currentChapter();
  const targets = [els.transportInfo, $("topbar-info")];
  for (const el of targets) el.textContent = "";
  if (!c) return;
  for (const el of targets) {
    const name = document.createElement("span");
    name.className = "ti-name";
    name.textContent = c.name;
    el.appendChild(name);
    el.appendChild(document.createTextNode(
      `  ·  ${c.open_count} open of ${c.note_count}`));
  }
  els.transportStatus.value = c.status;
  renderSeekTicks();
}

function renderSeekTicks() {
  const c = currentChapter();
  els.seekTicks.textContent = "";
  if (!c || !c.duration) return;
  for (const note of S.notes) {
    const tick = document.createElement("div");
    tick.className = "seek-tick" + (note.done ? " done" : "");
    tick.style.left = `${Math.min(100, (note.seconds / c.duration) * 100)}%`;
    tick.title = `${note.timestamp}  ${note.text.split("\n")[0]}`;
    tick.addEventListener("click", () => {
      seekTo(note.seconds);
      highlightNote(note.index);
    });
    els.seekTicks.appendChild(tick);
  }
}

function seekTo(seconds) {
  if (!els.player.src) return;
  els.player.currentTime = Math.max(0, seconds);
}

function skip(delta) {
  if (!els.player.src) return;
  const max = els.player.duration || Infinity;
  els.player.currentTime = Math.min(max, Math.max(0, els.player.currentTime + delta));
}

function saveResume() {
  if (S.current && els.player.currentTime > 0) {
    store.setResume(S.current, els.player.currentTime);
  }
}

/* ---------- notes panel ---------- */

async function loadNotes() {
  if (!S.current) return;
  const data = await api(`/api/notes/${encodeURIComponent(S.current)}`);
  S.notes = data.notes;
  renderNotes();
  renderSeekTicks();
}

function applyNotesPayload(data) {
  S.notes = data.notes;
  renderNotes();
  renderSeekTicks();
  refreshCounts();
}

function refreshCounts() {
  const c = currentChapter();
  if (c) {
    c.note_count = S.notes.length;
    c.open_count = S.notes.filter((n) => !n.done).length;
  }
  renderSidebar();
  renderTransportInfo();
}

function renderNotes() {
  els.notesList.textContent = "";
  const open = S.notes.filter((n) => !n.done).length;
  els.notesCount.textContent = S.notes.length ? `${open} open of ${S.notes.length}` : "";

  for (const note of S.notes) {
    const li = document.createElement("li");
    li.className = "note" + (note.done ? " done" : "");
    li.dataset.index = note.index;

    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = note.done;
    box.title = note.done ? "Reopen this note" : "Mark handled";
    box.addEventListener("change", () => toggleDone(note, box));

    const body = document.createElement("div");
    body.className = "note-body";

    const ts = document.createElement("button");
    ts.className = "note-ts";
    ts.textContent = note.timestamp;
    ts.title = "Jump to this point";
    ts.addEventListener("click", () => seekTo(note.seconds));

    const text = document.createElement("div");
    text.className = "note-text";
    text.textContent = note.text;

    body.appendChild(ts);
    body.appendChild(text);

    const actions = document.createElement("div");
    actions.className = "note-actions";
    const editBtn = document.createElement("button");
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => startEditNote(li, note));
    const delBtn = document.createElement("button");
    delBtn.className = "delete";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => deleteNote(note));
    actions.appendChild(editBtn);
    actions.appendChild(delBtn);

    li.appendChild(box);
    li.appendChild(body);
    li.appendChild(actions);
    els.notesList.appendChild(li);
  }
}

function highlightNote(index) {
  const li = els.notesList.querySelector(`[data-index="${index}"]`);
  if (!li) return;
  li.scrollIntoView({ block: "nearest", behavior: "smooth" });
  li.classList.add("highlight");
  setTimeout(() => li.classList.remove("highlight"), 1600);
}

async function mutateNote(note, changes) {
  try {
    const data = await api(`/api/notes/${encodeURIComponent(S.current)}/${note.index}`, {
      method: "PUT",
      body: JSON.stringify({
        expected: { seconds: note.seconds, text: note.text },
        changes,
      }),
    });
    applyNotesPayload(data);
  } catch (err) {
    if (err.status === 409) {
      await loadNotes();
      refreshCounts();
      alert("The notes file changed underneath; the list has been refreshed. Try again.");
    } else {
      alert(`Could not save: ${err.message}`);
    }
  }
}

function toggleDone(note, box) {
  mutateNote(note, { done: box.checked });
}

function startEditNote(li, note) {
  const body = li.querySelector(".note-body");
  body.hidden = true;
  const wrap = document.createElement("div");
  wrap.className = "note-body note-edit";

  const area = document.createElement("textarea");
  area.value = note.text;
  area.rows = Math.min(6, note.text.split("\n").length + 1);

  const buttons = document.createElement("div");
  buttons.className = "note-edit-buttons";
  const save = document.createElement("button");
  save.textContent = "Save";
  const cancel = document.createElement("button");
  cancel.textContent = "Cancel";

  const finish = () => { wrap.remove(); body.hidden = false; };
  save.addEventListener("click", async () => {
    const text = area.value.trim();
    finish();
    if (text && text !== note.text) await mutateNote(note, { text });
  });
  cancel.addEventListener("click", finish);
  area.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.stopPropagation(); finish(); }
    if (e.key === "Enter" && e.ctrlKey) save.click();
  });

  buttons.appendChild(save);
  buttons.appendChild(cancel);
  wrap.appendChild(area);
  wrap.appendChild(buttons);
  li.insertBefore(wrap, li.querySelector(".note-actions"));
  area.focus();
}

async function deleteNote(note) {
  if (!confirm(`Delete the note at ${note.timestamp}?`)) return;
  try {
    const data = await api(`/api/notes/${encodeURIComponent(S.current)}/${note.index}`, {
      method: "DELETE",
      body: JSON.stringify({ expected: { seconds: note.seconds, text: note.text } }),
    });
    applyNotesPayload(data);
  } catch (err) {
    if (err.status === 409) {
      await loadNotes();
      refreshCounts();
      alert("The notes file changed underneath; the list has been refreshed. Try again.");
    } else {
      alert(`Could not delete: ${err.message}`);
    }
  }
}

/* ---------- composer ---------- */

function stampSeconds() {
  if (S.chipOverride !== null) return S.chipOverride;
  if (S.frozenStamp !== null) return S.frozenStamp;
  return Math.floor(els.player.currentTime || 0);
}

function renderChip() {
  els.chip.textContent = fmtTime(stampSeconds());
  els.chip.classList.toggle("frozen", S.frozenStamp !== null || S.chipOverride !== null);
}

function clearComposerStamp() {
  S.frozenStamp = null;
  S.chipOverride = null;
  renderChip();
}

function freezeStamp() {
  if (S.frozenStamp === null && S.chipOverride === null) {
    S.frozenStamp = Math.floor(els.player.currentTime || 0);
  }
  if (els.settingAutopause.checked) els.player.pause();
  renderChip();
}

function editChip() {
  const input = document.createElement("input");
  input.id = "chip-input";
  input.value = fmtTime(stampSeconds());
  els.chip.replaceWith(input);
  input.focus();
  input.select();

  const finish = (commit) => {
    if (commit) {
      const parsed = parseTime(input.value);
      if (parsed !== null) S.chipOverride = parsed;
    }
    input.replaceWith(els.chip);
    renderChip();
  };
  input.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") finish(true);
    if (e.key === "Escape") finish(false);
  });
  input.addEventListener("blur", () => finish(true));
}

async function sendNote() {
  const text = els.composerText.value.trim();
  if (!text || !S.current) return;
  const seconds = stampSeconds();
  els.sendBtn.disabled = true;
  try {
    const data = await api(`/api/notes/${encodeURIComponent(S.current)}`, {
      method: "POST",
      body: JSON.stringify({ seconds, text }),
    });
    els.composerText.value = "";
    clearComposerStamp();
    applyNotesPayload(data);
    const added = data.notes.find((n) => n.seconds === seconds && n.text === text);
    if (added) highlightNote(added.index);
  } catch (err) {
    alert(`Could not save the note: ${err.message}`);
  } finally {
    els.sendBtn.disabled = false;
  }
}

/* ---------- rename ---------- */

function startRename(li, chapter) {
  const nameEl = li.querySelector(".chapter-name");
  const input = document.createElement("input");
  input.className = "chapter-rename-input";
  input.value = chapter.name;
  nameEl.replaceWith(input);
  input.focus();
  input.select();
  let done = false;

  const cancel = () => {
    if (done) return;
    done = true;
    input.replaceWith(nameEl);
  };

  const commit = async () => {
    if (done) return;
    const ext = chapter.filename.slice(chapter.name.length);
    const newName = input.value + ext;
    if (input.value === chapter.name || !input.value.trim()) return cancel();
    done = true;
    try {
      const data = await api(`/api/rename/${encodeURIComponent(chapter.filename)}`, {
        method: "POST",
        body: JSON.stringify({ newName }),
      });
      store.moveResume(chapter.filename, data.filename);
      const wasCurrent = S.current === chapter.filename;
      S.chapters = data.chapters;
      S.skipped = data.skipped;
      S.orphans = data.orphans;
      if (wasCurrent) {
        // Swap the audio source without losing position or interrupting flow.
        const pos = els.player.currentTime;
        const wasPlaying = !els.player.paused;
        S.current = data.filename;
        localStorage.setItem("lastPlayed", data.filename);
        els.player.src = `/api/audio/${encodeURIComponent(data.filename)}`;
        els.player.addEventListener("loadedmetadata", function once() {
          els.player.removeEventListener("loadedmetadata", once);
          els.player.currentTime = pos;
          if (wasPlaying) els.player.play().catch(() => {});
        });
      }
      renderSidebar();
      renderBanner();
      renderTransportInfo();
    } catch (err) {
      alert(`Rename failed: ${err.message}`);
      cancel();
      await loadChapters();
    }
  };

  input.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") commit();
    if (e.key === "Escape") cancel();
  });
  input.addEventListener("blur", () => cancel());
  input.addEventListener("click", (e) => e.stopPropagation());
}

/* ---------- status ---------- */

async function setStatus(filename, status) {
  try {
    await api(`/api/status/${encodeURIComponent(filename)}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
    });
    const c = S.chapters.find((ch) => ch.filename === filename);
    if (c) c.status = status;
    renderSidebar();
    renderTransportInfo();
  } catch (err) {
    alert(`Could not set status: ${err.message}`);
  }
}

function openStatusMenu(pill, chapter) {
  closeStatusMenu();
  const menu = document.createElement("div");
  menu.className = "status-menu";
  for (const status of ["unreviewed", "reviewed", "approved"]) {
    const btn = document.createElement("button");
    btn.textContent = status;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeStatusMenu();
      setStatus(chapter.filename, status);
    });
    menu.appendChild(btn);
  }
  document.body.appendChild(menu);
  const rect = pill.getBoundingClientRect();
  menu.style.left = `${rect.left}px`;
  menu.style.top = `${rect.bottom + 4}px`;
  S.statusMenu = menu;
}

function closeStatusMenu() {
  if (S.statusMenu) {
    S.statusMenu.remove();
    S.statusMenu = null;
  }
}

document.addEventListener("click", (e) => {
  if (S.statusMenu && !S.statusMenu.contains(e.target)) closeStatusMenu();
  // Drop focus from clicked buttons so Space stays play/pause instead of
  // re-triggering the last-clicked button.
  if (e.target.tagName === "BUTTON") e.target.blur();
});

/* ---------- polling ---------- */

async function poll() {
  try {
    const data = await api("/api/state");
    const server = data.chapters;
    const serverNames = Object.keys(server);
    const localNames = S.chapters.map((c) => c.filename);

    // Never redraw under the user's feet: an open rename field or note
    // editor survives until they are done with it.
    const editing = document.querySelector(".chapter-rename-input, .note-edit");

    const filesChanged =
      serverNames.length !== localNames.length ||
      serverNames.some((n) => !localNames.includes(n));
    if (filesChanged) {
      if (!editing) await loadChapters();
    } else {
      let sidebarDirty = false;
      for (const c of S.chapters) {
        const entry = server[c.filename];
        if (!entry) continue;
        if (entry.status !== c.status || entry.note_count !== c.note_count ||
            entry.open_count !== c.open_count) {
          c.status = entry.status;
          c.note_count = entry.note_count;
          c.open_count = entry.open_count;
          sidebarDirty = true;
        }
      }
      if (sidebarDirty && !editing) {
        renderSidebar();
        renderTransportInfo();
      }
    }

    // Refetch the open thread if its notes file changed on disk.
    if (S.current && server[S.current] && !editing) {
      const known = S.notesMtimes[S.current];
      const fresh = server[S.current].notes_mtime;
      if (known !== undefined && known !== fresh) await loadNotes();
    }
    for (const [name, entry] of Object.entries(server)) {
      S.notesMtimes[name] = entry.notes_mtime;
    }
  } catch {
    // Server briefly unreachable (restart, reload); next poll retries.
  }
}

/* ---------- transport wiring ---------- */

function setSpeed(speed) {
  els.player.playbackRate = speed;
  localStorage.setItem("speed", String(speed));
  document.querySelectorAll(".speed").forEach((b) => {
    b.classList.toggle("active", parseFloat(b.dataset.speed) === speed);
  });
}

function stepSpeed(direction) {
  const current = els.player.playbackRate;
  const idx = SPEEDS.findIndex((s) => Math.abs(s - current) < 0.01);
  const next = SPEEDS[Math.min(SPEEDS.length - 1, Math.max(0, idx + direction))];
  setSpeed(next);
}

els.playpause.addEventListener("click", () => {
  if (!els.player.src) return;
  if (els.player.paused) els.player.play().catch(() => {});
  else els.player.pause();
});

$("back30").addEventListener("click", () => skip(-30));
$("back10").addEventListener("click", () => skip(-10));
$("fwd10").addEventListener("click", () => skip(10));
$("fwd30").addEventListener("click", () => skip(30));

els.player.addEventListener("play", () => { els.playpause.textContent = "Pause"; });
els.player.addEventListener("pause", () => { els.playpause.textContent = "Play"; saveResume(); });

els.player.addEventListener("timeupdate", () => {
  const t = els.player.currentTime;
  els.timeElapsed.textContent = fmtTime(t);
  if (!S.seekbarDrag && els.player.duration) {
    els.seekbar.value = Math.round((t / els.player.duration) * 1000);
  }
  if (S.frozenStamp === null && S.chipOverride === null) renderChip();
});

els.player.addEventListener("loadedmetadata", () => {
  els.timeTotal.textContent = fmtTime(els.player.duration);
});

els.player.addEventListener("error", () => {
  if (els.player.src) alert("This file could not be played by the browser.");
});

setInterval(saveResume, 5000);
window.addEventListener("beforeunload", saveResume);

els.seekbar.addEventListener("input", () => {
  S.seekbarDrag = true;
  if (els.player.duration) {
    els.timeElapsed.textContent = fmtTime((els.seekbar.value / 1000) * els.player.duration);
  }
});
els.seekbar.addEventListener("change", () => {
  if (els.player.duration) {
    els.player.currentTime = (els.seekbar.value / 1000) * els.player.duration;
  }
  S.seekbarDrag = false;
});

document.querySelectorAll(".speed").forEach((b) => {
  b.addEventListener("click", () => setSpeed(parseFloat(b.dataset.speed)));
});

/* ---------- composer wiring ---------- */

els.composerText.addEventListener("focus", freezeStamp);
els.composerText.addEventListener("blur", () => {
  if (!els.composerText.value.trim() && S.chipOverride === null) clearComposerStamp();
});
els.composerText.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); sendNote(); }
  if (e.key === "Escape") els.composerText.blur();
  e.stopPropagation();
});
els.sendBtn.addEventListener("click", sendNote);
els.chip.addEventListener("click", editChip);
els.restamp.addEventListener("click", () => {
  S.chipOverride = null;
  S.frozenStamp = Math.floor(els.player.currentTime || 0);
  renderChip();
});

/* ---------- status selects (center panel and transport) ---------- */

els.transportStatus.addEventListener("change", () => {
  if (S.current) setStatus(S.current, els.transportStatus.value);
});

/* ---------- ebook reader ---------- */

function setEbook(filename) {
  if (filename === S.ebook) return;
  S.ebook = filename;
  if (S.book) {
    S.book.destroy();
    S.book = null;
    S.rendition = null;
  }
  els.readerView.textContent = "";
  if (filename) {
    els.center.classList.add("reading");
    els.reader.hidden = false;
    els.centerNoBook.hidden = true;
    // On mobile the reader lives in the Book tab; initializing it while
    // that tab is hidden gives the iframe zero height. Defer to setTab.
    const bookTabHidden = isMobile() &&
      document.getElementById("layout").dataset.tab !== "book";
    if (!bookTabHidden) initReader(filename);
  } else {
    els.center.classList.remove("reading");
    els.reader.hidden = true;
    els.centerNoBook.hidden = false;
    renderTransportInfo();
  }
}

function initReader(filename) {
  const book = ePub(`/api/ebook/${encodeURIComponent(filename)}`);
  S.book = book;
  const rendition = book.renderTo(els.readerView, {
    flow: "scrolled-doc",
    width: "100%",
    height: "100%",
  });
  S.rendition = rendition;

  // The publisher stylesheet hardcodes light-theme colors, so force the
  // app's palette inside the rendering iframe.
  rendition.themes.register("app-dark", {
    "html, body": {
      "background": "#1d2026 !important",
      "color": "#d8dbe2 !important",
    },
    "p, div, span, li, blockquote, h1, h2, h3, h4, h5, h6": {
      "color": "#d8dbe2 !important",
    },
    "a": { "color": "#4f9cf9 !important" },
  });
  rendition.themes.select("app-dark");

  const posKey = `bookpos:${filename}`;
  const saved = localStorage.getItem(posKey);
  rendition.display(saved || undefined).catch(() => rendition.display());

  rendition.on("relocated", (location) => {
    if (location && location.start && location.start.cfi) {
      localStorage.setItem(posKey, location.start.cfi);
    }
    syncTocSelection(location);
  });

  book.loaded.navigation.then((nav) => {
    els.readerToc.textContent = "";
    const addItems = (items, depth) => {
      for (const item of items) {
        const opt = document.createElement("option");
        opt.value = item.href;
        opt.textContent = `${" ".repeat(depth * 2)}${item.label.trim()}`;
        els.readerToc.appendChild(opt);
        if (item.subitems && item.subitems.length) addItems(item.subitems, depth + 1);
      }
    };
    addItems(nav.toc, 0);
  });
}

function syncTocSelection(location) {
  if (!S.book || !location || !location.start) return;
  const href = location.start.href;
  for (const opt of els.readerToc.options) {
    // TOC hrefs can carry fragments; match on the file part.
    if (opt.value.split("#")[0] === href) {
      els.readerToc.value = opt.value;
      return;
    }
  }
}

els.readerToc.addEventListener("change", () => {
  if (S.rendition && els.readerToc.value) S.rendition.display(els.readerToc.value);
});
$("reader-prev").addEventListener("click", () => { if (S.rendition) S.rendition.prev(); });
$("reader-next").addEventListener("click", () => { if (S.rendition) S.rendition.next(); });

/* ---------- mobile tabs ---------- */

const isMobile = () => window.matchMedia("(max-width: 800px)").matches;

function setTab(name) {
  document.getElementById("layout").dataset.tab = name;
  localStorage.setItem("mobileTab", name);
  document.querySelectorAll("#tabbar .tab").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === name);
  });
  if (name === "book" && S.ebook) {
    if (!S.book) {
      // Reader init was deferred while its tab was hidden (a 0-height
      // container renders a blank iframe); do it now that it has size.
      initReader(S.ebook);
    } else if (S.rendition) {
      try { S.rendition.resize(); } catch { /* best-effort relayout */ }
    }
  }
  if (name === "notes" && isMobile()) {
    // Opening Notes on mobile IS the intent to write one, so the tab tap
    // does what focusing the composer does on desktop: pause and stamp.
    // Re-stamp to the current position unless a draft or a hand-typed
    // chip is already waiting, which would be rude to overwrite.
    if (!els.composerText.value.trim() && S.chipOverride === null) {
      S.frozenStamp = null;
    }
    freezeStamp();
  }
}

document.querySelectorAll("#tabbar .tab").forEach((b) => {
  b.addEventListener("click", () => setTab(b.dataset.tab));
});

/* ---------- collapsible sidebar ---------- */

function setSidebarCollapsed(collapsed) {
  document.getElementById("layout").classList.toggle("sidebar-collapsed", collapsed);
  $("collapse-btn").innerHTML = collapsed ? "&#187;" : "&#171;";
  $("collapse-btn").title = collapsed ? "Expand the chapter list" : "Collapse the chapter list";
  localStorage.setItem("sidebarCollapsed", collapsed ? "1" : "0");
  // The reader's width just changed; nudge epub.js to relayout.
  if (S.rendition) {
    setTimeout(() => { try { S.rendition.resize(); } catch { /* best-effort */ } }, 50);
  }
}

$("collapse-btn").addEventListener("click", () => {
  setSidebarCollapsed(!document.getElementById("layout").classList.contains("sidebar-collapsed"));
});

/* ---------- settings ---------- */

$("settings-btn").addEventListener("click", () => {
  els.settingsPanel.hidden = !els.settingsPanel.hidden;
});
els.settingAutopause.addEventListener("change", () => {
  localStorage.setItem("autopause", els.settingAutopause.checked ? "1" : "0");
});
document.addEventListener("click", (e) => {
  if (!els.settingsPanel.hidden &&
      !els.settingsPanel.contains(e.target) &&
      e.target.id !== "settings-btn") {
    els.settingsPanel.hidden = true;
  }
});

/* ---------- banner / rescan ---------- */

$("banner-dismiss").addEventListener("click", () => {
  S.bannerDismissed = true;
  els.banner.hidden = true;
});
$("rescan-btn").addEventListener("click", () => loadChapters());

/* ---------- keyboard ---------- */

document.addEventListener("keydown", (e) => {
  const tag = document.activeElement && document.activeElement.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

  switch (e.key) {
    case " ":
      e.preventDefault();
      els.playpause.click();
      break;
    case "j": skip(-10); break;
    case "l": skip(10); break;
    case "J": skip(-30); break;
    case "L": skip(30); break;
    case "n":
    case "N":
      e.preventDefault();
      els.composerText.focus();
      break;
    case "[": stepSpeed(-1); break;
    case "]": stepSpeed(1); break;
  }
});

/* ---------- boot ---------- */

(function boot() {
  els.settingAutopause.checked = localStorage.getItem("autopause") !== "0";
  setSidebarCollapsed(localStorage.getItem("sidebarCollapsed") === "1");
  setTab(localStorage.getItem("mobileTab") || "chapters");
  setSpeed(parseFloat(localStorage.getItem("speed")) || 1);
  loadChapters({ keepSelection: false }).catch((err) => {
    els.centerEmpty.hidden = false;
    els.centerEmpty.querySelector("p").textContent = `Could not reach the server: ${err.message}`;
  });
  setInterval(poll, 5000);
})();
