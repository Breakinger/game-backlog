/* Masterlog front end, part 8t: Masterlog 2.3 Modding.
   A tab of its own after Backlog: the games you're modding (modded runs, Modded games, and mod manager profiles found
   on this PC), the mod managers (found by Scan this PC, or added by you), the mod sites, modpacks (yours, and popular
   ones for games you own), and Emulation (EmuDeck and every emulator it supports, plus sites you add yourself).
   Masterlog never downloads mods, modpacks, emulators or ROMs: the manager, site or EmuDeck does. */
"use strict";

const MOD_VIEWS = ["modding", "modpacks", "modemu", "modretro"];
const modS = { data: null, busy: false, t: 0, packs: null, packsBusy: false, packFilter: "all", pf: { game: "", tool: "", lo: 0, hi: 9 }, icons: new Map(), page: null };
const modTabs = () => `<nav class="subtabs" role="tablist" aria-label="Modding">${[["modding", "Overview"], ["modpacks", "Modpacks"], ["modemu", "Emulation"], ["modretro", "Retro Bay"]].map(([v, l]) =>
  `<button class="subtab" data-view="${v}" role="tab" aria-selected="${state.view === v}">${l}</button>`).join("")}</nav>`;
const MOD_TOOL_NAME = { vortex: "Vortex", mo2: "Mod Organizer 2", wabbajack: "Wabbajack", r2modman: "r2modman", curseforge: "CurseForge", modrinth: "Modrinth App", prism: "Prism Launcher" };
const PACK_SOURCE = { wabbajack: "Wabbajack", nexus: "Nexus collection", thunderstore: "Thunderstore", modrinth: "Modrinth" };

/* our own data arrived: draw the Modding view again right away (keeping the scroll), unless a form is open */
function modRepaint() {
  if (!MOD_VIEWS.includes(state.view) || state.catalog !== "games") return;
  if ($("#modAppForm")) return bgRender(true);
  const v = $("#view"), y = v.scrollTop;
  render();
  v.scrollTop = y;
}
async function loadModding(force) {
  if (!api?.mod_overview || modS.busy) return modS.data;
  if (!force && modS.data && Date.now() - modS.t < 5 * 60e3) return modS.data;
  modS.busy = true;
  if (force) paintModScan(true);
  const d = await Promise.resolve(api.mod_overview(!!force)).catch(e => ({ error: String(e) }));
  modS.busy = false;
  if (d) { modS.data = d; modS.t = Date.now(); }
  modRepaint();
  if (force && d && !d.error) toast(`Scan done: ${(d.tools || []).filter(t => t.installed && !t.custom).length} mod managers and ${(d.profiles || []).length} mod setups on this PC.`, "ok");
  return modS.data;
}
function paintModScan(on) { const b = $("#modScan"); if (b) { b.disabled = on; b.innerHTML = on ? `<span class="spinner"></span> Scanning…` : "⟳ Scan this PC"; } }

/* ----- logos: fetched once by the Python side (from the app or its site), kept on this PC ----- */
function monoOf(name) {
  const w = String(name || "?").replace(/[^A-Za-z0-9 ]/g, " ").trim().split(/\s+/);
  return (w.length > 1 ? w[0][0] + w[1][0] : (w[0] || "?").slice(0, 2)).toUpperCase();
}
function logoHTML(kind, key, name, cls = "mlogo") {
  const k = `${kind}:${key}`, uri = modS.icons.get(k);
  return `<span class="${cls}${uri ? " has" : ""}" data-logo="${esc(k)}" aria-hidden="true">${uri ? `<img alt="" src="${uri}">` : `<b>${esc(monoOf(name))}</b>`}</span>`;
}
const logoWaits = new Set();
function fillLogos(root) {
  if (!api?.mod_icon || !root) return;
  root.querySelectorAll("[data-logo]:not(.has)").forEach(el => {
    const k = el.dataset.logo;
    if (modS.icons.has(k)) { const u = modS.icons.get(k); if (u) { el.innerHTML = `<img alt="" src="${u}">`; el.classList.add("has"); } return; }
    if (logoWaits.has(k)) return;
    logoWaits.add(k);
    const [kind, ...rest] = k.split(":");
    Promise.resolve(api.mod_icon(kind, rest.join(":"))).catch(() => null).then(u => {
      logoWaits.delete(k);
      modS.icons.set(k, u || null);
      if (u) document.querySelectorAll(`[data-logo="${CSS.escape(k)}"]`).forEach(x => { x.innerHTML = `<img alt="" src="${u}">`; x.classList.add("has"); });
    });
  });
}

