/* Masterlog front end, part 8u: Masterlog 2.4 Retro Bay, the fourth Modding tab.
   Your PS2's drive (games, covers, a sharper picture, widescreen, space left), copying your own discs to it, burning
   them with presets for each console and disc, PS1 games (on the PS2 through POPStarter, or on the Deck), save backups,
   a check that a copy is perfect, retro picks that fit your taste with a Runs on Deck label, your starter plan with a
   play clock for the real console, Retro night, and Your sites (the same list as Emulation).
   Masterlog never downloads games, BIOS files or Sony's PS1 emulator. */
"use strict";

const rS = { f: { play: { q: "", sort: "plan" }, picks: { q: "", sort: "match" } }, d: null, busy: false, picks: null, picksBusy: false, filter: "ps2", seed: 0, jobs: new Map(), burn: { console: "PS2", media: "DVD-R", file: null, letter: "" }, check: null, pops: {}, ps1: null };
const RETRO_DECK = { great: ["Runs great on Deck", "good"], playable: ["Playable on Deck", "ok"], rough: ["Rough on Deck", "warn"], no: ["Doesn't run on Deck", "bad"] };
const RETRO_STATUS = { best: "Best pick", ok: "Works", needs: "Needs a mod", avoid: "Avoid", no: "Won't play" };
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

async function loadRetro(root) {
  if (!api?.retro_overview || rS.busy) return rS.d;
  rS.busy = true;
  const d = await Promise.resolve(api.retro_overview(root || null)).catch(e => ({ error: String(e) }));
  rS.busy = false;
  if (d) {
    rS.d = d;
    if (d.scan) state.settings.ps2_drive = { games: [...new Set([...d.scan.games, ...d.scan.ps1].map(g => g.library).filter(Boolean))].sort(), t: Date.now() / 1000, free: d.scan.free, total: d.scan.total };
    if (!rS.burn.letter && d.optical?.length) rS.burn.letter = d.optical[0].root;
  }
  if (state.view === "modretro") modRepaint();
  return rS.d;
}
async function loadRetroPicks() {
  if (!api?.retro_picks || rS.picksBusy || rS.picks) return;
  rS.picksBusy = true;
  rS.picks = await Promise.resolve(api.retro_picks()).catch(() => ({ items: [] }));
  rS.picksBusy = false;
  if (state.view === "modretro") modRepaint();
}

const retroGame = n => { const k = rankKey(n || ""); return state.games.find(g => rankKey(g.name) === k && ["PS2", "PS1"].includes(g.platform)) || state.games.find(g => rankKey(g.name) === k) || null; };

/* ----- the On your PS2 badge (Library covers, the game page) ----- */
function onPS2(g) {
  const d = state.settings.ps2_drive;
  return !!(g && d && Array.isArray(d.games) && d.games.includes(g.name));
}

/* games that didn't like GSM: learned when Fix black screen ends with it off, shared with your other devices */
const gsmBad = () => Array.isArray(state.settings.retro_gsm_bad) ? state.settings.retro_gsm_bad : [];
function markGsm(startup, bad) {
  const list = gsmBad().filter(x => x !== startup).concat(bad ? [startup] : []);
  state.settings.retro_gsm_bad = list;
  api?.set_pref("retro_gsm_bad", list);
}

/* ----- jobs: copies, rips, burns and checks run in the background; a bar follows each ----- */
function trackJob(j, done) {
  if (!j || j.error) return toast(j?.error || "That didn't start.", "err"), null;
  rS.jobs.set(j.id, { ...j, done_cb: done });
  paintJobs();
  const tick = async () => {
    const v = await Promise.resolve(api.retro_job(j.id)).catch(() => null);
    if (!v) return;
    const old = rS.jobs.get(j.id) || {};
    rS.jobs.set(j.id, { ...v, done_cb: old.done_cb });
    paintJobs();
    if (v.state === "running") return setTimeout(tick, 700);
    if (v.state === "ok") { try { FX.play.save(); } catch {} old.done_cb?.(v.result); }
    else if (v.state === "error") toast(v.error, "err");
    setTimeout(() => { rS.jobs.delete(j.id); paintJobs(); }, v.state === "error" ? 12000 : 6000);
    loadRetro(rS.d?.drive);
  };
  setTimeout(tick, 500);
  return j;
}
function jobLeft(s) { return s == null ? "" : s < 60 ? "under a minute left" : `about ${Math.round(s / 60)} min left`; }
function jobsHTML() {
  if (!rS.jobs.size) return "";
  const verb = { install: "Adding", rip: "Copying your disc", burn: "Burning", check: "Checking", covers: "Covers", ps1: "PS1 game" };
  return [...rS.jobs.values()].map(j => `<div class="rjob ${j.state}" role="status"><div><b>${esc(verb[j.kind] || "Working")}: ${esc(j.title)}</b>
      <small>${j.state === "running" ? `${esc(j.step || "")}${j.pct != null ? ` · ${Math.floor(j.pct)}%` : ""}${j.left != null ? ` · ${jobLeft(j.left)}` : ""}` : j.state === "ok" ? "Done" : j.state === "cancelled" ? "Cancelled" : esc(j.error || "Stopped")}</small></div>
    <span class="rbar"><i style="width:${j.state === "ok" ? 100 : Math.max(2, j.pct || 0)}%"></i></span>
    ${j.state === "running" && j.kind !== "burn" ? `<button class="ghost small" data-rcancel="${esc(j.id)}">Cancel</button>` : ""}</div>`).join("");
}
function paintJobs() { const b = $("#retroJobs"); if (b) b.innerHTML = jobsHTML(); }

/* ----- retro picks: from your taste, PS2 first, never-remade games ahead of remade ones ----- */
const CANON = [["action", /action|hack|slash|beat|brawl|fighting/], ["adventure", /adventure/], ["rpg", /rpg|role/], ["shooter", /shoot|fps/],
  ["platformer", /platform|metroidvania/], ["horror", /horror|survival/], ["racing", /racing|driving|kart/], ["fighting", /fighting/],
  ["hack and slash", /hack|slash|character action/], ["open world", /open world|sandbox/], ["stealth", /stealth/], ["puzzle", /puzzle/],
  ["sports", /sport|skate|snowboard|boxing/], ["strategy", /strategy|tactic/], ["flight", /flight/]];
const canonOf = s => new Set(CANON.filter(([, re]) => re.test(String(s || "").toLowerCase())).map(([k]) => k));
function retroTaste() {
  const t = tasteProfile(), gw = {};
  for (const g of state.games) {
    const w = g.score != null && ["Completed", "Dropped"].includes(g.status) ? (g.score - t.all) * 0.6 + 0.3
      : { Extreme: 1.2, High: 0.9, Medium: 0.5, Low: 0.15 }[g.priority] ?? (statusOf(g) === "Playing" ? 0.6 : 0.1);
    for (const k of canonOf(g.genre)) gw[k] = (gw[k] || 0) + w;
  }
  const top = Math.max(1, ...Object.values(gw));
  for (const k in gw) gw[k] /= top;
  return { t, gw };
}
function retroPicks(filter = rS.filter, seed = rS.seed) {
  const items = rS.picks?.items || [], W = rS.picks?.weights || {};
  const { t, gw } = retroTaste();
  const have = new Set(state.games.map(g => rankKey(g.name)));
  const lib = state.games.map(g => ({ g, n: g.name.toLowerCase() }));
  return items.filter(c => filter === "all" || (filter === "ps2" ? c.platform === "PS2" : c.platform !== "PS2"))
    .filter(c => !have.has(rankKey(c.name)))
    .map(c => {
      const why = [];
      let s = (W[c.platform] || 0.5) * 2;
      const keys = [...canonOf(c.genre)];
      const best = keys.map(k => [k, gw[k] || 0]).sort((a, b) => b[1] - a[1])[0];
      s += keys.reduce((a, k) => a + (gw[k] || 0), 0) / Math.max(1, keys.length) * 3;
      if (best && best[1] > 0.45) why.push(`you like ${best[0]} games`);
      if (c.series) {
        const kin = lib.filter(x => x.n.includes(c.series.toLowerCase()));
        if (kin.length) {
          const scored = kin.filter(x => x.g.score != null);
          const top = scored.sort((a, b) => b.g.score - a.g.score)[0]?.g;
          s += top ? (top.score - t.all) * 0.8 + 1 : 0.8;
          why.push(top ? `you gave ${esc(top.name)} ${top.score}` : `${esc(kin[0].g.name)} is in your library`);
        }
      }
      const dv = t.dev[c.developer];
      if (dv?.length) { const a = avgOf(dv); s += (a - t.all) * 0.8; if (a >= 7.5) why.push(`from ${esc(c.developer)}, who you rate ${a.toFixed(1)}`); }
      s += { "": 1.2, hd: 0.5, port: 0, remaster: -0.6, remake: -1 }[c.kind] ?? 0;
      const dk = c.deck?.label;
      if (c.platform !== "PS2") s += { great: 0.6, playable: 0.3, rough: -0.8, no: -3 }[dk] ?? -0.2;
      s += (Math.sin((c.name.length + 7) * 9301 + c.year * 31 + seed * 49297) + 1) * (seed ? 1 : 0.1);
      return { c, s, why };
    }).sort((a, b) => b.s - a.s);
}

