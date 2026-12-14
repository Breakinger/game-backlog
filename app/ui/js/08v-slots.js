/* Masterlog front end, part 8v: Playing slots on Home (2.5).
   The games you're on right now, each picked by you: Main quest (the big one: an RPG or a long story), Side quest
   (something short or chill) and Daily quest (a live-service game to jump into). Pick them with right-click →
   Playing slot, on a game's page, or with ⋯ on a card. An empty slot isn't shown; with none picked, Home starts with
   Recent games. Picks are kept by name, like your Game of the Year, so they follow you to your other PCs.
   Loaded after part 8u; same global scope. */
"use strict";

const SLOTS = [
  { k: "main", name: "Main quest", sub: "the big one", pick: "big game", color: "#FFC857",
    icon: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M2.5 20.5 9.4 9.2l3.7 5.7 2.1-3 6.3 8.6z"/><path fill="currentColor" d="M8.9 9.6V2.5l6.2 2.4-5.5 2.6v2.1z"/></svg>` },
  { k: "side", name: "Side quest", sub: "for chill time", pick: "small game", color: "#7FE0C2",
    icon: `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 10.5h11V15a4.5 4.5 0 0 1-4.5 4.5H9A4.5 4.5 0 0 1 4.5 15z"/><path d="M15.5 12h1.6a2.2 2.2 0 0 1 0 4.4h-1.8"/><path d="M8 3.5c-.9 1.1.9 1.9 0 3.2M11.6 3.5c-.9 1.1.9 1.9 0 3.2"/></svg>` },
  { k: "live", name: "Daily quest", sub: "ready to jump in", pick: "live service", color: "#C3A6FF",
    icon: `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><circle cx="12" cy="12" r="2.2" fill="currentColor" stroke="none"/><path d="M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2"/></svg>` },
];
const SLOT_MORE = `<svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>`;
const slotPicks = () => (state.settings.play_slots && typeof state.settings.play_slots === "object") ? state.settings.play_slots : {};

/* the game a slot holds: the same name, and the same platform when you have it on several */
function slotGame(k) {
  const p = slotPicks()[k];
  if (!p?.name) return null;
  const key = rankKey(p.name);
  const same = [...state.games, ...accountCopies()].filter(g => !g.family && rankKey(g.name) === key);
  return same.find(g => g.platform === p.platform) || same[0] || null;
}
/* which slot a game sits in ("" for none); any copy of it counts */
function slotOf(g) {
  if (!g || g.family || g.rerun) return "";
  const key = rankKey(g.name), picks = slotPicks();
  return SLOTS.find(s => picks[s.k]?.name && rankKey(picks[s.k].name) === key)?.k || "";
}
/* put a game in a slot ("" takes it out). A game sits in one slot at a time: moving it to a taken slot swaps the two. */
function setSlot(k, g) {
  if (!g || g.family || g.rerun) return;
  const all = { ...slotPicks() }, was = slotOf(g);
  if (!k) {
    if (!was) return;
    delete all[was];
  } else {
    if (was === k) return;
    const before = all[k];
    all[k] = { name: g.name, platform: g.platform || "" };
    if (was) { if (before) all[was] = before; else delete all[was]; }
  }
  state.settings.play_slots = all;
  api?.set_pref("play_slots", all);
  const s = SLOTS.find(x => x.k === (k || was));
  toast(k ? `${g.name} is your ${s.name} now.` : `${g.name} left ${s.name}.`, "ok");
  try { FX.play.save(); } catch {}
  paintSlotPicks(g);
  if (state.view === "home") { const v = $("#view"), y = v ? v.scrollTop : 0; render(); if (v) v.scrollTop = y; }
}

const slotHours = g => Math.max(+g.hours || 0, (factsOf(g).minutes || 0) / 60);
const fmtSlotHours = h => String(h >= 10 ? Math.round(h) : Math.round(h * 10) / 10);
/* how far along you are, against the game's usual length (IGDB's time to beat, or a guess from its genre) */
function slotProgress(g) {
  if (g.status === "Completed") return `<span>Finished${g.completed ? ` ${esc(daysAgoLabel(g.completed))}` : ""}</span>`;
  const h = slotHours(g), len = guessLength(g), left = Math.round(len - h);
  const text = !h ? `Not started · about <b>${len} h</b> long`
    : left > 0 ? `<b>${fmtSlotHours(h)} h</b> in · about <b>${left} h</b> left` : `<b>${fmtSlotHours(h)} h</b> in · past the usual length`;
  return `<span class="qbar"><i style="width:${Math.min(100, Math.round(h / len * 100))}%"></i></span><span>${text}</span>`;
}
function slotCardHTML(s, g) {
  const c = installedOf(g), t = playedAt(g), main = s.k === "main", genre = genresOf(g)[0];
  const play = c.length ? `<button type="button" class="playbtn${main ? "" : " mini"}" data-play="${g.id}" data-store="${esc(c[0].store)}">${PLAY_SVG}<span>Play</span></button>` : "";
  const details = `<button type="button" class="${c.length ? "ghost" : "primary"}${main ? "" : " small"}" data-open="${g.id}" data-kind="game">Details</button>`;
  const more = `<button type="button" class="icon more" data-slotmenu="${g.id}" title="Details, another slot, or empty this one" aria-label="More for ${esc(g.name)}">${SLOT_MORE}</button>`;
  const kicker = `<div class="quest-kicker ${s.k}">${s.icon}<b>${s.name}</b><span>${s.sub}</span></div>`;
  const last = t ? `last played ${ago(new Date(t))}` : "";
  const prog = s.k === "live" ? `<i class="dot"></i><span>${slotHours(g) ? `<b>${fmtSlotHours(slotHours(g))} h</b> played` : "Not played yet"}${last ? ` · ${last}` : ""}</span>` : slotProgress(g);
  const head = `<div class="quest-bg"></div><div class="quest-case">${caseHTML(g, { noLabel: true })}</div>`;
  if (main) {
    const p = plat(g.platform);
    const line = [`<span class="pill" style="background:${p.chip};color:${p.chipText}">${esc(g.platform || "No platform")}</span>`, genre ? `<span>${esc(genre)}</span>` : "",
      last ? `<span>${last[0].toUpperCase() + last.slice(1)}</span>` : ""].join("");
    return `<article class="quest main" data-id="${g.id}">${head}
      <div class="quest-body">${kicker}<h2>${esc(g.name)}</h2><div class="quest-line">${line}</div>
        <div class="quest-prog">${prog}</div><div class="quest-actions">${play}${details}${more}</div></div></article>`;
  }
  // a second line: a live-service game's latest update (what's new since you last jumped in), or when you last played
  const up = state.updated[g.name];
  const note = s.k === "live" && up ? `<span class="pill ${up.major ? "pill-major" : "pill-fresh"}">${esc(up.major || "Updated")}</span><span>${esc(up.title)}</span>`
    : s.k !== "live" && last ? `<span>${last[0].toUpperCase() + last.slice(1)}</span>` : "";
  return `<article class="quest compact ${s.k}" data-id="${g.id}">${head}
    <div class="quest-body">${kicker}<h3>${esc(g.name)}</h3><div class="quest-sub">${prog}</div>${note ? `<div class="quest-note">${note}</div>` : ""}</div>
    <div class="quest-actions">${play}${play && s.k === "live" ? "" : details}${more}</div></article>`;
}
/* the slots at the top of Home; nothing at all when none is picked */
function slotsHTML() {
  const picked = SLOTS.map(s => [s, slotGame(s.k)]).filter(([, g]) => g);
  if (!picked.length) return "";
  const hasMain = picked.some(([s]) => s.k === "main");
  return `<section class="quests n${picked.length}${hasMain ? " has-main" : ""}" id="quests" aria-label="Playing slots">${picked.map(([s, g]) => slotCardHTML(s, g)).join("")}</section>`;
}
function fillSlots() {
  const box = $("#quests");
  if (!box) return;
  box.querySelectorAll(".quest").forEach(card => {
    const g = findItem("game", card.dataset.id);
    if (!g) return;
    loadCover(g).then(uri => {
      const bg = card.querySelector(".quest-bg");
      if (bg) bg.style.backgroundImage = uri ? `url("${uri}")` : `linear-gradient(120deg, ${plat(g.platform).chip}, transparent)`;
    }).catch(() => {});
  });
}

/* the same choice in the right-click menu and on the game's page */
function slotSubHTML(g) {
  if (!g || g.family || g.rerun) return "";
  const cur = slotOf(g);
  return `<li class="has-sub" role="menuitem" tabindex="-1"><span>Playing slot</span><i>›</i><ul class="sub slotsub" role="menu">${SLOTS.map(s =>
    `<li role="menuitemradio" tabindex="-1" aria-checked="${cur === s.k}" data-act="slot:${s.k}"><span class="slotico" style="color:${s.color}">${s.icon}</span>${s.name} · ${s.pick}</li>`).join("")}
    <li role="menuitemradio" tabindex="-1" aria-checked="${!cur}" data-act="slot:">Not in a slot</li></ul></li>`;
}
function slotPickHTML(g) {
  if (!g || g.family || g.rerun) return "";
  const cur = slotOf(g);
  return `<div class="slotpick"><small>Playing slot</small>${SLOTS.map(s => `<button type="button" class="qs${cur === s.k ? " on" : ""}" style="--c:${s.color}" data-slotpick="${s.k}" data-id="${g.id}" title="${s.name}: your ${s.pick}${cur === s.k ? " (press again to empty it)" : ""}">${s.icon}<span>${s.name}</span></button>`).join("")}</div>`;
}
function paintSlotPicks(g) {
  const cur = slotOf(g);
  document.querySelectorAll(`[data-slotpick][data-id="${g.id}"]`).forEach(b => b.classList.toggle("on", b.dataset.slotpick === cur));
}
document.addEventListener("click", e => {
  const m = e.target.closest?.("[data-slotmenu]");
  if (m) {
    e.preventDefault();
    const g = findItem("game", m.dataset.slotmenu), r = m.getBoundingClientRect();
    if (g) ctxMenu(g, r.left, r.bottom + 4);
    return;
  }
  const p = e.target.closest?.("[data-slotpick]");
  if (p) {
    const g = findItem("game", p.dataset.id);
    if (g) setSlot(slotOf(g) === p.dataset.slotpick ? "" : p.dataset.slotpick, g);
  }
});
