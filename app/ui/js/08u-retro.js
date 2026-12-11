/* Masterlog front end, part 8u: Masterlog 2.4 Retro Bay, the fourth Modding tab.
   Your PS2's drive (games, covers, a sharper picture, widescreen, space left), copying your own discs to it, burning
   them with presets for each console and disc, PS1 games (on the PS2 through POPStarter, or on the Deck), save backups,
   a check that a copy is perfect, retro picks that fit your taste with a Runs on Deck label, your starter plan with a
   play clock for the real console, Retro night, and Your sites (the same list as Emulation).
   Masterlog never downloads games, BIOS files or Sony's PS1 emulator. */
"use strict";

const rS = { d: null, busy: false, picks: null, picksBusy: false, filter: "ps2", seed: 0, jobs: new Map(), burn: { console: "PS2", media: "DVD-R", file: null, letter: "" }, check: null, pops: {}, ps1: null };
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
function pickCardHTML({ c, why }) {
  const dk = c.deck && c.platform !== "PS2" ? RETRO_DECK[c.deck.label] : null;
  const chips = [`<span class="rchip plat">${esc(c.platform)}</span>`, c.kind ? `<span class="rchip again">${esc(c.again)}</span>` : `<span class="rchip only">Only the original</span>`,
    dk ? `<span class="rchip deck ${dk[1]}" title="${esc([c.deck.emulator, c.deck.note].filter(Boolean).join(": "))}">${dk[0]}</span>` : ""].join("");
  return `<div class="rpick"><span class="rpart" data-rcover="${esc(c.name)}" data-rplat="${esc(c.platform)}"><b>${esc(c.name)}</b></span>
    <div class="rpbody"><b>${esc(c.name)}</b><span class="rsub">${c.year} · ${esc(c.developer)} · about ${c.hours} h</span><div class="rchips">${chips}</div>
      <p>${esc(c.why)}</p>${why.length ? `<ul>${why.slice(0, 2).map(w => `<li>${w}</li>`).join("")}</ul>` : ""}
      <div class="macts"><button class="ghost small" data-rwish="${esc(c.name)}" data-rplat="${esc(c.platform)}">Add to wishlist</button></div></div></div>`;
}
function fillPickCovers(root) {
  if (!api?.cover || !root) return;
  root.querySelectorAll("[data-rcover]:not(.has)").forEach(el => {
    el.classList.add("has");
    Promise.resolve(api.cover(el.dataset.rcover, el.dataset.rplat)).catch(() => null).then(u => { if (u) el.innerHTML = `<img alt="" loading="lazy" src="${esc(u)}">`; });
  });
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
function planHTML() {
  const plan = retroPlan(), now = state.retroNow;
  if (!plan.length) return `<p class="fine">Add your PS2 games to your library (platform PS2) and they line up here as your plan.</p>`;
  const end = new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0);
  const first = plan[0];
  return `<p class="rgoal"><b>This month:</b> ${esc(first.name)}, about ${Math.max(1, Math.round(guessLength(first) - (first.hours || 0)))} h to go. Finish it by ${end.toLocaleDateString(undefined, { day: "numeric", month: "long" })}.</p>
    <ol class="rplan">${plan.slice(0, rS.planAll ? 99 : 5).map((g, i) => `<li class="${i ? "" : "first"}">${caseHTML(g, { noLabel: true })}<div><b>${esc(g.name)}</b>
      <small>${esc([plat(g.platform).label, statusOf(g), `about ${Math.max(1, Math.round(guessLength(g) - (g.hours || 0)))} h ${g.hours ? "left" : "to finish"}`, onPS2(g) ? "on the drive" : ""].filter(Boolean).join(" · "))}</small>
      <div class="macts">${now?.game === g.name ? `<button class="primary small" data-rclock="stop">Stop the clock (${Math.max(1, Math.round((Date.now() / 1000 - now.since) / 60))} min)</button>`
        : `<button class="ghost small" data-rclock="${esc(g.name)}" ${now ? "disabled" : ""}>Playing it now</button>`}
      ${i ? `<button class="ghost small" data-rup="${esc(g.name)}" aria-label="Move ${esc(g.name)} up">↑</button>` : ""}<button class="ghost small" data-open="${g.id}" data-kind="game">Details</button></div></div></li>`).join("")}</ol>
    ${plan.length > 5 ? `<button class="ghost small" data-rplanall>${rS.planAll ? "Show fewer" : `Show all ${plan.length}`}</button>` : ""}
    <p class="fine">Masterlog can't see the PS2, so press Playing it now when you start and Stop the clock when you're done. Your phone has the same clock on each game's page.</p>`;
}