/* ----- your starter plan: PS2 and PS1 games you own and haven't finished, shortest first unless you reorder ----- */
function retroPlan() {
  const pool = state.games.filter(g => ["PS2", "PS1"].includes(g.platform) && !["Completed", "Wishlist"].includes(g.status) && !(g.status === "Dropped" && !g.second_chance));
  const order = Array.isArray(state.settings.retro_plan) ? state.settings.retro_plan : [];
  const byName = n => order.indexOf(n) < 0 ? 1e3 : order.indexOf(n);
  const groupLen = {};
  for (const g of pool) { const k = seriesKey(g.name); groupLen[k] = Math.min(groupLen[k] ?? 1e3, guessLength(g)); }
  return pool.sort((a, b) => byName(a.name) - byName(b.name) || groupLen[seriesKey(a.name)] - groupLen[seriesKey(b.name)]
    || seriesKey(a.name).localeCompare(seriesKey(b.name)) || a.name.localeCompare(b.name, undefined, { numeric: true }));
}

/* ----- the view: a small hero, eight pillars, and the open pillar's own page ----- */
const RICON = {
  play: `<svg viewBox="0 0 48 48"><path d="M14 16h20c5 0 8 4 9 10l1 7c.5 4-3 6-6 3l-4-4H14l-4 4c-3 3-6.5 1-6-3l1-7c1-6 4-10 9-10z"/><path d="M15 21v6M12 24h6"/><circle cx="32" cy="22" r="1.6" class="f"/><circle cx="36" cy="26" r="1.6" class="f"/></svg>`,
  picks: `<svg viewBox="0 0 48 48"><path d="M24 40S7 30 7 18a9 9 0 0 1 17-4 9 9 0 0 1 17 4c0 12-17 22-17 22z"/><path d="M18 21h6M21 18v6"/><circle cx="29" cy="20" r="1.6" class="f"/><circle cx="32" cy="23" r="1.6" class="f"/></svg>`,
  drive: `<svg viewBox="0 0 48 48"><rect x="8" y="10" width="32" height="28" rx="4"/><path d="M8 30h32"/><circle cx="33" cy="34" r="1.6" class="f"/><circle cx="24" cy="20" r="6"/><circle cx="24" cy="20" r="1.4" class="f"/></svg>`,
  picture: `<svg viewBox="0 0 48 48"><rect x="5" y="10" width="38" height="26" rx="3"/><path d="M17 42h14M24 36v6"/><path d="M24 15l2 5 5 2-5 2-2 5-2-5-5-2 5-2z"/></svg>`,
  burn: `<svg viewBox="0 0 48 48"><circle cx="22" cy="26" r="16"/><circle cx="22" cy="26" r="4"/><path d="M37 4c2 4 7 6 7 12a7 7 0 0 1-14 0c0-3 2-4 3-6 1 2 2 3 3 3 0-3 0-6 1-9z" class="fl"/></svg>`,
  copy: `<svg viewBox="0 0 48 48"><circle cx="15" cy="20" r="10"/><circle cx="15" cy="20" r="2.5"/><path d="M26 30h12M33 25l5 5-5 5"/><rect x="28" y="8" width="14" height="12" rx="2"/><path d="M31 14l2.5 2.5L39 11"/></svg>`,
  saves: `<svg viewBox="0 0 48 48"><path d="M12 6h20l6 6v30H12z"/><path d="M17 6v8M22 6v8M27 6v8"/><rect x="17" y="24" width="14" height="10" rx="2"/></svg>`,
  check: `<svg viewBox="0 0 48 48"><path d="M24 5l15 6v11c0 10-6 17-15 21C15 39 9 32 9 22V11z"/><path d="M17 24l5 5 9-10"/></svg>`,
  sites: `<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="17"/><path d="M7 24h34M24 7c6 6 6 28 0 34M24 7c-6 6-6 28 0 34"/></svg>`,
};
const RPILLARS = [
  ["play", "Play next", "#FFD43B"], ["picks", "Picks for you", "#B197FC"], ["drive", "Your drive", "#4DABF7"], ["picture", "Picture", "#63E6BE"],
  ["copy", "Copy and check", "#74C0FC"], ["burn", "Burn a disc", "#FF8787"], ["saves", "Save backups", "#69DB7C"], ["sites", "Your sites", "#ADB5BD"]];
const retroPillar = () => RPILLARS.some(p => p[0] === uiGet("retro_pillar")) ? uiGet("retro_pillar") : "play";