/* ----- the games you're modding ----- */
const gameNamed = n => state.games.find(g => g.name === n) || (n ? state.games.find(g => rankKey(g.name) === rankKey(n)) : null);
function moddedGames() {
  const out = new Map(), now = Date.now() / 1000;
  const add = (g, k) => {
    if (!g || g.status === "Wishlist") return null;
    const e = out.get(g.name) || { g, profiles: [], runs: [], apps: [], score: 0 };
    out.set(g.name, e);
    e.score = Math.max(e.score, k);
    return e;
  };
  for (const p of state.plays) {
    if (p.kind !== "Modded" || !RUN_LIVE.has(p.state)) continue;
    const e = add(gameNamed(p.game), p.state === "Playing" ? 90 : p.state === "Paused" ? 60 : 40);
    if (e) e.runs.push(p);
  }
  for (const g of state.games) if (g.type === "Modded" && ["Playing", "Paused"].includes(statusOf(g))) add(g, statusOf(g) === "Playing" ? 80 : 50);
  for (const p of modS.data?.profiles || []) {
    if (!p.library) continue;
    const g = gameNamed(p.library), recent = p.last && now - p.last < 120 * 86400;
    const e = out.get(g?.name) || (recent || ["Playing", "Paused"].includes(statusOf(g || {})) ? add(g, 30) : null);
    if (e) { e.profiles.push(p); if (p.last) e.score = Math.max(e.score, 30 + Math.max(0, 40 - (now - p.last) / 86400)); }
  }
  for (const t of modS.data?.tools || []) if (t.custom) for (const n of t.games || []) { const e = add(gameNamed(n), 35); if (e) e.apps.push(t); }
  const last = g => Math.max(playedAt(g) || 0, ...(out.get(g.name)?.profiles || []).map(p => (p.last || 0) * 1000));
  return [...out.values()].sort((a, b) => b.score - a.score || last(b.g) - last(a.g));
}
function setupOf(e) {
  const p = e.profiles[0], r = e.runs[0], a = e.apps[0];
  const tool = p ? p.tool : a ? a.id : null;
  const tname = p ? (MOD_TOOL_NAME[p.tool] || p.manager) : a ? a.name : "";
  return { p, r, a, tool, tname, profile: p ? p.profile : r?.run_for || "", mods: p?.mods || 0 };
}
function runText(r) { return r ? `${r.kind} run${r.run_for ? ` · ${r.run_for}` : ""}` : ""; }
function modCardHTML(e, sel) {
  const s = setupOf(e), g = e.g;
  const tag = e.runs.some(r => r.state === "Playing") || statusOf(g) === "Playing" ? ["PLAYING", ""] : e.runs.some(r => r.state === "Paused") || statusOf(g) === "Paused" ? ["PAUSED", ""]
    : e.runs.some(r => r.state === "Planned") ? ["LINED UP", "idle"] : g.type === "Live service" ? ["LIVE SERVICE", ""] : ["MOD SETUP", "idle"];
  const line2 = [s.mods ? `${s.mods.toLocaleString()} mods` : "", s.p?.last ? `changed ${daysAgoLabel(new Date(s.p.last * 1000).toISOString().slice(0, 10))}` : ""].filter(Boolean).join(" · ");
  return `<button type="button" class="modg ${sel ? "sel" : ""}" data-modpage="${esc(g.name)}" aria-label="${esc(g.name)}: mod page">
    <span class="mgart"><span class="art" data-kind="game" data-id="${g.id}"></span><i class="mtag ${tag[1]}">${tag[0]}</i>${s.tool ? `<span class="mmgr">${logoHTML("tool", s.tool, s.tname, "mlogo xs")}${esc(s.tname)}</span>` : ""}</span>
    <b>${esc(g.name)}</b><small>${esc(runText(e.runs[0]) || s.profile || "Modded")}</small>${line2 ? `<small>${esc(line2)}</small>` : ""}</button>`;
}
function modHeroHTML(e) {
  if (!e) return `<section class="mhero empty"><div><div class="mkick"><i></i>Modding</div><h1>Nothing modded yet</h1>
    <p class="fine">Scan this PC to find your mod managers and their profiles, or add a Modded run to a game. Games you mod show up here with a Play modded button.</p>
    <div class="mbtns"><button class="primary" id="modScanHero" data-modscan>⟳ Scan this PC</button></div></div></section>`;
  const s = setupOf(e), g = e.g, chips = [];
  if (s.p) chips.push(`<span class="modchip">${logoHTML("tool", s.p.tool, s.tname, "mlogo xs")}${esc(s.tname)}${s.profile ? ` · ${esc(s.profile)}` : ""}</span>`);
  if (s.a && !s.p) chips.push(`<span class="modchip">${logoHTML("tool", s.a.id, s.a.name, "mlogo xs")}${esc(s.a.name)}</span>`);
  if (s.mods) chips.push(`<span class="modchip plain">${s.mods.toLocaleString()} mods</span>`);
  if (s.p?.detail && !/^(enabled mods|active plugins)$/.test(s.p.detail)) chips.push(`<span class="modchip plain">${esc(s.p.detail)}</span>`);
  if (playedAt(g)) chips.push(`<span class="modchip plain">Last played ${esc(daysAgoLabel(new Date(playedAt(g)).toISOString().slice(0, 10)))}</span>`);
  const sub = [runText(e.runs[0]), g.hours_text ? `${g.hours_text} hours` : ""].filter(Boolean).join(" · ");
  return `<section class="mhero" data-hero="${esc(g.name)}"><div class="mhero-bg" id="modHeroBg"></div>
    <span class="mcap"><span class="art" data-kind="game" data-id="${g.id}"></span></span>
    <div><div class="mkick"><i></i>Modding now</div><h1>${esc(g.name)}</h1>${sub ? `<div class="msub">${esc(sub)}</div>` : ""}
      <div class="modchips">${chips.join("")}</div>
      <div class="mbtns">${playModBtn(e)}${s.p || s.a ? `<button class="ghost" data-modtool="${esc(s.p ? s.p.tool : s.a.id)}">Open ${esc(s.tname)}</button>` : ""}${installedOf(g).length ? `<button class="ghost" data-play="${g.id}">Play vanilla</button>` : ""}<button class="ghost" data-modpage="${esc(g.name)}">Mod page</button></div></div></section>`;
}
function playModBtn(e, pid) {
  const s = setupOf(e);
  if (!s.p && !s.a) return `<button class="primary mplay" data-modscan>⟳ Find its mod setup</button>`;
  return `<button class="primary mplay" data-modplay="${esc(e.g.name)}" ${pid || s.p ? `data-pid="${esc(pid || s.p.id)}"` : ""}>${PLAY_SVG}<span>Play modded</span></button>`;
}

