/* Masterlog front end, part 8g: Masterlog 2.0 Play and DRM-free.
   Play: games installed on this PC (Steam, Heroic, Epic, GOG Galaxy, Xbox PC, EA app, Ubisoft Connect) start from
   Masterlog through their own launcher. DRM-free: your copy needs no launcher or online check (GOG and itch.io
   copies on their own, PCGamingWiki for the rest, and a switch in Modify that always wins). */
"use strict";

const installState = { games: {}, found: 0, t: 0, busy: false };
const STORE_NAME = { steam: "Steam", epic: "Epic Games", gog: "GOG", amazon: "Amazon Games", xbox: "Xbox app", ea: "EA app", ubisoft: "Ubisoft Connect" };
const VIA_NAME = { heroic: "Heroic", galaxy: "GOG Galaxy", epic: "Epic Games Launcher" };
async function loadInstalled(force) {
  if (!api?.installed || installState.busy || (!force && Date.now() - installState.t < 5 * 60e3)) return;
  installState.busy = true;
  const d = await Promise.resolve(api.installed(!!force)).catch(() => null);
  installState.busy = false;
  if (!d) return;
  const before = Object.keys(installState.games).sort().join("|");
  Object.assign(installState, { games: d.games || {}, found: d.found || 0, t: Date.now() });
  if (before !== Object.keys(installState.games).sort().join("|")) bgRender(true);
}
const installedOf = g => (g && !g.family && installState.games[g.name]) || [];
const PLAY_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M8 5.5v13a1 1 0 0 0 1.5.86l10.4-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>`;
function playTag(g, where) {
  const c = installedOf(g);
  if (!c.length) return "";
  return where === "row" ? `<span class="playtag row" role="button" tabindex="0" data-play="${g.id}" title="Installed · Play">${PLAY_SVG}</span>`
    : `<span class="playtag" role="button" data-play="${g.id}" title="Installed on this PC · Play">${PLAY_SVG}</span>`;
}
function playButtonHTML(g) {
  const c = installedOf(g);
  if (!c.length) return "";
  const label = copyLabel;
  return `<div class="playbar"><button type="button" class="playbtn" data-play="${g.id}" data-store="${esc(c[0].store)}">${PLAY_SVG}<span>Play</span></button>
    <small>${c.length > 1 ? `Installed with ${c.map((x, i) => `<button type="button" class="linkish ${i ? "" : "on"}" data-play="${g.id}" data-store="${esc(x.store)}">${esc(label(x))}</button>`).join(" · ")}` : `Installed with ${esc(label(c[0]))}`}${sessionLine(g)}</small></div>`;
}
/* "Steam via Heroic", or for an emulated game "PCSX2 (PlayStation 2 ROM)" */
const copyLabel = x => x.store === "emu" ? `${x.emulator || "an emulator"} (${x.system || "emulated"})` : `${STORE_NAME[x.store] || x.store}${VIA_NAME[x.via] && x.via !== x.store ? ` via ${VIA_NAME[x.via]}` : ""}`;
async function playGame(g, store) {
  noteUse("play");
  const c = installedOf(g);
  if (!c.length) return toast(`${g.name} isn't installed on this PC.`, "err");
  const pick = c.find(x => x.store === store) || c[0];
  if (pick.store === "emu" && pick.ready === false) return toast(`${pick.emulator || "The emulator"} for ${pick.system || "this system"} isn't set up yet. Install it with EmuDeck, then try again.`, "err");
  toast(`Starting ${g.name} with ${pick.store === "emu" ? pick.emulator || "its emulator" : STORE_NAME[pick.store] || pick.store}…`);
  const r = await Promise.resolve(api?.play(g.name, pick.store)).catch(e => ({ error: String(e) }));
  if (r?.error) { toast(r.error, "err"); loadInstalled(true); }
  else { noteLaunch(g.name); try { FX.play.open?.(); } catch {} if (r?.emulator) setTimeout(pollNowPlaying, 1500); }
}
// a capture listener, so pressing ▶ on a cover starts the game instead of opening its page
document.addEventListener("click", e => {
  const p = e.target.closest("[data-play]");
  if (!p) return;
  e.preventDefault(); e.stopPropagation();
  const g = findItem("game", p.dataset.play);
  if (g) playGame(g, p.dataset.store);
}, true);
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.(".playtag.row")) { e.preventDefault(); e.stopPropagation(); e.target.click(); }
}, true);
addEventListener("focus", () => loadInstalled());