function pillarStatus(k) {
  const d = rS.d, sc = d?.scan, games = sc?.games || [], plan = retroPlan();
  if (k === "play") return plan[0] ? `Next: ${plan[0].name}` : "Add your PS2 games";
  if (k === "picks") return `${retroPicks().length} ideas`;
  if (k === "drive") return sc ? `${games.length + sc.ps1.length} games · ${fmtSize(sc.free)} free` : "Not connected";
  if (k === "picture") { const on = games.filter(g => g.cfg?.$EnableGSM === "1").length + (sc?.ps1 || []).filter(g => (g.flags || []).includes("$SMOOTH")).length; return sc ? `Sharp on ${on} of ${games.length + sc.ps1.length}` : "Set up guide"; }
  if (k === "copy") return d?.optical?.length ? "Disc drive ready" : "Check a copy";
  if (k === "burn") return d?.windows && d?.optical?.length ? "Burner ready" : "No burner found";
  if (k === "saves") return `${(d?.backups || []).length} ${(d?.backups || []).length === 1 ? "backup" : "backups"}`;
  return `${romSites().length} ${romSites().length === 1 ? "site" : "sites"}`;
}
/* the Retro Bay disc: iridescent data side, a striped sunset label, a clear hub; the shine stays still while the disc turns */
const RDISC = `<div class="rdisc" aria-hidden="true"><svg class="rdspin" viewBox="0 0 200 200">
  <defs>
    <linearGradient id="rdSun" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE066"/><stop offset=".5" stop-color="#FF8787"/><stop offset="1" stop-color="#DA77F2"/></linearGradient>
    <radialGradient id="rdLabel" cx=".5" cy=".35" r=".7"><stop offset="0" stop-color="#1C3270"/><stop offset="1" stop-color="#091330"/></radialGradient>
    <radialGradient id="rdHub" cx=".4" cy=".35" r=".8"><stop offset="0" stop-color="#F1F5FF" stop-opacity=".95"/><stop offset="1" stop-color="#8EA3CC" stop-opacity=".55"/></radialGradient>
    <clipPath id="rdSunClip"><circle cx="100" cy="100" r="44"/></clipPath>
    <path id="rdArc" d="M 100 100 m -55 0 a 55 55 0 1 1 110 0"/>
  </defs>
  <g fill="none" stroke="#fff">${[76, 80, 84, 88, 92].map((r, i) => `<circle cx="100" cy="100" r="${r}" stroke-opacity="${.04 + (i % 2) * .03}"/>`).join("")}
    <circle cx="100" cy="100" r="97" stroke-opacity=".35" stroke-width="1.5"/></g>
  <circle cx="100" cy="100" r="68" fill="url(#rdLabel)" stroke="#74C0FC" stroke-opacity=".55" stroke-width="1.2"/>
  <g clip-path="url(#rdSunClip)"><circle cx="100" cy="100" r="44" fill="url(#rdSun)"/>
    ${[[106, 3], [116, 4], [126, 5], [136, 6]].map(([y, h]) => `<rect x="50" y="${y}" width="100" height="${h}" fill="#0E1C44"/>`).join("")}</g>
  <text class="rdtext"><textPath href="#rdArc" startOffset="50%">RETRO BAY</textPath></text>
  <path d="M 64 150 l -9 -6 l 9 -6 z M 74 150 l -9 -6 l 9 -6 z" fill="#63E6BE" transform="rotate(38 100 100)" opacity=".9"/>
  <circle cx="100" cy="100" r="24" fill="url(#rdHub)"/>
  <circle cx="100" cy="100" r="17" fill="none" stroke="#0A1430" stroke-opacity=".35"/>
  <circle cx="100" cy="100" r="8.5" fill="#050A1A" stroke="#fff" stroke-opacity=".5"/>
</svg></div>`;
function retroHTML() {
  const d = rS.d;
  if (!d) { loadRetro(); return `${modTabs()}<div class="mwrap"><div class="news-loading"><span class="spinner"></span> Looking for your PS2's drive…</div></div>`; }
  loadRetroPicks();
  const sc = d.scan, dr = (d.drives || []).find(x => x.root === d.drive), cur = retroPillar();
  const used = sc && sc.total ? 1 - sc.free / sc.total : 0;
  const hero = `<section class="rhero">${RDISC}
    <div class="rhtext"><h1>Retro Bay</h1>
      <div class="rdrive ${sc ? "on" : ""}">${RICON.drive}<span>${sc ? esc(`${dr?.label || d.drive} · ${(dr?.fs || "").replace("EXFAT", "exFAT")}`) : "No PS2 drive plugged in"}</span>
        ${sc ? `<span class="rspace" title="${fmtSize(sc.total - sc.free)} used of ${fmtSize(sc.total)}"><i style="width:${Math.round(used * 100)}%"></i></span><small>${fmtSize(sc.free)} free</small>` : ""}
        <button class="ghost small" data-rlook title="Look for the drive again">⟳</button>
        ${driveChoice(d)}</div></div></section>`;
  const nav = `<nav class="rpillars" aria-label="Retro Bay">${RPILLARS.map(([k, l, c]) => `<button type="button" class="rpil ${k === cur ? "on" : ""}" data-rpillar="${k}" style="--pc:${c}" aria-pressed="${k === cur}">
      <span class="ric">${RICON[k]}</span><b>${l}</b><small>${esc(pillarStatus(k))}</small></button>`).join("")}</nav>`;
  const body = { play: playPillar, picks: picksPillar, drive: drivePillar, picture: picturePillar, copy: copyPillar, burn: burnPillar, saves: savesPillar, sites: sitesPillar }[cur]();
  const [, label, color] = RPILLARS.find(p => p[0] === cur);
  return `${modTabs()}<div class="mwrap retrowrap">${d.error ? `<p class="fine warnline">${esc(d.error)}</p>` : ""}${hero}${nav}
    <div id="retroJobs" class="rjobs">${jobsHTML()}</div>
    <section class="rpanel" style="--pc:${color}"><header><span class="ric">${RICON[cur]}</span><h2>${label}</h2>${body.side ? `<div class="rside">${body.side}</div>` : ""}</header>${body.html}</section>
  </div>`;
}
/* only drives with Open PS2 Loader's folders are offered; another drive only when you ask for it */
function driveChoice(d) {
  const opl = (d.drives || []).filter(x => x.opl || x.root === d.drive), other = (d.drives || []).filter(x => !opl.includes(x));
  if (opl.length < 2 && !other.length) return "";
  return `<select id="retroDrive" aria-label="Drive">${opl.map(x => `<option value="${esc(x.root)}" ${x.root === d.drive ? "selected" : ""}>${esc(`${x.label || x.root} (${x.root})`)}</option>`).join("")}
    ${!d.drive ? `<option value="" selected>Pick a drive</option>` : ""}${other.length ? `<optgroup label="Not set up for OPL yet">${other.map(x => `<option value="${esc(x.root)}">${esc(`${x.label || x.root} (${x.root}, ${x.fs})`)}</option>`).join("")}</optgroup>` : ""}</select>`;
}
const needDrive = what => `<div class="rempty">${RICON.drive}<b>Plug in your PS2's drive</b><small>The USB stick or hard drive Open PS2 Loader plays from. ${esc(what)}</small><button class="ghost" data-rlook>⟳ Look again</button></div>`;
const tip = t => `<span class="rtip" tabindex="0" title="${esc(t)}" aria-label="${esc(t)}">?</span>`;

