/* Masterlog front end, part 8l: Masterlog 2.2 EmuDeck and Now playing.
   EmuDeck: games in your Emulation/roms folder count as installed (emulated), start in the right emulator, and each
   session's length is noted. Settings → Emulation shows where EmuDeck was found, its systems, and ROMs that aren't in
   your library yet. Masterlog never downloads ROMs or BIOS files.
   Now playing: the game running right now (started from Masterlog in an emulator, or running in Steam), as a chip in
   the top bar; the tray icon shows the same line (tray.py). */
"use strict";

STORE_NAME.emu = "Emulator";
const playLog = { list: [], t: 0, busy: false };
async function loadPlayLog(force) {
  if (!api?.play_log || playLog.busy || (!force && Date.now() - playLog.t < 60e3)) return playLog.list;
  playLog.busy = true;
  const d = await Promise.resolve(api.play_log()).catch(() => null);
  playLog.busy = false;
  if (d) { playLog.list = Array.isArray(d.log) ? d.log : []; playLog.t = Date.now(); paintNowPlaying(d.now); }
  return playLog.list;
}
const fmtMins = m => { m = Math.round(m || 0); return m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`; };
/* under the Play button: the last session and the time played in an emulator */
function sessionLine(g) {
  const mine = playLog.list.filter(e => e[1] === g.name && e[3] !== "Accounts" && e[3] !== "You");
  if (!mine.length) return "";
  const last = mine.reduce((a, b) => ((b[4] || 0) > (a[4] || 0) ? b : a));
  const total = mine.reduce((s, e) => s + (+e[2] || 0), 0);
  const shown = installedOf(g).some(c => c.emulator === last[3]);     // "Installed with DuckStation" already says where
  return ` · Last session ${fmtMins(last[2])}${last[3] && !shown ? ` in ${esc(last[3])}` : ""}${mine.length > 1 ? ` · ${fmtMins(total)} in all` : ""}`;
}

/* ----- Now playing ----- */
function paintNowPlaying(now) {
  const b = $("#nowPlay");
  if (!b) return;
  const on = !!now?.game && !simpleOn();
  b.hidden = !on;
  if (!on) { b.dataset.game = ""; return; }
  const mins = Math.max(0, Math.floor((Date.now() / 1000 - (now.since || Date.now() / 1000)) / 60));
  b.dataset.game = now.game;
  b.innerHTML = `<i class="npdot" aria-hidden="true"></i><span class="npname">${esc(now.game)}</span><small>${fmtMins(mins)}${now.via && now.via !== "Steam" ? ` · ${esc(now.via)}` : ""}</small>`;
  b.title = `Now playing: ${now.game}${now.via ? ` (${now.via})` : ""}. Open its page.`;
}
async function pollNowPlaying() {
  if (!api?.now_playing) return;
  const now = await Promise.resolve(api.now_playing()).catch(() => null);
  const was = $("#nowPlay")?.dataset.game || "";
  paintNowPlaying(now);
  if (was && !now?.game) loadPlayLog(true).then(() => { if (panelItem) refreshPanelSoft(); });   // a session just ended
}
function openGameByName(name) {
  const g = state.games.find(x => x.name === name);
  if (g) openPanel("game", g.id);
}
window.openGameByName = openGameByName;
document.addEventListener("click", e => {
  const b = e.target.closest("#nowPlay");
  if (b?.dataset.game) openGameByName(b.dataset.game);
});
every(30e3, pollNowPlaying);
setTimeout(() => { pollNowPlaying(); loadPlayLog(); }, 3000);

/* ----- Settings → Emulation ----- */
let emuData = null;
async function paintEmu(force) {
  const box = $("#emuBox");
  if (!box) return;
  if (!emuData || force) {
    box.innerHTML = `<p class="news-loading"><span class="spinner"></span> Looking for EmuDeck…</p>`;
    emuData = await Promise.resolve(api?.emu_status?.(!!force)).catch(e => ({ error: String(e) })) || {};
  }
  const d = emuData, systems = Object.entries(d.systems || {}).sort((a, b) => a[1].label.localeCompare(b[1].label));
  const where = d.root ? `<p class="ok">${d.how === "folder" ? "Using the folder you picked" : d.how === "emudeck" ? "Found EmuDeck" : "Found an Emulation folder"}: <b>${esc(d.root)}</b></p>`
    : `<p>${d.error ? esc(d.error) : "EmuDeck wasn't found on this device. If your Emulation folder is somewhere else, pick it below."}</p>`;
  const loose = d.loose || [];
  box.innerHTML = `<p class="intro">Masterlog reads the games in your EmuDeck Emulation folder, counts the ones in your library as installed, and starts them in the right emulator with Play. It never downloads ROMs, BIOS files or emulators, and never changes your files.</p>
    ${where}
    <div class="row"><button type="button" class="ghost small" data-emu="pick">${d.folder ? "Pick another folder…" : "Pick the Emulation folder…"}</button>${d.folder ? `<button type="button" class="ghost small" data-emu="auto">Find it by itself again</button>` : ""}<button type="button" class="ghost small" data-emu="scan">Scan again</button></div>
    ${systems.length ? `<h3 class="pcs-h">Systems</h3><ul class="emusys">${systems.map(([k, s]) => `<li><b>${esc(s.label)}</b><span>${s.count} game${s.count === 1 ? "" : "s"}</span><small class="${s.ready ? "ok" : "warn"}">${s.ready ? esc(s.emulator) : `${esc(s.emulator || "Its emulator")} isn't set up`}</small></li>`).join("")}</ul>
      <p class="fine">${d.matched || 0} of them match games in your library and show as Installed, with a Play button. Time in the emulator goes on your Play timeline.</p>` : d.root ? `<p class="fine">No games in its roms folder yet.</p>` : ""}
    ${loose.length ? `<h3 class="pcs-h">Not in your library (${d.loose_count || loose.length})</h3>
      <div class="row"><button type="button" class="primary small" data-emu="addall">Add all to my library</button></div>
      <ul class="emuloose">${loose.map(r => `<li><span>${esc(r.name)}</span><small>${esc(r.label)}</small><button type="button" class="ghost small" data-emuadd="${esc(r.id)}">Add</button></li>`).join("")}</ul>
      <p class="fine">Added games go in as Library on their own platform. A ROM whose name differs from the game's name in your library can be matched by renaming the game in Modify.</p>` : ""}`;
}
async function emuAdd(ids) {
  const r = await Promise.resolve(api?.emu_add(ids)).catch(e => ({ error: String(e) }));
  if (!r || r.error) return toast(`Couldn't add: ${r?.error || "no connection"}`, "err");
  if (r.added?.length) toast(`Added ${r.added.length === 1 ? r.added[0] : `${r.added.length} games`} to your library.`, "ok");
  if (r.failed?.length) toast(`${r.failed.length} couldn't be added: ${r.failed[0].error}`, "err");
  await sync(true);
  loadInstalled(true);
  paintEmu(true);
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-emu], [data-emuadd]");
  if (!b || !$("#emuBox")?.contains(b)) return;
  e.preventDefault();
  if (b.dataset.emuadd) { b.disabled = true; return emuAdd([b.dataset.emuadd]); }
  const k = b.dataset.emu;
  if (k === "scan") { await paintEmu(true); loadInstalled(true); }
  else if (k === "pick") {
    const r = await Promise.resolve(api?.emu_pick_folder()).catch(err => ({ error: String(err) }));
    if (r?.error) toast(r.error, "err");
    else if (r) { emuData = r; paintEmu(); loadInstalled(true); }
  } else if (k === "auto") { emuData = await Promise.resolve(api?.emu_clear_folder()).catch(() => null); paintEmu(); loadInstalled(true); }
  else if (k === "addall") { b.disabled = true; emuAdd((emuData?.loose || []).map(r => r.id)); }
});
const emuTabBase = showSettingsTab;
showSettingsTab = t => { emuTabBase(t); if (t === "emu") paintEmu(); };
