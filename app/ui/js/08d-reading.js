/* Masterlog front end, part 8d: Masterlog 2.0 reading: reading runs (re-reads), pages, a bookmark, notes and a recap of
   what you read before the bookmark. Kept in Masterlog's shared settings ("reading"), so every PC has the same. */
"use strict";

const bookKey = b => `${b.name}|${b.author || ""}`;
const AWAY_DAYS = 14;    // back after this long: the book offers a recap first
function readingAll() { const r = state.settings.reading; return r && typeof r === "object" ? r : {}; }
function readingOf(b) { return readingAll()[bookKey(b)] || {}; }
function saveReading(b, patch) {
  const all = { ...readingAll() }, cur = { ...(all[bookKey(b)] || {}), ...patch };
  all[bookKey(b)] = cur;
  state.settings.reading = all;
  clearTimeout(saveReading.t); saveReading.t = setTimeout(() => api?.set_pref("reading", state.settings.reading), 300);
  return cur;
}
const todayISO = () => new Date().toISOString().slice(0, 10);
const pagesOf = (b, info) => readingOf(b).pages || info?.google?.pages || info?.openlibrary?.pages || null;
const openRun = r => (r.runs || []).find(x => !x.end);
/* yearly numbers for Read and Year in review: finished reads (first reads from the sheet's Finished date, re-reads from
   your reading runs) and pages (whole books finished that year, plus pages read in books you're still on) */
function readingYear(year) {
  const Y = String(year), all = readingAll();
  let rereads = 0, pages = 0;
  for (const b of state.books) {
    const r = all[bookKey(b)] || {}, runs = r.runs || [];
    const done = runs.filter(x => (x.end || "").startsWith(Y) && x.status !== "dropped");
    const firstThisYear = (b.finished || "").startsWith(Y);
    rereads += done.filter(x => x.n > 1).length;
    const reads = Math.max(done.length, firstThisYear ? 1 : 0);
    pages += reads * (r.pages || 0);
    const cur = openRun(r);
    if (cur && (cur.start || "").startsWith(Y) && r.page) pages += Math.min(r.page, r.pages || r.page);
  }
  return { rereads, pages };
}
function relDays(t) { return t ? Math.floor((Date.now() - t) / 864e5) : null; }