/* the same bar as Library and Backlog: search, sort, Covers / List / Sidebar */
const RSORTS = {
  play: [["plan", "Plan order"], ["priority", "Sort by priority"], ["name", "Sort by name"], ["hours", "Most hours"], ["platform", "Sort by platform"]],
  picks: [["match", "Best match"], ["name", "Sort by name"], ["newest", "Newest first"], ["oldest", "Oldest first"], ["short", "Shortest first"]],
};
function retroBar(kind, count, modes) {
  const f = rS.f[kind];
  return `<div class="toolbar rtoolbar"><div class="line">
    <input class="search" data-rsearch="${kind}" type="search" placeholder="${kind === "play" ? "Search your PS2 and PS1 games" : "Search picks, studios, genres"}" value="${esc(f.q)}">
    <select class="pick" data-rsort="${kind}">${RSORTS[kind].map(([v, l]) => `<option value="${v}" ${f.sort === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    ${modes === "all" ? modeSwitch() : retroModeSwitch()}<span class="total">${count} ${count === 1 ? "game" : "games"}</span></div></div>`;
}
const rq = (q, text) => !q.trim() || text.toLowerCase().includes(q.trim().toLowerCase());

/* Play next: your PS2 and PS1 games as covers (or the list), like Backlog; the clock and Retro night on top */
const retroMode = () => state.mode === "list" ? "list" : "covers";
const retroModeSwitch = () => `<div class="seg mode" data-mode><button aria-pressed="${retroMode() === "covers"}" data-v="covers" title="Covers">▦ Covers</button><button aria-pressed="${retroMode() === "list"}" data-v="list" title="List">☰ List</button></div>`;
function playPillar() {
  const all = retroPlan(), now = state.retroNow, first = all[0], f = rS.f.play;
  if (!first) return { html: `<div class="rempty">${RICON.play}<b>No PS2 or PS1 games in your library yet</b><small>Add them with platform PS2 or PS1 and they line up here, shortest first.</small></div>` };
  const plan = all.filter(g => rq(f.q, `${g.name} ${g.genre} ${g.developer} ${g.platform}`));
  const order = Object.keys(PLAT), sorts = { priority: byPrio, name: (a, b) => a.name.localeCompare(b.name), hours: (a, b) => (b.hours ?? -1) - (a.hours ?? -1), platform: (a, b) => order.indexOf(a.platform) - order.indexOf(b.platform) || byPrio(a, b) };
  if (sorts[f.sort]) plan.sort(sorts[f.sort]);
  const end = new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0);
  const left = g => Math.max(1, Math.round(guessLength(g) - (g.hours || 0)));
  const timing = now && all.find(g => g.name === now.game);
  return {
    side: tip("Your PS2 and PS1 games that aren't finished, shortest series first. Masterlog can't see the PS2, so start the clock when you play; your phone has the same clock on each game's page."),
    html: `<div class="rnext">${timing ? `<span class="rlive"><i></i>Playing</span><b>${esc(timing.name)}</b><span class="muted">since ${new Date(now.since * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</span><button class="primary small" data-rclock="stop">Stop the clock (${Math.max(1, Math.round((Date.now() / 1000 - now.since) / 60))} min)</button>`
      : `<span class="rlabel">Next up</span><b>${esc(first.name)}</b><span class="muted">about ${left(first)} h to go · finish by ${end.toLocaleDateString(undefined, { day: "numeric", month: "long" })}</span><button class="primary small" data-rclock="${esc(first.name)}" ${now ? "disabled" : ""}>▶ Playing it now</button>`}</div>
      ${nightHTML()}
      ${retroBar("play", plan.length, "all")}
      ${!plan.length ? `<p class="empty">No games match that search.</p>` : state.mode === "side" ? sideHTML(plan) : state.mode === "list" ? gameListHTML(plan) : lazyCases(plan, "grid", 24)}`,
  };
}
/* Picks for you: games you don't own yet, drawn like Top 100's (press one to add it to your wishlist) */
function picksPillar() {
  const f = rS.f.picks;
  let picks = retroPicks().filter(({ c }) => rq(f.q, `${c.name} ${c.developer} ${c.genre} ${c.platform} ${c.series || ""}`));
  const sorts = { name: (a, b) => a.c.name.localeCompare(b.c.name), newest: (a, b) => b.c.year - a.c.year, oldest: (a, b) => a.c.year - b.c.year, short: (a, b) => a.c.hours - b.c.hours };
  if (sorts[f.sort]) picks.sort(sorts[f.sort]);
  picks = picks.slice(0, f.q || f.sort !== "match" ? 60 : 12);
  const tabs = [["ps2", "PS2"], ["deck", "Steam Deck"], ["all", "Everything"]];
  const cell = ({ c, why }) => {
    const dk = c.deck && c.platform !== "PS2" ? RETRO_DECK[c.deck.label] : null;
    return `<div class="rpcell"><button class="vcase" data-vgame="${esc(c.name)}" data-rplat="${esc(c.platform)}" title="${esc([c.why, ...why.map(w => w.replace(/<[^>]+>/g, ""))].join(" · "))}" aria-label="${esc(c.name)}: add to your wishlist">
      <div class="vbox"><div class="art virtual" data-vname="${esc(c.name)}"><span>${esc(c.name)}</span></div></div>
      <div class="label"><div class="name">${esc(c.name)}</div><div class="sub">${c.year} · ${esc(c.platform)} · about ${c.hours} h</div></div></button>
      <div class="rchips">${c.kind ? `<span class="rchip again">${esc(c.again)}</span>` : `<span class="rchip only">Only the original</span>`}${dk ? `<span class="rchip deck ${dk[1]}">${dk[0]}</span>` : ""}</div>
      ${why.length ? `<small class="rwhy">${why[0]}</small>` : ""}</div>`;
  };
  return {
    side: `<span class="mseg" role="group" aria-label="Where to play">${tabs.map(([k, l]) => `<button type="button" class="${rS.filter === k ? "on" : ""}" data-rfilter="${k}">${l}</button>`).join("")}</span><button class="ghost small" data-rshuffle>⟳ Other ideas</button>
      ${tip("From what you rate highly, your priorities, and series and studios you like. Never-remade games come first. Press a cover to add it to your wishlist. Deck labels come from community Steam Deck tests.")}`,
    html: !rS.picks ? `<div class="news-loading"><span class="spinner"></span> Finding games you'd like…</div>` : `${retroBar("picks", picks.length)}
      ${!picks.length ? `<p class="empty">Nothing matches that search.</p>` : retroMode() === "list" ? pickListHTML(picks) : `<div class="grid rpickgrid">${picks.map(cell).join("")}</div>`}`,
  };
}
function pickListHTML(picks) {
  return `<div class="sheet-wrap"><table class="sheet"><thead><tr><th>Game</th><th>Platform</th><th>Year</th><th>Studio</th><th>Length</th><th>Again?</th><th>Steam Deck</th><th>Why</th><th></th></tr></thead><tbody>
    ${picks.map(({ c, why }) => { const dk = c.deck && c.platform !== "PS2" ? RETRO_DECK[c.deck.label] : null; return `<tr><td><b>${esc(c.name)}</b></td><td>${esc(c.platform)}</td><td>${c.year}</td><td>${esc(c.developer)}</td><td>about ${c.hours} h</td>
      <td>${c.kind ? esc(c.again) : `<span class="rchip only">Only the original</span>`}</td><td>${dk ? `<span class="rchip deck ${dk[1]}">${dk[0]}</span>` : ""}</td><td class="muted">${why[0] || esc(c.why)}</td>
      <td><button class="ghost small" data-vgame="${esc(c.name)}" data-rplat="${esc(c.platform)}">+ Wishlist</button></td></tr>`; }).join("")}</tbody></table></div>`;
}
/* Your drive: PS2 and PS1 games on it */
function drivePillar() {
  const d = rS.d, sc = d.scan;
  if (!sc) return { html: needDrive("Masterlog finds it by its DVD and CD folders.") };
  const dr = (d.drives || []).find(x => x.root === d.drive);
  const list = [...sc.games.map(g => ({ ...g, plat: "PS2" })), ...sc.ps1.map(g => ({ ...g, plat: "PS1" }))];
  return {
    side: `<button class="primary small" data-radd>+ Add a PS2 game</button>${sc.pops_ready ? `<button class="ghost small" data-rps1="ps2">+ Add a PS1 game</button>` : ""}<button class="ghost small" data-rcovers>Fill in covers</button>`,
    html: `${dr && !dr.ok_fs ? `<p class="rwarn">This drive is ${esc(dr.fs || "an unknown format")}. OPL needs exFAT or FAT32.</p>` : ""}
      ${list.length ? `<div class="rshelf">${list.map(driveCardHTML).join("")}</div>` : `<p class="muted">No games on this drive yet.</p>`}
      ${sc.pops_ready ? "" : `<div class="rmini">${RICON.saves}<div><b>PS1 games on the PS2</b><small>POPStarter needs two files you supply, once per drive.</small></div><button class="ghost small" data-rpops>Set up…</button></div>`}`,
  };
}
function driveCardHTML(g) {
  const lg = g.library ? retroGame(g.library) : null;
  return `<div class="rdg">${lg ? caseHTML(lg, { noLabel: true }) : `<span class="rnocase"><b>${esc(g.title)}</b></span>`}
    <b>${esc(lg?.name || g.title)}</b><small><span class="rtag ${g.plat.toLowerCase()}">${g.plat}</span> ${esc(fmtSize(g.size))}${g.plat === "PS2" && !g.cover ? " · no cover" : ""}</small>
    ${g.plat === "PS2" ? `<button class="rx" data-rdel="${esc(g.file)}" data-rtitle="${esc(g.title)}" title="Remove from the drive" aria-label="Remove ${esc(g.title)} from the drive">×</button>` : ""}</div>`;
}

/* Picture: the set-up guide, then the tools, then each game */
const RART = {
  cable: `<svg viewBox="0 0 240 150" class="rart"><rect x="0" y="0" width="240" height="150" rx="10" class="bg"/>
    <path d="M24 92c24 0 30-40 62-40" class="wire"/><rect x="12" y="84" width="22" height="18" rx="4" class="dev"/>
    ${[["#51CF66", 0], ["#4DABF7", 1], ["#FF6B6B", 2], ["#F1F3F5", 3], ["#FF6B6B", 4]].map(([c, i]) => `<path d="M86 52c14 0 20 ${-22 + i * 11} 38 ${-22 + i * 11}" class="wire"/><rect x="122" y="${24 + i * 11}" width="18" height="8" rx="2" fill="${c}"/>`).join("")}
    <rect x="160" y="60" width="64" height="44" rx="6" class="dev"/><text x="192" y="78" class="lbl">CONVERTER</text>
    <rect x="182" y="88" width="20" height="8" rx="2" class="port"/><text x="192" y="118" class="sm">HDMI out</text>
    <text x="60" y="130" class="sm">Component cable</text></svg>`,
  plug: `<svg viewBox="0 0 240 150" class="rart"><rect x="0" y="0" width="240" height="150" rx="10" class="bg"/>
    <rect x="12" y="70" width="58" height="34" rx="4" class="dev"/><path d="M18 80h46" class="ln"/><text x="41" y="120" class="sm">PS2</text>
    <path d="M70 90c16 0 18-10 32-10" class="wire g"/><path d="M70 94c16 0 18-10 32-10" class="wire b"/><path d="M70 98c16 0 18-10 32-10" class="wire r"/>
    <rect x="102" y="72" width="40" height="26" rx="4" class="dev"/><text x="122" y="118" class="sm">Converter</text>
    <path d="M142 84h22" class="wire h"/><rect x="164" y="40" width="66" height="46" rx="4" class="tv"/><rect x="170" y="46" width="54" height="34" rx="2" class="scr"/><path d="M190 86v8h14v-8" class="ln"/>
    <text x="197" y="108" class="sm">TV (HDMI)</text><path d="M122 98v18" class="ln dash"/><text x="122" y="138" class="sm">USB for power</text></svg>`,
  menu: `<svg viewBox="0 0 240 150" class="rart"><rect x="0" y="0" width="240" height="150" rx="10" class="bg"/>
    <rect x="20" y="14" width="200" height="118" rx="6" class="tv"/><rect x="28" y="22" width="184" height="102" rx="3" class="scr"/>
    <text x="40" y="40" class="mt">System Configuration</text>
    ${["Clock Adjustment", "Screen Size", "DIGITAL OUT (OPTICAL)", "Component Video Out", "Language"].map((t, i) => `<rect x="36" y="${48 + i * 14}" width="168" height="12" rx="2" class="${i === 3 ? "hl" : "row"}"/><text x="42" y="${57 + i * 14}" class="${i === 3 ? "mi on" : "mi"}">${t}${i === 3 ? "   Y Cb/Pb Cr/Pr" : ""}</text>`).join("")}</svg>`,
  scene: `<svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="rsky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2B1B5C"/><stop offset=".6" stop-color="#C2477A"/><stop offset="1" stop-color="#FFB86B"/></linearGradient></defs>
    <rect width="320" height="180" fill="url(#rsky)"/><circle cx="230" cy="92" r="34" fill="#FFD43B" opacity=".9"/>
    <path d="M0 120l40-34 30 22 46-48 40 40 30-18 50 30 40-26 44 34V180H0z" fill="#3B1F6E"/><path d="M0 132l60-20 50 16 60-26 60 22 50-14 40 12V180H0z" fill="#22134A"/>
    <rect y="140" width="320" height="40" fill="#120A2E"/>${[0, 1, 2, 3, 4, 5, 6, 7, 8].map(i => `<path d="M160 140L${-120 + i * 70} 180" stroke="#E64980" stroke-width="1" opacity=".7"/>`).join("")}
    ${[146, 154, 166].map(y => `<path d="M0 ${y}H320" stroke="#E64980" stroke-width="1" opacity=".6"/>`).join("")}
    <path d="M150 150l10-16 10 16-10-4z" fill="#F1F3F5"/><text x="12" y="20" font-family="monospace" font-size="11" fill="#fff">SCORE 004210</text><text x="248" y="20" font-family="monospace" font-size="11" fill="#fff">x3</text></svg>`,
};
function picturePillar() {
  const sc = rS.d?.scan;
  const steps = [["cable", "Get the cable and a converter", "A PS2 component cable (one plug for the PS2, five at the other end) and a component to HDMI converter. Both are on Amazon, eBay and other marketplaces."],
    ["plug", "Connect it", "Green, blue and red to the converter's Y, Pb, Pr; white and red to its audio. Its HDMI goes to the TV, its USB to any port for power."],
    ["menu", "Switch the PS2 to component", "Start the PS2 without a disc, open System Configuration, and set Component Video Out to Y Cb/Pb Cr/Pr."]];
  const all = sc ? [...sc.games, ...sc.ps1] : [];
  const sharp = sc ? sc.games.filter(g => g.cfg?.$EnableGSM === "1").length + sc.ps1.filter(g => (g.flags || []).includes("$SMOOTH")).length : 0;
  const wide = sc ? sc.games.filter(g => g.cfg?.$EnableCheat === "1").length + sc.ps1.filter(g => (g.flags || []).includes("$WIDESCREEN")).length : 0;
  return {
    side: tip("Works on the real PS2, for games on its drive: PS2 games through Open PS2 Loader's GSM, PS1 games through POPStarter. On the Steam Deck, PCSX2 and DuckStation sharpen games by themselves."),
    html: `<h3 class="rsub2">Set up once</h3>
      <ol class="rguide">${steps.map(([k, t, c], i) => `<li><div class="rillu">${RART[k]}</div><div class="rgcap"><span class="rnum">${i + 1}</span><b>${t}</b><small>${c}</small></div></li>`).join("")}</ol>
      <h3 class="rsub2">Make it better</h3>
      <div class="rtools">
        <div class="rtool"><div class="rba" style="--x:50%"><div class="rbab">${RART.scene}</div><div class="rbaa">${RART.scene}</div><i class="rbaline"></i>
            <span class="rbal">Before · 480i</span><span class="rbar2">After · 480p</span><input type="range" min="0" max="100" value="50" aria-label="Before and after" data-rba></div>
          <b>Sharper picture</b><small>Each game sends a progressive picture instead of the blurry, shimmering one.</small>
          <div class="rtoolact">${sc ? `<button class="primary small" data-rgsmall ${all.length ? "" : "disabled"}>Turn on for every game</button><span class="rstat">${sharp} of ${all.length} on</span>` : `<span class="rstat">Plug in the drive to use it</span>`}</div>
          <label class="rswitch"><input type="checkbox" id="retroGsmAuto" ${state.settings.retro_gsm_auto ? "checked" : ""}><span></span> Also for games I add later</label></div>
        <div class="rtool"><div class="rexample">${tvSVG("black")}<span class="rarrow">→</span>${tvSVG("ok")}</div>
          <b>Black screen fix</b><small>If a game shows nothing, press Fix on it below. Each press tries the next mode, then turns it off.</small></div>
        <div class="rtool"><div class="rexample">${tvSVG("narrow")}<span class="rarrow">→</span>${tvSVG("wide")}</div>
          <b>Widescreen</b><small>Patches from the PS2-Widescreen project draw the game in 16:9 instead of stretching it. Set the TV to 16:9.</small>
          <div class="rtoolact">${sc ? `<button class="ghost small" data-rwsall ${all.length ? "" : "disabled"}>Turn on where there's a patch</button><span class="rstat">${wide} of ${all.length} on</span>` : ""}</div></div>
      </div>
      <h3 class="rsub2">Each game</h3>
      ${sc ? (all.length ? `<div class="rpgames">${sc.games.map(g => picRowHTML(g, "PS2")).join("")}${sc.ps1.map(g => picRowHTML(g, "PS1")).join("")}</div>` : `<p class="muted">No games on the drive yet.</p>`) : needDrive("Picture settings live on the drive, next to each game.")}`,
  };
}
function tvSVG(kind) {
  const inner = kind === "black" ? `<rect x="6" y="6" width="68" height="40" fill="#05070F"/><text x="40" y="30" class="sm" fill="#5C6B8A">No signal</text>`
    : kind === "narrow" ? `<rect x="6" y="6" width="68" height="40" fill="#05070F"/><rect x="18" y="6" width="44" height="40" fill="url(#rtvg)"/><circle cx="40" cy="26" r="7" fill="#FFD43B" transform="scale(1 1)"/>`
    : `<rect x="6" y="6" width="68" height="40" fill="url(#rtvg)"/><circle cx="40" cy="26" r="7" fill="#FFD43B"/>`;
  return `<svg viewBox="0 0 80 64" class="rtv"><defs><linearGradient id="rtvg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3B5BDB"/><stop offset="1" stop-color="#E64980"/></linearGradient></defs>
    <rect x="1" y="1" width="78" height="50" rx="4" class="tvb"/>${inner}<path d="M30 52v6h20v-6" class="tvs"/></svg>`;
}
function picRowHTML(g, plat) {
  const lg = g.library ? retroGame(g.library) : null, name = lg?.name || g.title;
  if (plat === "PS2") {
    const cfg = g.cfg || {}, on = cfg.$GSMSource === "1" && cfg.$EnableGSM === "1", mode = on ? +cfg.$GSMVMode : null;
    const modes = [[null, "Off"], [8, "480p"], [9, "576p"], [10, "720p"], [11, "1080i"]];
    const bad = gsmBad().includes(g.startup);
    return `<div class="rpg ${bad ? "bad" : ""}"><span class="rtag ps2">PS2</span><b>${esc(name)}${bad ? `<em class="rwarnline">Showed a black screen with Sharper picture</em>` : ""}</b>
      <label class="rsel">Picture <select data-rgsm="${esc(g.startup || "")}" aria-label="Picture for ${esc(name)}">${modes.map(([m, l]) => `<option value="${m ?? "off"}" ${m === mode ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="rswitch"><input type="checkbox" data-rws="${esc(g.startup || "")}" ${cfg.$EnableCheat === "1" ? "checked" : ""}><span></span> Widescreen</label>
      <button class="ghost small" data-rgsmnext="${esc(g.startup || "")}" ${on ? "" : "disabled"}>Fix black screen</button></div>`;
  }
  const f = new Set(g.flags || []), mode = f.has("$480p") ? "480p" : f.has("$SMOOTH") ? "smooth" : "off";
  return `<div class="rpg"><span class="rtag ps1">PS1</span><b>${esc(name)}</b>
    <label class="rsel">Picture <select data-rps1pic="${esc(g.title)}" aria-label="Picture for ${esc(name)}">${[["off", "Off"], ["smooth", "Smooth"], ["480p", "Smooth + 480p"]].map(([v, l]) => `<option value="${v}" ${v === mode ? "selected" : ""}>${l}</option>`).join("")}</select></label>
    <label class="rswitch"><input type="checkbox" data-rps1ws="${esc(g.title)}" ${f.has("$WIDESCREEN") ? "checked" : ""}><span></span> Widescreen</label>
    <button class="ghost small" data-rps1fix="${esc(g.title)}">Fix black screen</button></div>`;
}

/* Copy and check: discs to the drive or this PC, Redump checks, PS1 games to the Deck */
function copyPillar() {
  const d = rS.d, c = rS.check, emu = d.emu_root;
  return {
    html: `<div class="rcards">
      <div class="rc">${RICON.copy}<b>Copy a disc</b><small>Your PS2 disc, straight to the drive with its cover, or to this PC. 10 to 25 minutes.</small>
        <button class="primary small" data-rrip ${d.optical?.length ? "" : "disabled"}>Copy the disc</button>${d.optical?.length ? "" : `<em>No disc drive found</em>`}</div>
      <div class="rc">${RICON.check}<b>Check a copy</b><small>Is it a perfect 1:1 copy? Compared with Redump's list of disc checksums.</small>
        <button class="ghost small" data-rcheck>Pick a copy…</button>
        ${c ? `<em class="${c.perfect ? "good" : "warn"}">${c.perfect ? `Perfect copy of ${esc(c.name)}` : "Not on Redump's list. It may still play; copy it again to be sure."}</em>` : ""}</div>
      <div class="rc">${RICON.play}<b>PS1 game to the Deck</b><small>Your .bin and .cue go into EmuDeck's psx folder for DuckStation. It needs your own console's BIOS.</small>
        <button class="ghost small" data-rps1="deck" ${emu ? "" : "disabled"}>Pick a PS1 game…</button>${emu ? "" : `<em>EmuDeck not found</em>`}</div></div>`,
  };
}
/* Burn a disc */
function burnPillar() {
  const d = rS.d, pr = d?.presets, b = rS.burn;
  if (!pr) return { html: "" };
  const c = pr.consoles[b.console], m = c?.media[b.media];
  const can = d.windows && d.optical?.length && b.file && m?.burn && !["no", "avoid"].includes(m.status);
  return {
    side: tip("Burned discs are harder on the PS2's laser than originals; the drive is the gentler way to play. PS2 DVDs get the ESR patch on a copy; your file stays as it is."),
    html: `<div class="rsteprow"><span class="rnum">1</span><span class="mseg" role="group" aria-label="Console">${Object.entries(pr.consoles).map(([k, x]) => `<button type="button" class="${k === b.console ? "on" : ""}" data-rbcon="${esc(k)}">${esc(x.label)}</button>`).join("")}</span></div>
      <div class="rsteprow"><span class="rnum">2</span><div class="rmedia">${pr.media.map(k => { const x = c.media[k]; return `<button type="button" class="rm ${x.status} ${k === b.media ? "on" : ""}" data-rbmed="${esc(k)}"><b>${esc(k)}</b><small>${RETRO_STATUS[x.status]}</small></button>`; }).join("")}</div></div>
      <p class="rnote ${m.status}"><b>${RETRO_STATUS[m.status]}.</b> ${esc(m.note)} ${esc(c.how)}</p>
      <div class="rsteprow"><span class="rnum">3</span><button class="ghost" data-rbpick>${b.file ? "Another game…" : "Pick your game (.iso)…"}</button>
        ${b.file ? `<span class="rfile"><b>${esc(b.file.title)}</b> <small>${esc([b.file.serial, fmtSize(b.file.size)].filter(Boolean).join(" · "))}</small></span>` : ""}
        ${d.optical?.length > 1 ? `<select id="retroBurner" aria-label="Burner">${d.optical.map(o => `<option value="${esc(o.root)}" ${o.root === b.letter ? "selected" : ""}>${esc(o.root)}</option>`).join("")}</select>` : ""}
        <span class="spacer"></span><button class="primary" data-rburn ${can ? "" : "disabled"}>Burn</button></div>
      ${!d.windows ? `<p class="rwarn">Burning works on Windows.</p>` : !d.optical?.length ? `<p class="rwarn">No disc burner found. A USB DVD burner works too.</p>` : ""}`,
  };
}
/* Save backups */
function savesPillar() {
  const b = rS.d?.backups || [], sc = rS.d?.scan;
  return {
    side: `${sc ? `<button class="ghost small" data-rbackup>Back up now</button>` : ""}<button class="ghost small" data-rbfolder>Open folder</button>${tip("The drive's virtual memory cards (VMC) and PS1 saves are copied to this PC whenever the drive is plugged in and something changed. Saves on the PS2's own memory card stay there.")}`,
    html: b.length ? `<ul class="rbackups">${b.slice(0, 8).map(x => `<li>${RICON.saves}<b>${esc(x.name)}</b><small>${x.files} ${x.files === 1 ? "card" : "cards"} · ${fmtSize(x.size)}</small>${sc ? `<button class="ghost small" data-rrestore="${esc(x.name)}">Put back</button>` : ""}</li>`).join("")}</ul>`
      : `<div class="rempty">${RICON.saves}<b>No backups yet</b><small>Turn on a virtual memory card (VMC) for a game in OPL, and Masterlog backs it up from the drive.</small></div>`,
  };
}
function sitesPillar() {
  return { side: tip("The same list as Emulation. Only sites you add; Masterlog doesn't list or suggest any."), html: yourSitesHTML() };
}
function nightHTML() {
  const n = state.settings.retro_night && typeof state.settings.retro_night === "object" ? state.settings.retro_night : { on: false, day: 4, time: "20:00" };
  const today = (new Date().getDay() + 6) % 7;
  return `<div class="rnight ${n.on ? "on" : ""}"><span class="rmoon" aria-hidden="true">☾</span><label class="rswitch"><input type="checkbox" id="retroNightOn" ${n.on ? "checked" : ""}><span></span> <b>Retro night</b></label>
    <select id="retroNightDay" aria-label="Day">${DAYS.map((x, i) => `<option value="${i}" ${+n.day === i ? "selected" : ""}>${x}s</option>`).join("")}</select>
    <input type="time" id="retroNightTime" value="${esc(n.time || "20:00")}" aria-label="Time">
    <small>${n.on ? (+n.day === today ? "Tonight! " : "") + "A reminder an hour before and at the start." : "One evening a week for the PS2."}</small></div>`;
}
function saveNight() {
  const first = retroPlan()[0];
  const n = { on: $("#retroNightOn").checked, day: +$("#retroNightDay").value, time: $("#retroNightTime").value || "20:00", next: first?.name || "" };
  state.settings.retro_night = n;
  api?.set_pref("retro_night", n);
  modRepaint();
}

/* ----- adding a game: pick → what it is → Add ----- */
async function retroAdd() {
  const f = await Promise.resolve(api.retro_pick("game")).catch(e => ({ error: String(e) }));
  if (!f) return;
  if (f.error) return toast(f.error, "err");
  if (f.kind === "ps1") return toast("That's a PS1 game. Use PS1 games further down.", "err");
  const d = sheetDialog("retroDlg", "rdlg");
  d.innerHTML = `<div class="xbody"><h2>${esc(f.title)}</h2>
    <dl class="mkv"><dt>Disc</dt><dd>${esc([f.serial, f.region, f.media].filter(Boolean).join(" · "))}</dd><dt>Size</dt><dd>${fmtSize(f.size)}</dd>
      <dt>In your library</dt><dd>${f.library ? esc(f.library) : "Not yet"}</dd><dt>Goes to</dt><dd>${esc(rS.d.drive)}${esc(f.media || "DVD")}, with its cover</dd></dl>
    ${f.patched ? `<p class="fine warnline">This copy has the ESR patch. It still plays from the drive.</p>` : ""}
    <div class="row"><button class="ghost" data-rclose>Cancel</button><span class="spacer"></span><button class="primary" data-rgo="${esc(f.path)}">Add to the drive</button></div></div>`;
  if (!d.open) d.showModal();
}
async function retroRip() {
  const o = rS.d?.optical || [];
  if (!o.length) return;
  const letter = o.length === 1 ? o[0].root : rS.burn.letter || o[0].root;
  toast("Reading the disc…");
  const i = await Promise.resolve(api.retro_disc(letter)).catch(e => ({ error: String(e) }));
  if (!i || i.error) return toast(i?.error || "No disc found.", "err");
  const d = sheetDialog("retroDlg", "rdlg");
  d.innerHTML = `<div class="xbody"><h2>${esc(i.title || "Your disc")}</h2>
    <dl class="mkv"><dt>Disc</dt><dd>${esc([i.serial, i.region, i.kind === "ps2" ? "PS2" : i.kind === "ps1" ? "PS1" : ""].filter(Boolean).join(" · "))}</dd><dt>In your library</dt><dd>${i.library ? esc(i.library) : "Not yet"}</dd></dl>
    <p class="fine">Copies your disc straight onto the PS2's drive with its cover, then checks the copy against Redump. A DVD takes 10 to 25 minutes.</p>
    <div class="row"><button class="ghost" data-rclose>Cancel</button><span class="spacer"></span>${i.kind === "ps2" ? `<button class="ghost" data-rripgo="pc" data-l="${esc(letter)}">Keep a copy on this PC</button><button class="primary" data-rripgo="drive" data-l="${esc(letter)}">Copy to the drive</button>` : `<span class="fine">Only PS2 discs can be copied for now.</span>`}</div></div>`;
  if (!d.open) d.showModal();
}

document.addEventListener("click", async e => {
  const t = e.target;
  if (!t.closest?.(".retrowrap, #retroDlg")) return;
  const q = s => t.closest(s);
  const drive = rS.d?.drive;
  let x;
  if (q("[data-rlook]")) return loadRetro(drive);
  if (q("[data-radd]")) return retroAdd();
  if (q("[data-rrip]")) return retroRip();
  if (q("[data-rclose]")) return $("#retroDlg")?.close();
  if ((x = q("[data-rgo]"))) { $("#retroDlg").close(); return trackJob(await Promise.resolve(api.retro_install(x.dataset.rgo, drive)).catch(er => ({ error: String(er) })), r => toast(`${r.title} is on the drive${r.cover ? ", with its cover" : ""}.`, "ok")); }
  if ((x = q("[data-rripgo]"))) {
    $("#retroDlg").close();
    return trackJob(await Promise.resolve(api.retro_rip(x.dataset.l, x.dataset.rripgo === "drive" ? drive : null)).catch(er => ({ error: String(er) })),
      r => toast(`${r.title} copied. ${r.check?.perfect ? "Perfect copy, it matches Redump." : r.check?.error ? "" : "It isn't on Redump's list: it may still play, or copy it again."}`, r.check?.perfect ? "ok" : ""));
  }
  if ((x = q("[data-rcancel]"))) return api.retro_cancel(x.dataset.rcancel);
  if (q("[data-rcovers]")) return trackJob(await Promise.resolve(api.retro_covers(drive)).catch(er => ({ error: String(er) })), r => toast(`Covers added for ${r.covers} of ${r.games} games.`, "ok"));
  if ((x = q("[data-rgsmnext]"))) {
    const st = x.dataset.rgsmnext, r = await api.retro_gsm(drive, st, "next");
    if (r?.error) toast(r.error, "err");
    else if (r.on) toast(`Now ${r.label}. Try the game again.`, "ok");
    else { markGsm(st, true); toast("Sharper picture is off for this game. Masterlog will warn you if you turn it on again.", "ok"); }
    return loadRetro(drive);
  }
  if (q("[data-rgsmall]")) {
    let skipped = 0;
    for (const g of rS.d?.scan?.games || []) if (g.startup) { if (gsmBad().includes(g.startup)) skipped++; else await api.retro_gsm(drive, g.startup, "auto"); }
    for (const g of rS.d?.scan?.ps1 || []) if (!(g.flags || []).includes("$SMOOTH")) await api.retro_ps1_picture(drive, g.title, { mode: "smooth" });
    toast(`Sharper picture is on for every game on the drive${skipped ? `, except ${skipped} that showed a black screen with it` : ""}.`, "ok");
    return loadRetro(drive);
  }
  if ((x = q("[data-rdel]"))) {
    if (!x.dataset.sure) { x.dataset.sure = "1"; x.textContent = "Remove it? Press again"; return; }
    const r = await api.retro_remove(drive, x.dataset.rdel);
    if (r?.error) toast(r.error, "err"); else toast(`${x.dataset.rtitle} removed from the drive. Your disc and library are untouched.`, "ok");
    return loadRetro(drive);
  }
  if ((x = q("[data-vgame][data-rplat]"))) { const pl = x.dataset.rplat; setTimeout(() => { const f = $("#addForm"); if (f?.elements?.platform) f.elements.platform.value = pl; }, 0); return; }
  if ((x = q("[data-rpillar]"))) { uiSet("retro_pillar", x.dataset.rpillar); try { FX.play.move(); } catch {} return modRepaint(); }
  if (q("[data-rwsall]")) {
    let ok = 0;
    for (const g of rS.d?.scan?.games || []) if (g.startup && g.cfg?.$EnableCheat !== "1") { const r = await api.retro_widescreen(drive, g.startup, true); if (!r?.error) ok++; }
    for (const g of rS.d?.scan?.ps1 || []) if (!(g.flags || []).includes("$WIDESCREEN")) { const r = await api.retro_ps1_picture(drive, g.title, { wide: true }); if (!r?.error) ok++; }
    toast(ok ? `Widescreen is on for ${ok} more ${ok === 1 ? "game" : "games"}. Set your TV to 16:9 for them.` : "No more widescreen patches found for these games.", ok ? "ok" : "");
    return loadRetro(drive);
  }
  if ((x = q("[data-rps1fix]"))) { const r = await api.retro_ps1_picture(drive, x.dataset.rps1fix, "fix"); if (r?.error) toast(r.error, "err"); else toast("Changed. Try the game again.", "ok"); return loadRetro(drive); }
  if ((x = q("[data-rfilter]"))) { rS.filter = x.dataset.rfilter; rS.seed = 0; return modRepaint(); }
  if (q("[data-rshuffle]")) { rS.seed++; try { FX.play.move(); } catch {} return modRepaint(); }
  if ((x = q("[data-rwish]"))) {
    x.disabled = true;
    const res = await Promise.resolve(api.add("games", { name: x.dataset.rwish, status: "Wishlist", platform: x.dataset.rplat })).catch(er => ({ error: String(er) }));
    if (!res || res.error) { x.disabled = false; return toast(`Couldn't add it: ${res?.error || "no connection"}`, "err"); }
    toast(`${x.dataset.rwish} is on your wishlist.`, "ok");
    return sync(true);
  }
  if ((x = q("[data-rclock]"))) {
    const stop = x.dataset.rclock === "stop";
    const r = await api.retro_session(stop ? state.retroNow?.game : x.dataset.rclock, stop ? "stop" : "start");
    if (r?.error) return toast(r.error, "err");
    state.retroNow = stop ? null : { game: x.dataset.rclock, since: r.since };
    if (stop && r.minutes) toast(`${r.minutes} minutes added to your play time.`, "ok");
    return modRepaint();
  }
  if ((x = q("[data-rbcon]"))) { rS.burn.console = x.dataset.rbcon; const m = rS.d.presets.consoles[rS.burn.console].media; rS.burn.media = ["best", "ok", "needs"].map(st => Object.keys(m).find(k => m[k].status === st)).find(Boolean) || rS.burn.media; return modRepaint(); }
  if ((x = q("[data-rbmed]"))) { rS.burn.media = x.dataset.rbmed; return modRepaint(); }
  if (q("[data-rbpick]")) { const f = await Promise.resolve(api.retro_pick("game")).catch(er => ({ error: String(er) })); if (f?.error) return toast(f.error, "err"); if (f) { rS.burn.file = f; modRepaint(); } return; }
  if (q("[data-rburn]")) {
    const b = rS.burn;
    if (!b.sure) { b.sure = true; toast(`Put a blank ${b.media} in ${b.letter} and press Burn again.`); return; }
    b.sure = false;
    return trackJob(await Promise.resolve(api.retro_burn(b.file.path, b.letter, b.console, b.media)).catch(er => ({ error: String(er) })), () => toast(`${b.file.title} is burned. ${b.console === "PS2" && b.media.startsWith("DVD") ? "Start it with ESR from FreeMcBoot." : ""}`, "ok"));
  }
  if (q("[data-rcheck]")) {
    const f = await Promise.resolve(api.retro_pick("game")).catch(er => ({ error: String(er) }));
    if (!f) return;
    if (f.error) return toast(f.error, "err");
    return trackJob(await api.retro_check(f.path), r => { rS.check = r; modRepaint(); });
  }
  if ((x = q("[data-rps1]"))) {
    const f = await Promise.resolve(api.retro_pick("ps1")).catch(er => ({ error: String(er) }));
    if (!f) return;
    if (f.error) return toast(f.error, "err");
    return trackJob(await api.retro_ps1_add(f.path, x.dataset.rps1, drive), r => toast(x.dataset.rps1 === "deck" ? `Copied to ${r.folder}. It shows up in DuckStation and Masterlog's Emulation.` : `${r.title} is on the drive. Find it in OPL's Apps.`, "ok"));
  }
  if (q("[data-rpops]")) {
    toast("First pick POPSTARTER.ELF, then POPS_IOX.PAK.");
    const elf = await api.retro_pick("elf"); if (!elf) return;
    const pak = await api.retro_pick("pak"); if (!pak) return;
    const r = await api.retro_pops_setup(drive, elf.path, pak.path);
    if (r?.error) return toast(r.error, "err");
    toast("POPStarter is set up on this drive.", "ok");
    return loadRetro(drive);
  }
  if (q("[data-rbackup]")) { const r = await api.retro_backup(drive); if (r?.error) return toast(r.error, "err"); toast(r.made ? `Backed up ${r.files} memory ${r.files === 1 ? "card" : "cards"}.` : r.files ? "Nothing changed since the last backup." : "No memory cards on the drive yet.", "ok"); return loadRetro(drive); }
  if (q("[data-rbfolder]")) return api.retro_open_backups();
  if ((x = q("[data-rrestore]"))) {
    if (!x.dataset.sure) { x.dataset.sure = "1"; x.textContent = "Replace the drive's saves? Press again"; return; }
    const r = await api.retro_restore(x.dataset.rrestore, drive);
    if (r?.error) return toast(r.error, "err");
    toast("Saves put back. What was on the drive was backed up first.", "ok");
    return loadRetro(drive);
  }
});
document.addEventListener("change", async e => {
  const t = e.target;
  if (!t.closest?.(".retrowrap")) return;
  const drive = rS.d?.drive;
  if (t.dataset.rsort) { rS.f[t.dataset.rsort].sort = t.value; return modRepaint(); }
  if (t.id === "retroDrive") return t.value && loadRetro(t.value);
  if (t.id === "retroBurner") { rS.burn.letter = t.value; return; }
  if (t.dataset.rgsm != null) {
    const st = t.dataset.rgsm, m = t.value === "off" ? null : +t.value;
    const r = await api.retro_gsm(drive, st, m);
    if (r?.error) toast(r.error, "err");
    else if (m != null && gsmBad().includes(st)) toast("Careful: this game showed a black screen with Sharper picture before. If it does again, press Fix black screen.", "err");
    else if (m === 10 || m === 11) toast("720p and 1080i work in fewer games than 480p. If the TV shows nothing, press Fix black screen.");
    if (m == null && !r?.error) markGsm(st, false);
    return loadRetro(drive);
  }
  if (t.dataset.rps1pic != null) { const r = await api.retro_ps1_picture(drive, t.dataset.rps1pic, { mode: t.value }); if (r?.error) toast(r.error, "err"); else if (t.value === "480p") toast("480p doesn't work in every PS1 game. If the TV shows nothing, press Fix black screen."); return loadRetro(drive); }
  if (t.dataset.rps1ws != null) { const r = await api.retro_ps1_picture(drive, t.dataset.rps1ws, { wide: t.checked }); if (r?.error) { t.checked = !t.checked; toast(r.error, "err"); } else if (t.checked) toast("Widescreen is on. It stretches 3D scenes, not menus or text. Set your TV to 16:9.", "ok"); return loadRetro(drive); }
  if (t.dataset.rws != null) { const r = await api.retro_widescreen(drive, t.dataset.rws, t.checked); if (r?.error) { t.checked = false; toast(r.error, "err"); } else toast(t.checked ? "Widescreen patch added. Set your TV to 16:9 for this game." : "Widescreen is off for this game.", "ok"); return; }
  if (t.id === "retroGsmAuto") { state.settings.retro_gsm_auto = t.checked; api?.set_pref("retro_gsm_auto", t.checked); return; }
  if (["retroNightOn", "retroNightDay", "retroNightTime"].includes(t.id)) return saveNight();
});
async function pollRetroNow() { const n = await Promise.resolve(api?.now_playing?.()).catch(() => null); state.retroNow = n && n.via === "PS2" ? n : null; }
setTimeout(() => { if (api?.now_playing) pollRetroNow(); }, 3000);
let rsearchT;
document.addEventListener("input", e => {
  const t = e.target, k = t.dataset?.rsearch;
  if (!k) return;
  clearTimeout(rsearchT);
  rsearchT = setTimeout(() => { rS.f[k].q = t.value; const pos = t.selectionStart; modRepaint(); const n = document.querySelector(`[data-rsearch="${k}"]`); n?.focus(); n?.setSelectionRange(pos, pos); }, 160);
});
document.addEventListener("input", e => { const t = e.target; if (t.dataset?.rba != null) t.closest(".rba")?.style.setProperty("--x", `${t.value}%`); });