/* ----- tools, sites, emulators ----- */
function toolCardHTML(t) {
  const win = modS.data?.windows;
  const acts = t.installed ? `<button class="primary small" data-modtool="${esc(t.id)}">Launch</button>${t.custom ? `<button class="ghost small" data-modedit="${esc(t.id)}">Edit</button>` : ""}`
    : t.custom ? `<button class="ghost small" data-modedit="${esc(t.id)}">Fix path</button>`
      : `<button class="primary small" data-url="${esc(t.get)}">Get it</button>${win ? `<button class="ghost small" data-modlocate="${esc(t.id)}" title="It's on this PC somewhere Masterlog didn't look">Find it</button>` : `<button class="ghost small" data-url="${esc(t.site)}">Website</button>`}`;
  const uses = (modS.data?.profiles || []).filter(p => p.tool === t.id);
  const games = [...new Set(uses.map(p => p.library || p.game))];
  const usesLine = t.custom ? (t.games || []).join(", ") : uses.length ? `${games.slice(0, 2).join(", ")}${games.length > 2 ? ` +${games.length - 2}` : ""} · ${uses.length} ${uses.length === 1 ? "setup" : "setups"}` : "";
  return `<div class="mt" style="--c:${esc(t.color || "#445")}">${logoHTML("tool", t.id, t.name, "mlogo big")}<div class="mthumb"><span class="mst ${t.installed ? "on" : ""}">${t.custom ? "Your app" : t.installed ? (t.set_by_you ? "Found by you" : "Installed") : "Not installed"}</span></div>
    <div class="mbody"><b>${esc(t.name)}</b>${t.by ? `<small>by ${esc(t.by)}</small>` : ""}<small>${esc(t.about)}</small>${usesLine ? `<span class="muses">${esc(usesLine)}</span>` : ""}</div>
    <div class="macts">${acts}</div></div>`;
}
function siteCardHTML(s) {
  return `<button type="button" class="ms" style="--c:${esc(s.color)}" data-url="${esc(s.url)}">${logoHTML("site", s.id, s.name, "mlogo lmid")}<b>${esc(s.name)}</b><small>${esc(s.about)}</small><span class="mlink">Open ↗</span></button>`;
}
function emuCardHTML(x, small) {
  return `<div class="memu ${x.installed ? "on" : "off"}">${logoHTML("emu", x.id, x.name, "mlogo lmid")}<b title="${esc(x.name)}">${esc(x.name)}</b><small>${esc(x.systems)}</small>
    ${small ? "" : x.installed ? `<button class="ghost small" data-emulaunch="${esc(x.id)}">Launch</button>` : `<button class="ghost small" data-emudeck>Get with EmuDeck</button>`}</div>`;
}
function emuDeckCardHTML(ed) {
  const where = ed.root ? `Found at ${ed.root}${ed.roms ? ` · ${ed.roms} ROMs, ${ed.matched} in your library` : ""}` : "EmuDeck's Emulation folder wasn't found on this PC.";
  return `<div class="med">${logoHTML("emudeck", "emudeck", "EmuDeck", "mlogo lmid")}<div><b>EmuDeck</b><small>${esc(where)}</small></div>
    <small class="medn">Emulators install and update through EmuDeck. Masterlog never downloads emulators, ROMs or BIOS files.</small>
    <div class="macts"><button class="primary small" data-emudeck>${ed.installed ? "Open EmuDeck" : "Get EmuDeck"}</button><button class="ghost small" data-modgo="modemu">All emulators</button></div></div>`;
}