function readingHTML(b) {
  const r = readingOf(b), runs = r.runs || [], cur = openRun(r), pages = r.pages || "", page = r.page || "";
  const pct = r.page && r.pages ? Math.min(100, Math.round(r.page / r.pages * 100)) : null;
  const away = relDays(r.t), back = b.status === "Reading" && r.page && away != null && away >= AWAY_DAYS;
  const runLine = x => `<li><b>${x.n > 1 ? `Re-read ${x.n - 1}` : "First read"}</b> ${x.start ? `from ${fmtDate(x.start)}` : ""} ${x.end ? `to ${fmtDate(x.end)}${x.status === "dropped" ? " (stopped)" : ""}` : "<em>reading now</em>"}${x.days ? ` · ${x.days} days` : ""}</li>`;
  return `<section class="reading" id="readingBox" data-book="${b.id}">
    ${back ? `<div class="welcomeback"><b>Welcome back.</b> It's been ${away} days since you were on page ${r.page}. <button type="button" class="primary small" data-recap>What happened so far</button></div>` : ""}
    <h3>Reading</h3>
    <div class="bmark">
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="currentColor" d="M6 2h12a1 1 0 0 1 1 1v19l-7-4-7 4V3a1 1 0 0 1 1-1"/></svg>
      <label>Page <input type="number" min="0" name="page" value="${page}" inputmode="numeric"></label>
      <label>of <input type="number" min="1" name="pages" value="${pages}" placeholder="?" inputmode="numeric"></label>
      <button type="button" class="ghost small" data-bmsave>Save bookmark</button>
      ${r.t ? `<small>Saved ${ago(new Date(r.t))}</small>` : ""}
    </div>
    ${pct != null ? `<div class="rprog"><span style="width:${pct}%"></span></div><small class="fine">${pct}% read · ${Math.max(0, r.pages - r.page)} pages to go</small>` : ""}
    <label class="bnote">A note about where you are (optional, it shows in the recap)<textarea name="note" rows="2" placeholder="Paul and Jessica just escaped into the desert…"></textarea></label>
    <div class="row"><button type="button" class="ghost small" data-recap>What happened so far</button>
      ${cur ? `<button type="button" class="ghost small" data-rundone>Finished this read</button><button type="button" class="linkish" data-runstop>Stopped reading</button>`
        : `<button type="button" class="ghost small" data-runstart>${runs.length || b.status === "Read" ? "Start a re-read" : "Start reading"}</button>`}</div>
    ${(r.notes || []).length ? `<details class="bnotes"><summary>Your notes (${r.notes.length})</summary><ul>${r.notes.slice().reverse().map((n, i) => `<li><b>p. ${n.page || "?"}</b> ${esc(n.text)} <small>${fmtDate(new Date(n.t).toISOString().slice(0, 10))}</small> <button type="button" class="linkish" data-noterm="${r.notes.length - 1 - i}">Remove</button></li>`).join("")}</ul></details>` : ""}
    ${runs.length ? `<details class="bruns" ${runs.length > 1 ? "open" : ""}><summary>Reads (${runs.length})</summary><ul>${runs.map(runLine).join("")}</ul></details>` : ""}
    <div id="recapBox"></div>
  </section>`;
}
/* the book's own page count, when you haven't typed one: Google Books or Open Library */
function fillPages(b) {
  Promise.resolve(api?.book_info(b)).then(info => {
    const n = pagesOf(b, info), box = $("#readingBox");
    if (!n || !box || +box.dataset.book !== b.id) return;
    const inp = box.querySelector("[name=pages]");
    if (inp && !inp.value) { inp.value = n; inp.title = "From Google Books or Open Library. Change it if your edition differs."; }
    if (!readingOf(b).pages) saveReading(b, { pages: n });
  }).catch(() => {});
}
function startRun(b, status) {
  const r = readingOf(b), runs = [...(r.runs || [])];
  if (openRun(r)) return r;
  runs.push({ n: runs.length + (b.status === "Read" && !runs.length ? 2 : 1), start: todayISO() });
  return saveReading(b, { runs, page: status === "fresh" ? 0 : r.page || 0, t: Date.now() });
}
function endRun(b, how) {
  const r = readingOf(b), runs = (r.runs || []).map(x => ({ ...x }));
  const cur = runs.find(x => !x.end);
  if (!cur) return r;
  cur.end = todayISO(); cur.status = how;
  cur.days = Math.max(1, Math.round((parseDate(cur.end) - parseDate(cur.start)) / 864e5) + 1);
  return saveReading(b, { runs, page: how === "done" ? r.pages || r.page : r.page, t: Date.now() });
}
async function showRecap(b) {
  const box = $("#recapBox");
  if (!box) return;
  const r = readingOf(b);
  box.innerHTML = `<p class="loading"><span class="spinner"></span>Looking up the story so far…</p>`;
  const earlier = b.series ? state.books.filter(x => x.series === b.series && x.id !== b.id && (x.number || 0) < (b.number || 0) && (x.status === "Read" || (readingOf(x).runs || []).some(y => y.end))).sort(bySeries) : [];
  const res = await Promise.resolve(api?.book_recap({ name: b.name, author: b.author }, r.page || 0, r.pages || 0, earlier.map(x => ({ name: x.name, author: x.author })))).catch(e => ({ error: String(e) }));
  if (!$("#recapBox") || +$("#readingBox")?.dataset.book !== b.id) return;
  const notes = (r.notes || []).filter(n => !r.page || (n.page || 0) <= r.page);
  const para = t => esc(t).split(/\n{2,}/).map(x => `<p>${x}</p>`).join("");
  box.innerHTML = `<div class="recap"><h4>Previously${r.page ? `, up to page ${r.page}` : ""}</h4>
    ${notes.length ? `<div class="rnotes"><b>Your notes</b><ul>${notes.map(n => `<li><b>p. ${n.page || "?"}</b> ${esc(n.text)}</li>`).join("")}</ul></div>` : ""}
    ${(res?.previously || []).map(p => `<div class="rprev"><b>Earlier in the series: ${esc(p.book)}</b>${para(p.text)}</div>`).join("")}
    ${(res?.parts || []).length ? `<div class="rplot">${res.parts.map(p => `${p.title ? `<h5>${esc(p.title)}</h5>` : ""}${para(p.text)}`).join("")}
      <p class="fine">From Wikipedia's plot summary, cut off a little before page ${r.page} of ${r.pages} so it doesn't run ahead of you. Summaries don't follow the book page by page, so it can be a touch behind. ${res.url ? `<button type="button" class="linkish" data-url="${esc(res.url)}">Wikipedia</button>` : ""}</p></div>` : ""}
    ${res?.none ? `<p class="muted">${esc(res.none)}</p>` : ""}${res?.error ? `<p class="muted">Couldn't reach Wikipedia just now (${esc(res.error)}).</p>` : ""}
    ${!notes.length && !(res?.parts || []).length && !(res?.previously || []).length ? `<p class="fine">Tip: leave a short note with each bookmark, and next time the recap starts with your own words.</p>` : ""}</div>`;
}
document.addEventListener("click", e => {
  const box = e.target.closest("#readingBox");
  if (!box) return;
  const b = state.books.find(x => x.id === +box.dataset.book);
  if (!b) return;
  const redraw = () => { const y = $("#pbody")?.scrollTop; showPanelTab("overview"); if ($("#pbody")) $("#pbody").scrollTop = y; };
  if (e.target.closest("[data-bmsave]")) {
    const page = +box.querySelector("[name=page]").value || 0, pages = +box.querySelector("[name=pages]").value || null, note = box.querySelector("[name=note]").value.trim();
    const r = readingOf(b), notes = [...(r.notes || [])];
    if (note) notes.push({ page, text: note.slice(0, 600), t: Date.now() });
    if (!openRun(r) && page) startRun(b);
    saveReading(b, { page, ...(pages ? { pages } : {}), notes, t: Date.now() });
    toast(`Bookmark saved: page ${page}${pages ? ` of ${pages}` : ""}.`, "ok");
    if (b.status !== "Reading" && b.status !== "Read" && state.canEdit && page) saveEdit("books", b, { status: "Reading" }, true);
    return redraw();
  }
  if (e.target.closest("[data-recap]")) return showRecap(b);
  if (e.target.closest("[data-runstart]")) { startRun(b, "fresh"); if (state.canEdit && b.status !== "Reading") saveEdit("books", b, { status: "Reading" }, true); return redraw(); }
  if (e.target.closest("[data-rundone]")) { endRun(b, "done"); toast(`Finished ${b.name}. Nice.`, "party"); if (state.canEdit && b.status !== "Read") saveEdit("books", b, { status: "Read" }, true); return redraw(); }
  if (e.target.closest("[data-runstop]")) { endRun(b, "dropped"); return redraw(); }
  const rm = e.target.closest("[data-noterm]");
  if (rm) { const notes = [...(readingOf(b).notes || [])]; notes.splice(+rm.dataset.noterm, 1); saveReading(b, { notes }); return redraw(); }
});
// the reading box sits under the book's overview
const bookOverviewBase = bookOverviewHTML;
bookOverviewHTML = b => { setTimeout(() => { fillPages(b); const r = readingOf(b); if (b.status === "Reading" && r.page && relDays(r.t) >= AWAY_DAYS) showRecap(b); }, 0); return readingHTML(b) + bookOverviewBase(b); };
// changing a book's status starts or ends a read
const saveEditBase = saveEdit;
saveEdit = async (cat, item, changes, quiet) => {
  if (cat === "books" && changes?.status) {
    if (changes.status === "Reading") startRun(item, "fresh");
    if (changes.status === "Read" && openRun(readingOf(item))) endRun(item, "done");
  }
  return saveEditBase(cat, item, changes, quiet);
};
// the open book's page shows your bookmark like a ribbon
const bookPageBase = bookPageHTML;
bookPageHTML = b => { const r = readingOf(b); return bookPageBase(b) + (r.page ? `<p class="ribbon">Bookmark: page ${r.page}${r.pages ? ` of ${r.pages}` : ""}</p>` : ""); };
