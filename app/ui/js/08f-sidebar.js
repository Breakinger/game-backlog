/* Masterlog front end, part 8f: Masterlog 2.0 sidebar view, a third way to see a list next to covers and list:
   a slim list of names in sections you can fold (favourites first, then by status, genre, platform or priority),
   and the picked game large beside it, with Play when it's installed. */
"use strict";

const SIDE_GROUPS = [["status", "Status"], ["genre", "Genre"], ["platform", "Platform"], ["priority", "Priority"], ["none", "A to Z"]];
const sideState = { sel: null };
function favorites() { const f = state.settings.favorites; return Array.isArray(f) ? f : []; }
const isFav = g => favorites().includes(g.name);
function toggleFav(g) {
  const f = favorites(), on = f.includes(g.name);
  state.settings.favorites = on ? f.filter(n => n !== g.name) : [...f, g.name];
  api?.set_pref("favorites", state.settings.favorites);
  toast(on ? `${g.name} taken out of Favourites.` : `${g.name} added to Favourites.`, "ok");
}
function sideGroupBy() {
  const g = state.settings.side_groups;
  return (g && typeof g === "object" ? g[state.view] : null) || (state.view === "backlog" || state.view === "wishlist" ? "priority" : "status");
}
function sideSections(list) {
  const by = sideGroupBy(), favs = new Set(favorites());
  const out = [], fav = list.filter(g => favs.has(g.name));
  if (fav.length) out.push({ key: "fav", title: "Favourites", items: fav, c: "#FFD43B" });
  if (by === "none") { out.push({ key: "all", title: "All games", items: list.slice().sort((a, b) => a.name.localeCompare(b.name)) }); return out; }
  const keyOf = g => by === "status" ? statusOf(g) : by === "priority" ? g.priority || "No priority" : by === "platform" ? (groupOf(g.platform) || plat(g.platform).label || g.platform || "Other")
    : (splitList(g.genre)[0] || "No genre").replace(/^\w/, c => c.toUpperCase());
  const m = new Map();
  for (const g of list) { const k = keyOf(g); if (!m.has(k)) m.set(k, []); m.get(k).push(g); }
  const order = by === "status" ? ["Playing", "Paused", "Library", "Second chance", "Completed", "Dropped", "Wishlist", "Family"] : by === "priority" ? [...Object.keys(PRIO_ORDER), "No priority"] : null;
  const keys = [...m.keys()].sort((a, b) => order ? (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99) || a.localeCompare(b) : m.get(b).length - m.get(a).length || a.localeCompare(b));
  for (const k of keys) out.push({ key: `${by}:${k}`, title: k, items: m.get(k), c: by === "status" ? STATUS_COLOR[k] : by === "priority" ? PRIO_LANE[k]?.c : null });
  return out;
}
function sideRow(g) {
  const inst = installedOf(g).length, sel = sideState.sel === g.id;
  return `<li class="srow ${sel ? "on" : ""} ${inst ? "inst" : ""} ${g.status === "Wishlist" ? "unowned" : ""}" data-sid="${g.id}" tabindex="${sel ? 0 : -1}" role="option" aria-selected="${sel}">
    <span class="sicon"><span class="art" data-kind="game" data-id="${g.id}"></span></span><span class="sname">${esc(g.name)}</span>${drmFree(g) ? `<i class="sdrm" title="DRM-free">${DRM_SVG}</i>` : ""}${inst ? `<i class="sinst" title="Installed">${PLAY_SVG}</i>` : ""}</li>`;
}
function sideHTML(list) {
  if (!list.find(g => g.id === sideState.sel)) sideState.sel = list[0]?.id ?? null;
  const closed = new Set(uiGet("side_closed", []));
  const secs = sideSections(list);
  return `<div class="sidev">
    <aside class="sidelist" aria-label="Games">
      <div class="sidetools"><label>Group by <select class="pick" id="sideGroup">${SIDE_GROUPS.map(([v, l]) => `<option value="${v}" ${sideGroupBy() === v ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <div class="sidescroll" role="listbox">${secs.map(s => `<details class="sgrp" data-sgrp="${esc(s.key)}" ${closed.has(s.key) ? "" : "open"} ${s.c ? `style="--c:${s.c}"` : ""}>
        <summary><span class="stitle">${esc(s.title)}</span><span class="scount">(${s.items.length})</span></summary><ul>${s.items.map(sideRow).join("")}</ul></details>`).join("")}</div>
    </aside>
    <section class="sidedetail" id="sideDetail">${sideDetailHTML(findItem("game", sideState.sel))}</section>
  </div>`;
}
function sideDetailHTML(g) {
  if (!g) return `<p class="empty">Pick a game on the left.</p>`;
  const f = factsOf(g), st = statusOf(g), p = plat(g.platform);
  const facts = [g.hours_text && ["Hours", g.hours_text], f.last_played && ["Last played", typeof f.last_played === "number" ? ago(f.last_played) : ago(String(f.last_played).slice(0, 10))],
    g.completed && ["Finished", fmtDate(g.completed)], g.score != null && ["Your score", scoreText(g.score)], g.genre && ["Genre", g.genre], g.developer && ["Made by", g.developer],
    f.achievements && ["Achievements", `${f.achievements.done} / ${f.achievements.total}`]].filter(Boolean);
  return `<div class="sdwrap" data-sdfor="${g.id}"><div class="sdhero" style="--accent:${p.accent}"><div class="sdcover">${caseHTML(g, { noLabel: true })}</div>
    <div class="sdtext"><h2>${esc(g.name)}</h2>
      <div class="sdpills"><span class="pill" style="--c:${STATUS_COLOR[st] || "#8F9BB3"}">${esc(st)}</span><span class="platpill" style="background:${p.chip};color:${p.chipText}">${esc(g.platform)}</span>${g.priority ? `<span class="pill" style="--c:${PRIO_LANE[g.priority]?.c}">${esc(g.priority)}</span>` : ""}${drmTag(g, "row")}</div>
      ${playButtonHTML(g)}
      <div class="sdbtns"><button type="button" class="ghost small" data-open="${g.id}" data-kind="game">Open page</button><button type="button" class="ghost small" data-fav="${g.id}">${isFav(g) ? "★ In Favourites" : "☆ Add to Favourites"}</button></div>
      ${facts.length ? `<dl class="sdfacts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>` : ""}
      ${friendsOnGameHTML(g)}
      ${g.notes ? `<p class="notes">${esc(g.notes)}</p>` : ""}
      <div class="sdscores" id="sdScores"></div>
      <section class="sdabout" id="sdAbout"><p class="loading"><span class="spinner"></span>Reading about it…</p></section></div></div>
    <div class="sdmore">
      <div class="sdshots" id="sdShots"></div>
      <section class="sddlc" id="sdDlc" hidden></section>
    </div></div>`;
}
/* the rest of the game's page, right here (2.2.3): what it's about, scores, a few pictures and its DLC, no extra click */
function sideDlcHTML(g, list) {
  if (!list?.length) return "";
  const marks = state.dlcMarks?.[g.name] || {};
  return `<h3>DLC <span class="count">${list.length}</span></h3><ul class="sddlcs">${list.slice(0, 12).map(d => `<li class="${d.major ? "major" : ""}">
      <span class="dl-art">${d.art ? `<img alt="" loading="lazy" src="${esc(d.art)}">` : ""}</span>
      <span class="dl-main"><b>${esc(shortDlc(g, d.name))}</b><small>${[d.major ? "Major expansion" : d.kind === "upgrade" ? "Upgrade / pass" : "", d.release, d.price].filter(Boolean).map(esc).join(" · ")}</small></span>
      ${marks[d.name] ? `<span class="owntag">Owned</span>` : d.url ? `<button type="button" class="linkish" data-url="${esc(d.url)}">Store</button>` : ""}</li>`).join("")}</ul>
    ${list.length > 12 ? `<button type="button" class="linkish" data-open="${g.id}" data-kind="game">All ${list.length} on its page</button>` : ""}`;
}
/* answers kept per game, so a re-render (sync, a status change) fills the pane at once instead of asking again */
const sideAsk = new Map();
function sideGet(g, what, call) {
  const k = `${g.id}:${what}`;
  if (!sideAsk.has(k)) { sideAsk.set(k, Promise.resolve().then(call).then(v => v ?? (sideAsk.delete(k), null), () => (sideAsk.delete(k), null))); if (sideAsk.size > 160) sideAsk.delete(sideAsk.keys().next().value); }
  return sideAsk.get(k);
}
function fillSideDetail(g) {
  if (!g || g.family) { const a = $("#sdAbout"); if (a) a.hidden = true; return; }
  const seq = fillSideDetail.seq = (fillSideDetail.seq || 0) + 1;
  const box = id => { const el = $(id); return el && fillSideDetail.seq === seq && el.closest("[data-sdfor]")?.dataset.sdfor === String(g.id) ? el : null; };
  sideGet(g, "about", () => api?.about(g)).then(a => {
    const el = box("#sdAbout"); if (!el) return;
    const text = a?.text || a?.long || "";
    el.innerHTML = text ? `<h3>About</h3>${paras(text, 3)}${a.long && a.text && a.long !== a.text ? `<details class="more"><summary>More</summary><div>${paras(a.long)}</div></details>` : ""}` : "";
    el.hidden = !text;
  }).catch(() => { const el = box("#sdAbout"); if (el) el.hidden = true; });
  sideGet(g, "scores", () => getRatings(g)).then(r => { const el = box("#sdScores"); if (el) el.innerHTML = r ? miniScoresHTML(r) : ""; }).catch(() => {});
  sideGet(g, "media", () => api?.media(g)).then(m => {
    const el = box("#sdShots"); if (!el) return;
    el.innerHTML = (m?.shots || []).slice(0, 4).map(s => `<img alt="" loading="lazy" decoding="async" src="${esc(s?.thumb || s?.full || s)}">`).join("");
  }).catch(() => {});
  sideGet(g, "dlcs", () => api?.dlcs(g)).then(d => { const el = box("#sdDlc"); if (!el) return; el.innerHTML = sideDlcHTML(g, d || []); el.hidden = !el.innerHTML; }).catch(() => {});
}
function sidePick(id, focus) {
  sideState.sel = +id;
  document.querySelectorAll(".srow.on").forEach(r => { r.classList.remove("on"); r.setAttribute("aria-selected", "false"); r.tabIndex = -1; });
  const row = document.querySelector(`.srow[data-sid="${id}"]`);
  if (row) { row.classList.add("on"); row.setAttribute("aria-selected", "true"); row.tabIndex = 0; if (focus) { row.focus({ preventScroll: true }); row.scrollIntoView({ block: "nearest" }); } }
  const d = $("#sideDetail");
  if (d) { const g = findItem("game", id); d.innerHTML = sideDetailHTML(g); activateArt(d); fillSideDetail(g); }
}
document.addEventListener("click", e => {
  const row = e.target.closest(".srow");
  if (row) return sidePick(row.dataset.sid);
  const fav = e.target.closest("[data-fav]");
  if (fav) { const g = findItem("game", fav.dataset.fav); if (g) { toggleFav(g); render(); } return; }
});
document.addEventListener("dblclick", e => { const row = e.target.closest(".srow"); if (row) { const g = findItem("game", row.dataset.sid); if (g && installedOf(g).length) playGame(g); else if (g) openPanel("game", g.id); } });
document.addEventListener("toggle", e => {
  const d = e.target;
  if (!d.matches?.(".sgrp")) return;
  const s = new Set(uiGet("side_closed", []));
  d.open ? s.delete(d.dataset.sgrp) : s.add(d.dataset.sgrp);
  uiSet("side_closed", [...s]);
}, true);
document.addEventListener("change", e => {
  if (e.target.id !== "sideGroup") return;
  const all = { ...(state.settings.side_groups || {}), [state.view]: e.target.value };
  state.settings.side_groups = all;
  api?.set_pref("side_groups", all);
  render();
});
// arrows move through the list, Enter opens the game's page
document.addEventListener("keydown", e => {
  const row = e.target.closest?.(".srow");
  if (!row) return;
  const rows = [...document.querySelectorAll(".sgrp[open] .srow")], i = rows.indexOf(row);
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); e.stopPropagation(); const n = rows[i + (e.key === "ArrowDown" ? 1 : -1)]; if (n) sidePick(n.dataset.sid, true); }
  else if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); openPanel("game", row.dataset.sid); }
}, true);
// a redraw (new data, a status change) keeps your place in the list
const renderBeforeSidebar = render;
render = () => { const s = $(".sidescroll")?.scrollTop; renderBeforeSidebar(); const n = $(".sidescroll"); if (n && s) n.scrollTop = s; if ($("#sideDetail [data-sdfor]")) fillSideDetail(findItem("game", sideState.sel)); };