/* ----- DRM-free ----- */
const DRM_STORE = { "Steam": /^steam$/i, "Epic Games": /^epic/i, "GOG": /^gog/i, "itch.io": /^itch/i, "Xbox PC": /^(microsoft store|xbox)/i, "EA": /^(ea app|origin)/i, "Ubisoft Connect": /^ubisoft/i };
function drmPrefs() { const d = state.settings.drm_free; return d && typeof d === "object" ? d : {}; }
function setDrm(name, v) {
  const all = { ...drmPrefs() };
  if (v === undefined || v === null) delete all[name]; else all[name] = v;
  state.settings.drm_free = all;
  api?.set_pref("drm_free", all);
}
/* why your copy counts as DRM-free, or "" when it doesn't; your own Yes/No in Modify always wins */
function drmFree(g) {
  if (!g || g.family || g.status === "Wishlist") return "";
  const m = drmPrefs()[g.name];
  return m === false ? "" : m === true ? "You marked it DRM-free" : drmAuto(g);
}
function drmAuto(g) {
  if (g.platform === "GOG") return "GOG copy: no launcher or online check needed";
  if (g.platform === "itch.io") return "itch.io copy: no launcher or online check needed";
  const f = factsOf(g), m = drmPrefs()[g.name];
  if (f.heroic?.runner === "gog") return "You own it on GOG: no launcher or online check needed";
  if ((f.sources || []).includes("itch")) return "You own it on itch.io";
  return typeof m === "string" ? `PCGamingWiki lists the ${m} version as DRM-free` : "";
}
const DRM_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="M7 11V8a5 5 0 0 1 9.6-2"/><rect x="4.5" y="11" width="15" height="10" rx="2" fill="currentColor"/></svg>`;
function drmTag(g, where) {
  const why = drmFree(g);
  if (!why) return "";
  return where === "row" ? `<span class="drmtag row" title="${esc(why)}">${DRM_SVG}DRM-free</span>` : `<span class="drmtag" title="DRM-free · ${esc(why)}">${DRM_SVG}DRM-FREE</span>`;
}
// PCGamingWiki's answer, kept when you open a game's Wiki tab (only for the store your copy is on)
const wikiBase = wikiHTML;
wikiHTML = (g, w) => {
  const free = w?.pcgw?.drm_free || [];
  if (g && free.length && !(g.name in drmPrefs())) {
    const mine = free.find(s => DRM_STORE[g.platform]?.test(s));
    if (mine) { setDrm(g.name, mine); setTimeout(() => bgRender(), 0); }
  }
  const html = wikiBase(g, w);
  return free.length ? `<p class="drmwiki">${DRM_SVG}<span>DRM-free on ${esc(free.join(", "))} (PCGamingWiki)</span></p>` + html : html;
};
// Modify: Auto / Yes / No, saved at once
const editBase = editHTML;
editHTML = (cat, item) => {
  const html = editBase(cat, item);
  if (cat !== "games" || !item || item.family || !state.canEdit) return html;
  const m = drmPrefs()[item.name], cur = m === true ? "yes" : m === false ? "no" : "auto";
  const auto = drmAuto(item);
  const sec = `<section class="mgroup mdrm"><h4>DRM-free</h4><div class="seg" role="group" aria-label="DRM-free">${[["auto", "Auto"], ["yes", "Yes"], ["no", "No"]].map(([v, l]) => `<button type="button" aria-pressed="${cur === v}" data-drmset="${v}">${l}</button>`).join("")}</div>
    <p class="fine">${cur === "auto" ? (auto ? `Auto: ${esc(auto)}.` : "Auto: GOG and itch.io copies count, and PCGamingWiki is checked when you open the Wiki tab.") : cur === "yes" ? "Shows the DRM-free badge everywhere." : "Never shows the DRM-free badge."}</p></section>`;
  return html.replace(`<section class="mgroup mtools">`, sec + `<section class="mgroup mtools">`);
};
document.addEventListener("click", e => {
  const b = e.target.closest("[data-drmset]");
  if (!b || !panelItem) return;
  const g = findItem(panelItem.kind, panelItem.id);
  if (!g) return;
  setDrm(g.name, { yes: true, no: false, auto: undefined }[b.dataset.drmset]);
  b.parentElement.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
  toast(b.dataset.drmset === "auto" ? "DRM-free: back to automatic." : b.dataset.drmset === "yes" ? `${g.name} marked DRM-free.` : `${g.name} won't show as DRM-free.`, "ok");
  bgRender();
});