/* ----- the view ----- */
function retroHTML() {
  const d = rS.d;
  if (!d) { loadRetro(); return `${modTabs()}<div class="mwrap"><div class="news-loading"><span class="spinner"></span> Looking for your PS2's drive…</div></div>`; }
  loadRetroPicks();
  const sc = d.scan, dr = (d.drives || []).find(x => x.root === d.drive);
  const games = sc?.games || [], avg = 3.2e9;
  const used = sc && sc.total ? 1 - sc.free / sc.total : 0;
  const more = sc ? Math.max(0, Math.floor((sc.free - 2e8) / avg)) : 0;
  const hero = `<section class="mhero retro"><div class="rdisc" aria-hidden="true"></div>
    <div><div class="mkick"><i></i>Retro Bay · PS2 and PS1</div><h1>${sc ? "Your PS2's drive" : "Plug in your PS2's drive"}</h1>
      <div class="msub">${sc ? esc(`${dr?.label || dr?.root || d.drive} · ${dr?.fs || ""} · ${games.length} PS2 ${games.length === 1 ? "game" : "games"}${sc.ps1.length ? `, ${sc.ps1.length} PS1` : ""}`)
        : "Connect the USB stick, SD card or hard drive your PS2 plays from to this PC. Masterlog finds it by its DVD and CD folders."}</div>
      ${sc ? `<div class="rspace" title="${fmtSize(sc.total - sc.free)} used of ${fmtSize(sc.total)}"><span><i style="width:${Math.round(used * 100)}%"></i></span><small>${fmtSize(sc.free)} free · room for about ${more} more DVD ${more === 1 ? "game" : "games"}</small></div>` : ""}
      <div class="mbtns">${sc ? `<button class="primary" data-radd>+ Add a game</button>${d.optical?.length ? `<button class="ghost" data-rrip>Copy a disc to the drive</button>` : ""}<button class="ghost" data-rcovers>Fill in covers</button>` : ""}
        <button class="ghost" data-rlook>⟳ Look again</button>
        ${(d.drives || []).length > 1 ? `<label class="rsel">Drive <select id="retroDrive">${d.drives.map(x => `<option value="${esc(x.root)}" ${x.root === d.drive ? "selected" : ""}>${esc(`${x.label || x.root} (${x.root}${x.opl ? ", PS2 folders" : ""})`)}</option>`).join("")}</select></label>` : ""}</div></div></section>`;
  const fsWarn = dr && !dr.ok_fs ? `<p class="fine warnline">This drive is ${esc(dr.fs || "an unknown format")}. Open PS2 Loader reads exFAT (OPL 1.2 or newer) or FAT32.</p>` : "";
  const picks = retroPicks().slice(0, 8);
  const tabs = [["ps2", "On your PS2"], ["deck", "On your Deck"], ["all", "Everything"]];
  return `${modTabs()}<div class="mwrap retrowrap">${d.error ? `<p class="fine warnline">${esc(d.error)}</p>` : ""}${hero}${fsWarn}
    <div id="retroJobs" class="rjobs">${jobsHTML()}</div>
    <div class="mh"><h2>Play next</h2><span class="count">Your plan</span><span class="mmore">PS2 and PS1 games you own and haven't finished</span></div>
    <div class="rcard">${planHTML()}${nightHTML()}</div>
    <div class="mh"><h2>Picks for you</h2><span class="mseg" role="group" aria-label="Where to play">${tabs.map(([k, l]) => `<button type="button" class="${rS.filter === k ? "on" : ""}" data-rfilter="${k}">${l}</button>`).join("")}</span>
      <span class="mmore"><button class="ghost small" data-rshuffle>Other ideas</button></span></div>
    ${rS.picks ? (picks.length ? `<div class="rpicks">${picks.map(pickCardHTML).join("")}</div>` : `<p class="muted">Nothing new to suggest here.</p>`) : `<div class="news-loading"><span class="spinner"></span> Finding games you'd like…</div>`}
    <p class="fine">From what you rate highly, your wishlist and priorities, series and studios you like. Games that were never remade come first, so each pick is a reason to boot up the console. ${rS.filter !== "ps2" ? "Runs on Deck labels come from community Steam Deck tests." : "For the real PS2: find a used copy, then copy your disc to the drive."}</p>
    ${sc ? `<div class="mh"><h2>On the drive</h2><span class="count">${games.length}</span><span class="mmore">Picture and widescreen settings go into Open PS2 Loader's own settings for each game</span></div>
    ${games.length ? `<div class="rgames">${games.map(driveGameHTML).join("")}</div>` : `<p class="muted">No PS2 games on this drive yet.</p>`}` : ""}
    ${pictureHTML()}
    ${burnHTML()}
    ${ps1HTML()}
    ${savesHTML()}
    ${checkHTML()}
    <div class="mh"><h2>Your sites</h2><span class="count">${romSites().length}</span><span class="mmore">The same list as Emulation. Sites you add yourself; Masterlog doesn't list or suggest any.</span></div>
    ${yourSitesHTML()}
  </div>`;
}
function driveGameHTML(g) {
  const lg = g.library ? retroGame(g.library) : null;
  const cfg = g.cfg || {}, gsmOn = cfg.$GSMSource === "1" && cfg.$EnableGSM === "1", mode = gsmOn ? +cfg.$GSMVMode : null;
  const modes = [[null, "Off"], [8, "480p"], [9, "576p"], [11, "1080i"], [10, "720p"]];
  const ws = cfg.$EnableCheat === "1";
  return `<div class="rgame">${lg ? caseHTML(lg, { noLabel: true }) : `<span class="rnocase"><b>${esc(g.title)}</b></span>`}
    <div><b>${esc(lg?.name || g.title)}</b><small>${esc([g.serial, g.media, fmtSize(g.size), g.cover ? "" : "no cover yet"].filter(Boolean).join(" · "))}</small>
      <label class="rrow">Picture <select data-rgsm="${esc(g.startup || "")}" aria-label="Picture for ${esc(g.title)}">${modes.map(([m, l]) => `<option value="${m ?? "off"}" ${m === mode ? "selected" : ""}>${l}${m === null ? " (as the PS2 sends it)" : ""}</option>`).join("")}</select></label>
      ${gsmOn ? `<button class="ghost small" data-rgsmnext="${esc(g.startup)}" title="If the TV showed nothing, this picks the next mode">Black screen? Try another</button>` : ""}
      <label class="rrow check"><input type="checkbox" data-rws="${esc(g.startup || "")}" ${ws ? "checked" : ""}> Widescreen</label>
      <div class="macts">${lg ? `<button class="ghost small" data-open="${lg.id}" data-kind="game">Details</button>` : ""}<button class="ghost small danger" data-rdel="${esc(g.file)}" data-rtitle="${esc(g.title)}">Remove from drive</button></div></div></div>`;
}
function pictureHTML() {
  const done = uiGet("retro_steps") || {};
  const steps = [
    ["cable", "Get a PS2 component cable", `The kind with one plug for the PS2 and five at the other end: green, blue and red for the picture, white and red for sound. <a href="#" data-url="https://s.taobao.com/search?q=PS2%20component%20cable">Search Taobao</a>`],
    ["plug", "Plug it into your converter", "Green, blue and red into the converter's Y, Pb and Pr; white and red into its audio. Then the converter's HDMI into the TV, and its USB cable into a USB port for power."],
    ["ps2", "Tell the PS2 to use it", "Start the PS2 with no disc, open System Configuration, and set Component Video Out to Y Cb/Pb Cr/Pr."],
    ["gsm", "Turn on Sharper picture", `This makes each game send 480p (576p for European games) instead of the blurry 480i. <button class="ghost small" data-rgsmall ${rS.d?.scan?.games?.length ? "" : "disabled"}>Turn on for every game on the drive</button>
      <label class="check rrow"><input type="checkbox" id="retroGsmAuto" ${state.settings.retro_gsm_auto ? "checked" : ""}> And for games I add from now on</label>`],
    ["black", "If a game shows a black screen", "Turn the PS2 off, plug the drive into this PC, and press Black screen? Try another on that game. Masterlog tries the next mode each time, then off."],
    ["wide", "Widescreen, if you like", "Tick Widescreen on a game: Masterlog adds its patch from the PS2-Widescreen project, when there is one. Set your TV to 16:9 for those games."],
  ];
  return `<div class="mh"><h2>Sharper picture</h2><span class="count">${Object.values(done).filter(Boolean).length} of ${steps.length} done</span><span class="mmore">For your component cable and converter, with GSM inside Open PS2 Loader</span></div>
    <ol class="rsteps">${steps.map(([k, t, body]) => `<li class="${done[k] ? "done" : ""}"><label class="rtick"><input type="checkbox" data-rstep="${k}" ${done[k] ? "checked" : ""}><span>${esc(t)}</span></label><p>${body}</p></li>`).join("")}</ol>`;
}
function burnHTML() {
  const d = rS.d, pr = d?.presets, b = rS.burn;
  if (!pr) return "";
  const c = pr.consoles[b.console], m = c?.media[b.media];
  const file = b.file;
  const can = d.windows && d.optical?.length && file && m?.burn && !["no", "avoid"].includes(m.status);
  return `<div class="mh"><h2>Burn a disc</h2><span class="mmore">Pick the console, then the kind of blank disc. Each pick sets the format and speed for you.</span></div>
    <div class="rcard rburn">
      <div class="mseg" role="group" aria-label="Console">${Object.entries(pr.consoles).map(([k, x]) => `<button type="button" class="${k === b.console ? "on" : ""}" data-rbcon="${esc(k)}">${esc(x.label)}</button>`).join("")}</div>
      <p class="fine">${esc(c.how)}</p>
      <div class="rmedia">${pr.media.map(k => { const x = c.media[k]; return `<button type="button" class="rm ${x.status} ${k === b.media ? "on" : ""}" data-rbmed="${esc(k)}"><b>${esc(k)}</b><small>${RETRO_STATUS[x.status]}</small></button>`; }).join("")}</div>
      <p class="rnote ${m.status}"><b>${esc(b.media)}: ${RETRO_STATUS[m.status]}.</b> ${esc(m.note)}</p>
      <div class="rrowline"><button class="ghost" data-rbpick>${file ? "Another game…" : "Pick your game (.iso)…"}</button>
        ${file ? `<span class="rfile"><b>${esc(file.title)}</b> <small>${esc([file.serial, file.media, fmtSize(file.size)].filter(Boolean).join(" · "))}</small></span>` : ""}
        ${d.optical?.length > 1 ? `<label class="rsel">Burner <select id="retroBurner">${d.optical.map(o => `<option value="${esc(o.root)}" ${o.root === b.letter ? "selected" : ""}>${esc(o.root)}</option>`).join("")}</select></label>` : ""}
        <span class="spacer"></span><button class="primary" data-rburn ${can ? "" : "disabled"}>Burn</button></div>
      ${!d.windows ? `<p class="fine">Burning works on Windows.</p>` : !d.optical?.length ? `<p class="fine">No disc drive found on this PC. A USB DVD burner works too.</p>` : ""}
      ${m.burn === "esr" ? `<p class="fine">Masterlog burns a patched copy for ESR; your file stays as it is. Burned discs are harder on the PS2's laser than originals, so the drive is the gentler way to play.</p>` : ""}</div>`;
}
function ps1HTML() {
  const sc = rS.d?.scan, emu = rS.d?.emu_root;
  return `<div class="mh"><h2>PS1 games</h2><span class="count">${sc?.ps1?.length || 0} on the drive</span></div>
    <div class="rcard rps1"><div class="rtwo">
      <div><h3>On your Steam Deck <small>(easiest)</small></h3><p>DuckStation plays PS1 games sharper than the real thing, saves anywhere and comes with EmuDeck. Masterlog copies your game (.bin and .cue) into EmuDeck's psx folder${emu ? "" : " once EmuDeck is found"}. DuckStation needs a BIOS from your own console: your PS2's works, copied with a BIOS dumper from FreeMcBoot.</p>
        <button class="ghost" data-rps1="deck" ${emu ? "" : "disabled"}>Add a PS1 game for the Deck…</button></div>
      <div><h3>On your PS2's drive</h3><p>POPStarter runs PS1 games from the drive, listed in OPL's Apps. It needs two files you supply: POPSTARTER.ELF, and POPS_IOX.PAK from your own copy of Sony's PS1 emulator (Masterlog can't include it). Set them up once per drive.</p>
        ${sc ? (sc.pops_ready ? `<button class="ghost" data-rps1="ps2">Add a PS1 game to the drive…</button>` : `<button class="ghost" data-rpops>Set up POPStarter on this drive…</button>`) : `<p class="fine">Connect the drive first.</p>`}</div></div>
      ${sc?.ps1?.length ? `<p class="fine">On the drive: ${sc.ps1.map(x => esc(x.title)).join(", ")}</p>` : ""}
      <p class="fine">A PS1 game needs a .bin and .cue dump of your own disc, made with one .bin. Only games that still play well today show up in your picks.</p></div>`;
}
function savesHTML() {
  const b = rS.d?.backups || [], sc = rS.d?.scan;
  return `<div class="mh"><h2>Save backups</h2><span class="count">${b.length}</span><span class="mmore">Open PS2 Loader's memory cards on the drive (VMC) and PS1 saves, copied to this PC each time the drive is plugged in and something changed</span></div>
    <div class="rcard"><div class="rrowline">${sc ? `<button class="ghost" data-rbackup>Back up now</button>` : ""}<button class="ghost" data-rbfolder>Open the backups folder</button></div>
      ${b.length ? `<ul class="rbackups">${b.slice(0, 6).map(x => `<li><b>${esc(x.name)}</b><small>${x.files} ${x.files === 1 ? "card" : "cards"} · ${fmtSize(x.size)}</small>${sc ? `<button class="ghost small" data-rrestore="${esc(x.name)}">Put back on the drive</button>` : ""}</li>`).join("")}</ul>`
        : `<p class="fine">No backups yet. Saves on the PS2's real memory card stay there; use a virtual memory card (VMC) in OPL to keep them on the drive, where Masterlog backs them up.</p>`}</div>`;
}
function checkHTML() {
  const c = rS.check;
  return `<div class="mh"><h2>Check a copy</h2><span class="mmore">Is your copy a perfect 1:1 copy of the disc? Compared with Redump's list of checksums; nothing is downloaded but that list</span></div>
    <div class="rcard"><div class="rrowline"><button class="ghost" data-rcheck>Pick a copy to check…</button>
      ${c ? `<span class="rnote ${c.perfect ? "best" : "needs"}">${c.perfect ? `<b>Perfect copy.</b> Matches ${esc(c.name)}.` : `<b>Not on Redump's list.</b> It may still play: patched, trimmed or a bad read. Copy the disc again to be sure.`}</span>` : ""}</div></div>`;
}
function nightHTML() {
  const n = state.settings.retro_night && typeof state.settings.retro_night === "object" ? state.settings.retro_night : { on: false, day: 4, time: "20:00" };
  const today = (new Date().getDay() + 6) % 7;
  return `<div class="rnight ${n.on ? "on" : ""}"><label class="check"><input type="checkbox" id="retroNightOn" ${n.on ? "checked" : ""}> <b>Retro night</b></label>
    <select id="retroNightDay" aria-label="Day">${DAYS.map((x, i) => `<option value="${i}" ${+n.day === i ? "selected" : ""}>${x}s</option>`).join("")}</select>
    <input type="time" id="retroNightTime" value="${esc(n.time || "20:00")}" aria-label="Time">
    <small>${n.on ? (+n.day === today ? "Tonight! " : "") + "A reminder an hour before and when it starts, with your next game." : "One evening a week for the PS2, with a reminder."}</small></div>`;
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
  if ((x = q("[data-rgsmnext]"))) { const r = await api.retro_gsm(drive, x.dataset.rgsmnext, "next"); if (r?.error) toast(r.error, "err"); else toast(r.on ? `Now ${r.label}. Try the game again.` : "Sharper picture is off for this game now.", "ok"); return loadRetro(drive); }
  if (q("[data-rgsmall]")) {
    for (const g of rS.d?.scan?.games || []) if (g.startup) await api.retro_gsm(drive, g.startup, "auto");
    const s = { ...(uiGet("retro_steps") || {}), gsm: true }; uiSet("retro_steps", s);
    toast("Sharper picture is on for every game on the drive.", "ok");
    return loadRetro(drive);
  }
  if ((x = q("[data-rdel]"))) {
    if (!x.dataset.sure) { x.dataset.sure = "1"; x.textContent = "Remove it? Press again"; return; }
    const r = await api.retro_remove(drive, x.dataset.rdel);
    if (r?.error) toast(r.error, "err"); else toast(`${x.dataset.rtitle} removed from the drive. Your disc and library are untouched.`, "ok");
    return loadRetro(drive);
  }
  if (q("[data-rplanall]")) { rS.planAll = !rS.planAll; return modRepaint(); }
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
  if ((x = q("[data-rup]"))) {
    const names = retroPlan().map(g => g.name), i = names.indexOf(x.dataset.rup);
    if (i > 0) { [names[i - 1], names[i]] = [names[i], names[i - 1]]; state.settings.retro_plan = names; api?.set_pref("retro_plan", names); }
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
  if (t.id === "retroDrive") return loadRetro(t.value);
  if (t.id === "retroBurner") { rS.burn.letter = t.value; return; }
  if (t.dataset.rgsm != null) { const r = await api.retro_gsm(drive, t.dataset.rgsm, t.value === "off" ? null : +t.value); if (r?.error) toast(r.error, "err"); return loadRetro(drive); }
  if (t.dataset.rws != null) { const r = await api.retro_widescreen(drive, t.dataset.rws, t.checked); if (r?.error) { t.checked = false; toast(r.error, "err"); } else toast(t.checked ? "Widescreen patch added. Set your TV to 16:9 for this game." : "Widescreen is off for this game.", "ok"); return; }
  if (t.dataset.rstep) { uiSet("retro_steps", { ...(uiGet("retro_steps") || {}), [t.dataset.rstep]: t.checked }); return modRepaint(); }
  if (t.id === "retroGsmAuto") { state.settings.retro_gsm_auto = t.checked; api?.set_pref("retro_gsm_auto", t.checked); return; }
  if (["retroNightOn", "retroNightDay", "retroNightTime"].includes(t.id)) return saveNight();
});
async function pollRetroNow() { const n = await Promise.resolve(api?.now_playing?.()).catch(() => null); state.retroNow = n && n.via === "PS2" ? n : null; }
setTimeout(() => { if (api?.now_playing) pollRetroNow(); }, 3000);