/* ----- views ----- */
function moddingHTML() {
  const d = modS.data;
  if (!d) { loadModding(); return `${modTabs()}<div class="mwrap"><div class="news-loading"><span class="spinner"></span> Looking for mod managers on this PC…</div></div>`; }
  const list = moddedGames(), tools = d.tools || [], emus = d.emudeck?.emulators || [];
  const inst = tools.filter(t => t.installed && !t.custom).length, on = emus.filter(x => x.installed);
  const sorted = [...tools.filter(t => t.installed), ...tools.filter(t => !t.installed)];
  return `${modTabs()}<div class="mwrap">${d.error ? `<p class="fine warnline">${esc(d.error)}</p>` : ""}${modHeroHTML(list[0])}
    ${list.length ? `<div class="mh"><h2>Being modded</h2><span class="count">${list.length} ${list.length === 1 ? "game" : "games"}</span><span class="mmore">From Modded runs, Modded games and mod manager setups on this PC</span></div>
    <div class="modrow mgames">${list.slice(0, 12).map((e, i) => modCardHTML(e, i === 0)).join("")}</div>` : ""}
    <div class="mh"><h2>Mod managers</h2><span class="count">${inst} on this PC${d.t ? ` · scanned ${esc(agoText(d.t))}` : ""}</span><span class="mmore"><button class="ghost small" id="modScan" data-modscan>⟳ Scan this PC</button><button class="ghost small" data-modadd>+ Add your own</button></span></div>
    <div class="modrow modtools">${sorted.map(toolCardHTML).join("")}<button type="button" class="madd" data-modadd><span class="mplus">+</span><b>Add your own</b><small>Any mod manager or launcher, like a game's own mod tool</small></button></div>
    ${d.windows ? "" : `<p class="fine">Vortex, Mod Organizer 2 and Wabbajack run on Windows only, so they aren't listed here.</p>`}
    <div class="mh"><h2>Mod sites</h2><span class="count">${(d.sites || []).length}</span></div>
    <div class="modrow msites">${(d.sites || []).map(siteCardHTML).join("")}</div>
    <div class="mh"><h2>Emulation</h2><span class="count">${on.length} of ${emus.length} emulators installed</span><span class="mmore"><button class="ghost small" data-modgo="modemu">See all</button></span></div>
    <div class="memustrip">${emuDeckCardHTML(d.emudeck || {})}<div class="modrow memus">${on.map(x => emuCardHTML(x, true)).join("")}${emus.length > on.length ? `<button type="button" class="memu mcardmore" data-modgo="modemu"><span class="mlogo lmid"><b>+${emus.length - on.length}</b></span><b>${emus.length - on.length} more</b><small>Get with EmuDeck</small></button>` : ""}</div></div>
  </div>`;
}
function agoText(t) {
  const m = Math.round((Date.now() / 1000 - t) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
}
function fmtSize(b) { return !b ? "" : b >= 1e9 ? `${(b / 1e9).toFixed(b >= 1e10 ? 0 : 1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`; }
function yourPacks() {
  const d = modS.data || {}, out = [];
  for (const p of d.profiles || []) out.push({ mine: true, kind: "profile", name: p.profile, game: p.library || p.game, tool: p.tool, mods: p.mods, detail: /^(enabled mods|active plugins)$/.test(p.detail || "") ? "" : p.detail, p });
  for (const g of state.games) if (g.type === "Modded" && !out.some(x => x.game === g.name)) out.push({ mine: true, kind: "row", name: g.name, game: g.name, g, detail: g.notes || "" });
  return out;
}
function packHTML(x) {
  const g = x.g || gameNamed(x.game);
  const tool = x.tool || x.via, tname = MOD_TOOL_NAME[tool] || (x.source ? PACK_SOURCE[x.source] : "");
  const art = webLink(x.image) ? `<img alt="" loading="lazy" referrerpolicy="no-referrer" src="${esc(x.image)}">` : g ? `<span class="art" data-kind="game" data-id="${g.id}"></span>` : `<span class="mlogo big"><b>${esc(monoOf(x.name))}</b></span>`;
  const stats = [x.mine ? (x.kind === "row" ? "In your library" : "On this PC") : "", x.mods ? `${x.mods.toLocaleString()} mods` : "", fmtSize(x.size), x.likes ? `${x.likes.toLocaleString()} ${x.source === "nexus" ? "endorsements" : "ratings"}` : "", x.downloads ? `${(x.downloads / 1000).toFixed(x.downloads > 1e6 ? 0 : 1)}k downloads` : ""].filter(Boolean);
  const toolOn = (modS.data?.tools || []).find(t => t.id === tool && t.installed);
  let acts;
  if (x.mine && x.kind === "profile") acts = `${x.p.library ? `<button class="primary small" data-modplay="${esc(x.p.library)}" data-pid="${esc(x.p.id)}">${PLAY_SVG}<span>Play</span></button>` : ""}${toolOn ? `<button class="ghost small" data-modtool="${esc(tool)}">Open in ${esc(tname)}</button>` : ""}`;
  else if (x.mine) acts = `<button class="primary small" data-open="${g?.id}" data-kind="game">Details</button>`;
  else acts = `<button class="primary small" data-url="${esc(webLink(x.url))}" title="Opens its page, where ${esc(MOD_TOOL_NAME[x.via] || "its app")} installs it">Get with ${esc(MOD_TOOL_NAME[x.via] || "its app")}</button>${toolOn ? `<button class="ghost small" data-modtool="${esc(x.via)}">Open ${esc(MOD_TOOL_NAME[x.via])}</button>` : ""}`;
  return `<div class="mp ${x.mine ? "mown" : ""}"><span class="mpart">${art}${tname ? `<span class="mvia">${tool && MOD_TOOL_NAME[tool] ? logoHTML("tool", tool, tname, "mlogo xs") : ""}${esc(tname)}</span>` : ""}</span>
    <div class="mpbody"><b>${esc(x.name)}</b><span class="mpg">${esc(x.game || "")}</span>${x.about || x.detail ? `<small>${esc(String(x.about || x.detail).slice(0, 180))}</small>` : ""}
      ${stats.length ? `<div class="mpstat">${stats.map(esc).join(" · ")}</div>` : ""}<div class="macts">${acts}</div></div></div>`;
}
/* Modpacks filters: show, game, launcher and a two-handle mod count slider (stops grow, since packs run from 10 to 3,000+ mods) */
const PACK_STOPS = [0, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000];
const packTool = x => x.tool || x.via || "";
const stopText = i => i >= PACK_STOPS.length - 1 ? "any" : PACK_STOPS[i].toLocaleString();
function packCountOk(x) {
  const { lo, hi } = modS.pf, top = PACK_STOPS.length - 1;
  if (lo === 0 && hi === top) return true;
  if (!x.mods) return false;                        // Thunderstore and Modrinth don't say how many mods a pack has
  return x.mods >= PACK_STOPS[lo] && (hi === top || x.mods <= PACK_STOPS[hi]);
}
function modsRangeText() {
  const { lo, hi } = modS.pf, top = PACK_STOPS.length - 1;
  if (lo === 0 && hi === top) return "Any number of mods";
  if (hi === top) return `${PACK_STOPS[lo].toLocaleString()}+ mods`;
  if (lo === 0) return `Up to ${PACK_STOPS[hi].toLocaleString()} mods`;
  return `${PACK_STOPS[lo].toLocaleString()} to ${PACK_STOPS[hi].toLocaleString()} mods`;
}
function modpacksHTML() {
  if (!modS.data) loadModding();
  if (!modS.packs && !modS.packsBusy) loadPacks(false);
  const f = modS.packFilter, pf = modS.pf, top = PACK_STOPS.length - 1;
  const allMine = yourPacks(), allPop = modS.packs?.packs || [];
  const games = [...new Set([...allMine, ...allPop].map(x => x.game).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const tools = [...new Set([...allMine, ...allPop].map(packTool).filter(t => MOD_TOOL_NAME[t]))].sort((a, b) => MOD_TOOL_NAME[a].localeCompare(MOD_TOOL_NAME[b]));
  if (pf.game && !games.includes(pf.game)) pf.game = "";
  if (pf.tool && !tools.includes(pf.tool)) pf.tool = "";
  const keep = x => (!pf.game || x.game === pf.game) && (!pf.tool || packTool(x) === pf.tool) && packCountOk(x);
  const mine = allMine.filter(keep), pop = allPop.filter(keep);
  const hiddenNoCount = (pf.lo || pf.hi < top) ? [...allMine, ...allPop].filter(x => !x.mods && (!pf.game || x.game === pf.game) && (!pf.tool || packTool(x) === pf.tool)).length : 0;
  const narrowed = pf.game || pf.tool || pf.lo || pf.hi < top;
  const chips = [["all", "All"], ["mine", "Yours"], ["popular", "Popular"]];
  const groups = new Map();
  for (const x of pop) { if (!groups.has(x.game)) groups.set(x.game, []); groups.get(x.game).push(x); }
  return `${modTabs()}<div class="mwrap"><div class="mfilter" role="group" aria-label="Filter modpacks">${chips.map(([k, l]) => `<button type="button" class="chip ${f === k ? "on" : ""}" data-packf="${k}" aria-pressed="${f === k}">${l}</button>`).join("")}
      <select class="pick" id="packGame" aria-label="Game"><option value="">All games</option>${games.map(g => `<option ${g === pf.game ? "selected" : ""}>${esc(g)}</option>`).join("")}</select>
      <select class="pick" id="packTool" aria-label="Launcher"><option value="">All launchers</option>${tools.map(t => `<option value="${esc(t)}" ${t === pf.tool ? "selected" : ""}>${esc(MOD_TOOL_NAME[t])}</option>`).join("")}</select>
      <div class="mrange" style="--lo:${pf.lo / top};--hi:${pf.hi / top}"><span class="mrlabel" id="packModsText">${esc(modsRangeText())}</span>
        <span class="mrtrack"><input type="range" id="packLo" min="0" max="${top}" step="1" value="${pf.lo}" aria-label="Fewest mods"><input type="range" id="packHi" min="0" max="${top}" step="1" value="${pf.hi}" aria-label="Most mods"></span></div>
      ${narrowed ? `<button type="button" class="ghost small" data-packclear>Clear</button>` : ""}
      <span class="mmore"><button class="ghost small" data-modpacks>+ Add one to your library</button></span></div>
    <p class="fine">Masterlog lists modpacks; the mod manager or site downloads and installs them. Yours come from the managers on this PC. CurseForge modpacks open on curseforge.com.${hiddenNoCount ? ` ${hiddenNoCount} ${hiddenNoCount === 1 ? "pack doesn't" : "packs don't"} say how many mods ${hiddenNoCount === 1 ? "it has" : "they have"}, so the mod count filter hides ${hiddenNoCount === 1 ? "it" : "them"}.` : ""}</p>
    ${f !== "popular" ? `<div class="mh"><h2>Your modpacks</h2><span class="count">${mine.length}</span></div>
      ${mine.length ? `<div class="modrow mpacks">${mine.map(packHTML).join("")}</div>` : `<p class="muted">${allMine.length ? "None match these filters." : "None found yet. Scan this PC on the Overview, or install one with a mod manager."}</p>`}` : ""}
    ${f !== "mine" ? `<div class="mh"><h2>Popular for games you own</h2><span class="count">${modS.packs ? pop.length : ""}</span><span class="mmore"><button class="ghost small" data-packsfresh>⟳ Refresh</button></span></div>
      ${modS.packsBusy && !modS.packs ? `<div class="news-loading"><span class="spinner"></span> Asking Wabbajack, Nexus Mods, Thunderstore and Modrinth…</div>`
        : pop.length ? `<div class="modrow mpacks">${[...groups].flatMap(([, xs]) => narrowed ? xs : xs.slice(0, 6)).map(packHTML).join("")}</div>`
          : allPop.length ? `<p class="muted">None match these filters.</p>`
            : `<p class="muted">No popular modpacks found for the PC games in your library${modS.packs?.error ? ` (${esc(modS.packs.error)})` : ""}.</p>`}` : ""}
  </div>`;
}
async function loadPacks(force) {
  if (!api?.mod_packs || modS.packsBusy) return;
  modS.packsBusy = true;
  if (state.view === "modpacks") modRepaint();
  const d = await Promise.resolve(api.mod_packs(!!force)).catch(e => ({ packs: [], error: String(e) }));
  modS.packsBusy = false;
  modS.packs = d || { packs: [] };
  if (state.view === "modpacks") modRepaint();
}
const webLink = u => /^https?:\/\/[^\s/]+\.\S*$/i.test(String(u || "")) ? String(u) : "";
const romSites = () => (Array.isArray(state.settings.rom_sites) ? state.settings.rom_sites : []).filter(s => s && webLink(s.url));
function modEmuHTML() {
  const d = modS.data;
  if (!d) { loadModding(); return `${modTabs()}<div class="mwrap"><div class="news-loading"><span class="spinner"></span> Looking for EmuDeck…</div></div>`; }
  const ed = d.emudeck || {}, emus = ed.emulators || [], groups = [...new Set(emus.map(x => x.group))];
  return `${modTabs()}<div class="mwrap">
    <section class="mhero emu">${logoHTML("emudeck", "emudeck", "EmuDeck", "mlogo huge")}
      <div><div class="mkick"><i></i>Emulation</div><h1>EmuDeck</h1><div class="msub">${esc(ed.root ? `Found at ${ed.root} · ${emus.filter(x => x.installed).length} emulators installed${ed.roms ? ` · ${ed.roms} ROMs, ${ed.matched} in your library` : ""}` : "EmuDeck's Emulation folder wasn't found on this PC. Install EmuDeck, or pick the folder in Settings → Emulation.")}</div>
      <div class="mbtns"><button class="primary" data-emudeck>${ed.installed ? "Open EmuDeck" : "Get EmuDeck"}</button><button class="ghost" data-modscan>⟳ Scan again</button><button class="ghost" data-emusettings>ROMs and folder settings</button></div></div></section>
    <p class="fine">Every emulator EmuDeck supports. Installed ones open from here; the rest open EmuDeck so it installs and sets them up. Masterlog never downloads emulators, ROMs or BIOS files itself.</p>
    ${groups.map(gr => `<div class="mgh">${esc(gr)}</div><div class="modrow memus">${emus.filter(x => x.group === gr).map(x => emuCardHTML(x)).join("")}</div>`).join("")}
    <div class="mh"><h2>Your sites</h2><span class="count">${romSites().length}</span><span class="mmore">Sites you add yourself. Masterlog doesn't list or suggest any.</span></div>
    ${yourSitesHTML()}
  </div>`;
}
/* Your sites: one list, shown on Emulation and Retro Bay; only what you add, Masterlog never suggests any */
function yourSitesHTML() {
  return `<div class="modrow msites">${romSites().map((s, i) => `<div class="ms mown" style="--c:#4C5A8A"><button type="button" class="msx" data-romdel="${i}" aria-label="Remove ${esc(s.name)}">×</button>
        <button type="button" class="linkish" data-url="${esc(s.url)}"><span class="mlogo lmid"><b>${esc(monoOf(s.name))}</b></span><b>${esc(s.name)}</b><small>${esc(hostOf(s.url))}</small><span class="mlink">Open ↗</span></button></div>`).join("")}
      <form class="ms madd small" id="romAdd" autocomplete="off"><b>Add a site</b><input name="name" placeholder="Name" maxlength="60" aria-label="Site name"><input name="url" placeholder="https://…" maxlength="300" aria-label="Site link"><button class="ghost small" type="submit">Add</button></form></div>`;
}
function hostOf(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } }

/* ----- one game's mod page ----- */
async function openModPage(name) {
  const g = gameNamed(name);
  if (!g) return;
  const e = moddedGames().find(x => x.g.name === g.name) || { g, profiles: [], runs: [], apps: [] };
  modS.page = g.name;
  const ov = $("#modPage") || document.body.appendChild(Object.assign(document.createElement("div"), { id: "modPage" }));
  const s = setupOf(e), runs = runsOfGame(g).filter(r => r.kind === "Modded");
  const setups = [...e.profiles.map(p => ({ id: p.id, label: `${p.profile}`, sub: MOD_TOOL_NAME[p.tool] || p.manager })), ...e.apps.map(a => ({ id: "", label: a.name, sub: "Your app" }))];
  const kv = [];
  if (s.p) kv.push(["Mod manager", `${s.tname}${s.profile ? ` · profile "${s.profile}"` : ""}`]);
  if (s.a && !s.p) kv.push(["Mod app", s.a.name]);
  if (s.mods) kv.push(["Mods", `${s.mods.toLocaleString()} ${s.p?.detail || "enabled"}`]);
  if (runs.length) kv.push(["Modded runs", runs.map(r => `${RUN_STATE_LABEL[r.state] || r.state}${r.run_for ? `: ${r.run_for}` : ""}`).join(" · ")]);
  if (s.p?.last) kv.push(["Setup changed", fmtDate(new Date(s.p.last * 1000).toISOString().slice(0, 10))]);
  const how = { mo2: "Starts the program picked in Mod Organizer (like SKSE) with this profile.", vortex: "Starts the game through the tool Vortex uses for it (like SKSE). Vortex mods live in the game folder, so remove them in Vortex for a vanilla run.",
    r2modman: "Starts the game with this profile's mod loader, like r2modman's Start modded.", prism: "Starts this instance in Prism Launcher.", curseforge: "Opens CurseForge, where you press Play.", modrinth: "Opens the Modrinth App, where you press Play." }[s.tool] || (s.a ? `Opens ${s.a.name}.` : "");
  ov.innerHTML = `<div class="mscrim" data-modclose></div><aside class="mpage" role="dialog" aria-modal="true" aria-label="${esc(g.name)} mods" tabindex="-1">
    <div class="mban" id="modBan"></div><button class="ghost small mclose" data-modclose aria-label="Close">✕</button>
    <div class="mpinner"><div class="mkick"><i></i>Modding</div><h1>${esc(g.name)}</h1>
      <div class="modchips"><span class="modchip plain">${esc(plat(g.platform).label)}</span><span class="modchip plain">${esc(statusOf(g))}</span>${g.hours_text ? `<span class="modchip plain">${esc(g.hours_text)} hours</span>` : ""}</div>
      ${setups.length > 1 ? `<div class="mseg" role="group" aria-label="Mod setup">${setups.map((x, i) => `<button type="button" class="${i ? "" : "on"}" data-setup="${esc(x.id)}">${esc(x.label)} <small>${esc(x.sub)}</small></button>`).join("")}</div>` : ""}
      ${kv.length ? `<dl class="mkv">${kv.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : `<p class="fine">No mod manager setup found for this game on this PC yet.</p>`}
      ${how ? `<p class="fine">${esc(how)}</p>` : ""}
      <div class="mbtns" id="modPageBtns">${playModBtn(e)}${s.tool ? `<button class="ghost" data-modtool="${esc(s.tool)}">Open ${esc(s.tname)}</button>` : ""}${installedOf(g).length ? `<button class="ghost" data-play="${g.id}">Play vanilla</button>` : ""}<button class="ghost" data-open="${g.id}" data-kind="game" data-modclose>Game details</button></div>
      <div class="mmini">Mods for this game</div><div class="mlist" id="modSites"><div class="news-loading"><span class="spinner"></span></div></div></div></aside>`;
  ov.hidden = false;
  document.body.classList.add("modpage-open");
  fillLogos(ov);
  ov.querySelector(".mpage").focus({ preventScroll: true });
  loadCover(g).then(uri => { const b = $("#modBan"); if (b && uri) b.style.backgroundImage = `url("${uri}")`; });
  const sites = await Promise.resolve(api?.mod_sites?.(g.name)).catch(() => null) || [];
  const box = $("#modSites");
  if (!box || modS.page !== g.name) return;
  box.innerHTML = sites.map(x => `<button type="button" data-url="${esc(x.url)}">${logoHTML("site", x.id, x.name, "mlogo sm")}<span>${esc(x.name)}</span><span class="mlink">Open ↗</span></button>`).join("") || `<p class="muted">No mod sites found.</p>`;
  fillLogos(box);
}
function closeModPage() {
  const ov = $("#modPage");
  if (!ov || ov.hidden) return false;
  ov.hidden = true;
  ov.innerHTML = "";
  modS.page = null;
  document.body.classList.remove("modpage-open");
  return true;
}

/* ----- your own mod apps ----- */
async function openModAppForm(id) {
  const old = (modS.data?.tools || []).find(t => t.custom && t.id === id) || {};
  const pc = state.games.filter(g => g.status !== "Wishlist").map(g => g.name).sort((a, b) => a.localeCompare(b));
  const ov = $("#modPage") || document.body.appendChild(Object.assign(document.createElement("div"), { id: "modPage" }));
  const chosen = new Set(old.games || []);
  ov.innerHTML = `<div class="mscrim" data-modclose></div><form class="mdlg" id="modAppForm" role="dialog" aria-modal="true" aria-label="Add your own mod app" autocomplete="off">
    <h2>${old.id ? "Edit your mod app" : "Add your own mod app"}</h2><p class="fine">For mod tools Masterlog doesn't know, like a game's own mod manager. It shows next to the others and starts with one click.</p>
    <label class="modfield"><span>App</span><span class="mfin"><input name="path" required value="${esc(old.path || "")}" placeholder="Pick the program" aria-label="Program"><button type="button" class="ghost small" data-modpick>Browse…</button></span></label>
    <div class="modrow2"><label class="modfield"><span>Name</span><input name="name" required maxlength="80" value="${esc(old.name || "")}"></label><label class="modfield"><span>Website (optional)</span><input name="url" maxlength="300" value="${esc(old.get || "")}" placeholder="https://…"></label></div>
    <label class="modfield"><span>Start options (optional)</span><input name="args" maxlength="400" value="${esc(old.args || "")}" placeholder="Leave empty unless the app needs them"></label>
    <label class="modfield"><span>For which games</span><input name="game" list="modGameList" placeholder="Type a game and press Enter"><datalist id="modGameList">${pc.map(n => `<option value="${esc(n)}">`).join("")}</datalist></label>
    <div class="mgm" id="modAppGames"></div>
    <div class="modfoot">${old.id ? `<button type="button" class="ghost" data-modremove="${esc(old.id)}">Remove</button>` : ""}<span></span><button type="button" class="ghost" data-modclose>Cancel</button><button class="primary" type="submit">${old.id ? "Save" : "Add"}</button></div></form>`;
  ov.hidden = false;
  document.body.classList.add("modpage-open");
  const f = $("#modAppForm");
  f.dataset.id = old.id || "";
  const paint = () => { $("#modAppGames").innerHTML = [...chosen].map(n => `<button type="button" class="mgchip" data-ungame="${esc(n)}">${esc(n)} ✕</button>`).join(""); };
  f._games = chosen;
  paint();
  f.game.addEventListener("keydown", ev => {
    if (ev.key !== "Enter") return;
    ev.preventDefault();
    const n = f.game.value.trim(), g = gameNamed(n);
    if (g) { chosen.add(g.name); f.game.value = ""; paint(); } else if (n) toast("That game isn't in your library.", "bad");
  });
  f.game.addEventListener("change", () => { const g = gameNamed(f.game.value.trim()); if (g) { chosen.add(g.name); f.game.value = ""; paint(); } });
  f.addEventListener("click", ev => { const u = ev.target.closest("[data-ungame]"); if (u) { chosen.delete(u.dataset.ungame); paint(); } });
  (old.path ? f.name : f.path).focus();
}
async function saveModApp(f) {
  const app = { id: f.dataset.id || undefined, name: f.name.value.trim(), path: f.path.value.trim(), url: f.url.value.trim(), args: f.args.value.trim(), games: [...(f._games || [])] };
  const d = await Promise.resolve(api?.mod_save_app(app)).catch(e => ({ error: String(e) }));
  if (!d || d.error) return toast(d?.error || "Couldn't save it.", "bad");
  modS.data = d; modS.t = Date.now();
  closeModPage();
  toast(`${app.name} ${f.dataset.id ? "saved" : "added"}.`, "ok");
  modRepaint();
}

/* ----- clicks ----- */
async function modPlay(btn) {
  const name = btn.dataset.modplay, pid = btn.dataset.pid || null;
  btn.disabled = true;
  const r = await Promise.resolve(api?.mod_play(name, pid)).catch(e => ({ error: String(e) }));
  btn.disabled = false;
  if (!r || r.error) return toast(r?.error || "Couldn't start it.", "bad");
  noteLaunch?.(name);
  toast(r.opened ? `Opened ${r.opened}.` : `Starting ${name}${r.via ? ` with ${r.via}` : ""}${r.detail ? ` (${r.detail})` : ""}.`, "ok");
  setTimeout(() => window.pollNowPlaying?.(), 4000);
}
document.addEventListener("click", async ev => {
  const t = ev.target;
  if (t.closest("[data-modclose]")) { closeModPage(); if (!t.closest("[data-open]")) return; }
  const pg = t.closest("[data-modpage]"); if (pg) { ev.preventDefault(); return openModPage(pg.dataset.modpage); }
  const pl = t.closest("[data-modplay]"); if (pl) return modPlay(pl);
  if (t.closest("[data-modscan]")) return loadModding(true);
  const mg = t.closest("[data-modgo]"); if (mg) return go(mg.dataset.modgo);
  const tl = t.closest("[data-modtool]");
  if (tl) { const r = await Promise.resolve(api?.mod_launch_tool(tl.dataset.modtool)).catch(e => ({ error: String(e) })); return r?.error ? toast(r.error, "bad") : toast(`Opening ${(modS.data?.tools || []).find(x => x.id === tl.dataset.modtool)?.name || "it"}…`, "ok"); }
  const lo = t.closest("[data-modlocate]");
  if (lo) { const d = await Promise.resolve(api?.mod_locate(lo.dataset.modlocate)).catch(e => ({ error: String(e) })); if (d?.error) return toast(d.error, "bad"); if (d) { modS.data = d; modS.t = Date.now(); modRepaint(); } return; }
  if (t.closest("[data-modadd]")) return openModAppForm();
  const ed = t.closest("[data-modedit]"); if (ed) return openModAppForm(ed.dataset.modedit);
  if (t.closest("[data-modpick]")) {
    const r = await Promise.resolve(api?.mod_pick_app()).catch(() => null);
    const f = $("#modAppForm");
    if (r && f) { f.path.value = r.path; if (!f.name.value) f.name.value = r.name; }
    return;
  }
  const rm = t.closest("[data-modremove]");
  if (rm) { const d = await Promise.resolve(api?.mod_remove_app(rm.dataset.modremove)).catch(() => null); if (d) { modS.data = d; modS.t = Date.now(); } closeModPage(); toast("Removed.", "ok"); return modRepaint(); }
  if (t.closest("[data-emudeck]")) { const r = await Promise.resolve(api?.emu_open_emudeck()).catch(e => ({ error: String(e) })); return r?.error ? toast(r.error, "bad") : toast(r?.web ? "EmuDeck isn't on this PC: opening its website." : "Opening EmuDeck…", "ok"); }
  const el = t.closest("[data-emulaunch]");
  if (el) { const r = await Promise.resolve(api?.emu_launch(el.dataset.emulaunch)).catch(e => ({ error: String(e) })); return r?.error ? toast(r.error, "bad") : toast("Opening…", "ok"); }
  if (t.closest("[data-emusettings]")) return openSettings(false, "emu");
  const pf = t.closest("[data-packf]"); if (pf) { modS.packFilter = pf.dataset.packf; return render(); }
  if (t.closest("[data-packclear]")) { modS.pf = { game: "", tool: "", lo: 0, hi: PACK_STOPS.length - 1 }; return modRepaint(); }
  if (t.closest("[data-packsfresh]")) return loadPacks(true);
  const rd = t.closest("[data-romdel]");
  if (rd) { const list = romSites(); list.splice(+rd.dataset.romdel, 1); state.settings.rom_sites = list; api?.set_pref("rom_sites", list); return render(); }
  const st = t.closest("[data-setup]");
  if (st) { st.parentElement.querySelectorAll("button").forEach(b => b.classList.toggle("on", b === st)); const pb = $("#modPageBtns [data-modplay]"); if (pb && st.dataset.setup) pb.dataset.pid = st.dataset.setup; }
});
document.addEventListener("submit", ev => {
  if (ev.target.id === "modAppForm") { ev.preventDefault(); return saveModApp(ev.target); }
  if (ev.target.id === "romAdd") {
    ev.preventDefault();
    const f = ev.target, name = f.name.value.trim();
    let url = f.url.value.trim();
    if (url && !/^https?:\/\//i.test(url)) url = "https://" + url;
    try { if (!url || !new URL(url).hostname.includes(".")) throw 0; } catch { return toast("That link doesn't look right.", "bad"); }
    const list = romSites().concat([{ name: name || hostOf(url), url }]).slice(0, 40);
    state.settings.rom_sites = list;
    api?.set_pref("rom_sites", list);
    render();
  }
});
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && closeModPage()) { ev.stopPropagation(); ev.preventDefault(); } }, true);

/* ----- the background: wrenches, cogwheels and tools drifting by (drawn here, no images) ----- */
const MOD_DECALS = {
  cog: `<svg viewBox="0 0 100 100"><path fill="currentColor" fill-rule="evenodd" d="M43 4h14l2 12a35 35 0 0 1 9 4l10-7 10 10-7 10a35 35 0 0 1 4 9l12 2v14l-12 2a35 35 0 0 1-4 9l7 10-10 10-10-7a35 35 0 0 1-9 4l-2 12H43l-2-12a35 35 0 0 1-9-4l-10 7-10-10 7-10a35 35 0 0 1-4-9L3 57V43l12-2a35 35 0 0 1 4-9l-7-10 10-10 10 7a35 35 0 0 1 9-4zM50 34a16 16 0 1 0 0 32 16 16 0 1 0 0-32z"/></svg>`,
  wrench: `<svg viewBox="0 0 100 100"><path fill="currentColor" d="M71 6a22 22 0 0 0-20 30L8 79a8 8 0 0 0 0 11l2 2a8 8 0 0 0 11 0l43-43a22 22 0 0 0 30-20l-1-4-12 12-11-3-3-11 12-12z"/></svg>`,
  screw: `<svg viewBox="0 0 100 100"><path fill="currentColor" d="M66 6l28 28-9 9-6-2-28 28 3 4-6 6-3-3L18 103 4 89 31 62l-3-3 6-6 4 3 28-28-2-6z" transform="scale(.94)"/></svg>`,
  bolt: `<svg viewBox="0 0 100 100"><path fill="currentColor" fill-rule="evenodd" d="M27 9h46l23 41-23 41H27L4 50zM50 32a18 18 0 1 0 0 36 18 18 0 1 0 0-36z"/></svg>`,
  chip: `<svg viewBox="0 0 100 100"><path fill="none" stroke="currentColor" stroke-width="4" d="M28 28h44v44H28zM38 28V12M50 28V12M62 28V12M38 72v16M50 72v16M62 72v16M28 38H12M28 50H12M28 62H12M72 38h16M72 50h16M72 62h16"/><circle cx="50" cy="50" r="8" fill="currentColor"/></svg>`,
  trace: `<svg viewBox="0 0 200 60"><path fill="none" stroke="currentColor" stroke-width="3" d="M0 30h50l14-18h40l12 18h84"/><circle cx="64" cy="12" r="5" fill="currentColor"/><circle cx="116" cy="30" r="5" fill="currentColor"/></svg>`,
};
const MOD_LAYOUT = [["cog", 6, 18, 150, 0, 70], ["wrench", 84, 12, 120, -30, 0], ["cog", 90, 62, 220, 0, -95], ["screw", 14, 70, 110, 20, 0], ["bolt", 46, 86, 70, 0, 50],
  ["chip", 72, 36, 90, 0, 0], ["trace", 30, 8, 260, 0, 0], ["cog", 60, 80, 95, 0, 60], ["wrench", 36, 52, 90, 140, 0], ["trace", 70, 94, 300, 180, 0], ["bolt", 2, 46, 56, 0, -40], ["chip", 22, 36, 64, 0, 0]];
function paintModBg() {
  const on = MOD_VIEWS.includes(state.view) && state.catalog === "games";
  document.body.classList.toggle("modding-on", on);
  let bg = $("#modBg");
  if (!on) { if (bg) bg.hidden = true; return; }
  if (!bg) {
    bg = document.createElement("div");
    bg.id = "modBg";
    bg.setAttribute("aria-hidden", "true");
    bg.innerHTML = MOD_LAYOUT.map(([k, x, y, s, r, spin], i) => `<i class="md-${k}" style="left:${x}%;top:${y}%;width:${s}px;--r:${r}deg;--spin:${spin}s;--d:${(i % 5) * -3.1}s">${MOD_DECALS[k]}</i>`).join("");
    ($("#towers") || document.body.firstChild).after(bg);
  }
  bg.hidden = false;
}

/* the Modding now card's backdrop: the game's wide hero art, like its game page; the cover, blurred, when it has none */
function paintModHero() {
  const h = moddedGames()[0];
  if (!h) return;
  const g = h.g, set = (uri, wide) => {
    const b = $("#modHeroBg");
    if (!b || !uri || b.closest(".mhero")?.dataset.hero !== g.name) return;
    b.style.backgroundImage = `url("${uri}")`;
    b.classList.toggle("wide", wide);
    b.classList.add("on");
  };
  Promise.resolve(api?.hero?.(g.name)).catch(() => null)
    .then(u => u ? set(u, true) : loadCover(g).then(c => set(c, false)));
}

/* hooks into the shared render: the three Modding views, the tab staying lit, the background */
const modBaseRenderView = renderView;
renderView = function () {
  if (state.catalog === "games" && MOD_VIEWS.includes(state.view)) {
    lazyQueue.length = 0; lazyToken++;
    renderTabs();
    hidePeek();
    const v = $("#view");
    v.innerHTML = state.view === "modpacks" ? modpacksHTML() : state.view === "modemu" ? modEmuHTML() : state.view === "modretro" ? retroHTML() : moddingHTML();
    activateArt(v);
    drainLazy(v);
    fillLogos(v);
    paintModBg();
    if (state.view === "modding") paintModHero();
    if (state.view === "modretro") loadVirtualArt(v);
    return;
  }
  modBaseRenderView();
  paintModBg();
};
const modBaseTabs = renderTabs;
renderTabs = function () {
  modBaseTabs();
  if (MOD_VIEWS.includes(state.view)) $("#tabs .tab[data-view='modding']")?.setAttribute("aria-selected", "true");
};
setTimeout(() => { if (api?.mod_overview && !simpleOn()) loadModding(); }, 6000);

/* the Modpacks filter's selects and slider: the label follows while dragging, the list changes on release */
document.addEventListener("input", e => {
  const t = e.target;
  if (t.id !== "packLo" && t.id !== "packHi") return;
  const lo = $("#packLo"), hi = $("#packHi"), top = PACK_STOPS.length - 1;
  if (+lo.value > +hi.value) (t === lo ? hi : lo).value = t.value;     // the handles push each other along
  modS.pf.lo = +lo.value; modS.pf.hi = +hi.value;
  const r = t.closest(".mrange");
  r.style.setProperty("--lo", modS.pf.lo / top); r.style.setProperty("--hi", modS.pf.hi / top);
  $("#packModsText").textContent = modsRangeText();
});
document.addEventListener("change", e => {
  const t = e.target;
  if (t.id === "packGame") modS.pf.game = t.value;
  else if (t.id === "packTool") modS.pf.tool = t.value;
  else if (t.id !== "packLo" && t.id !== "packHi") return;
  modRepaint();
});
