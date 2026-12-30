/* Masterlog front end, part 6 of 9: sync, updates, settings, linked accounts, the clock and background.
   The parts load in order as plain scripts and share one global scope (see index.html). */
"use strict";

/* ---------- sync ---------- */
function setSync(kind, text) { const b = $("#syncBtn"); b.className = `sync ${kind}`; $("#syncText").textContent = text; }
function syncLabel() {
  if (!state.error && state.local) return cloudLabel();
  if (state.error && state.syncedAt) return setSync("err", `Offline · last synced ${ago(new Date(state.syncedAt * 1000))}`);
  if (state.error) return setSync("err", "Can't open your library");
  if (state.syncedAt) setSync("ok", `Synced ${ago(new Date(state.syncedAt * 1000))}`);
}
function applyData(res) {
  state.games = res.games || []; state.plays = res.playthroughs || []; state.books = res.books || [];
  state.options = { games: res.games_options || {}, plays: res.playthroughs_options || {}, books: res.books_options || {} };
  state.canEdit = !!res.can_edit; state.syncedAt = res.synced_at; state.local = !!res.local;
  if (res.cloud) state.cloud = res.cloud;
  if (!rankDirty) { state.ranking = (res.ranking || []).map(r => r.game); state.rankingLocal = !!res.ranking_local; }
  rankIndex = null;
}
/* the sheet's connection script: updates itself from version 6; older ones need one last paste */
function scriptNotice(res) {
  const n = res.script_note;
  if (n?.ok) toast(`Your connection script updated itself to version ${n.version}.`, "ok");
  /* a refused update is never a pop-up: the app keeps working with the script it has, and Settings → Sheet says why */
  if ("script_status" in res && state.settings) state.settings.script = res.script_status;
  const cur = res.script_version || 1, want = res.script_bundled || 0;
  if (state.canEdit && cur < 6 && want > cur && !scriptNotice.shown) {
    scriptNotice.shown = true;
    setTimeout(() => toast(`Your connection script is version ${cur}. Update it one last time (with the manifest) and it keeps itself up to date from then on.`, "", { label: "Show me", run: () => { openSettings(true); const d = document.querySelector("#settings details.howto"); if (d) d.open = true; } }), 4000);
  }
}
async function sync(manual) {
  if (!api) return;
  setSync("busy", "Syncing…");
  const res = await api.sync().catch(e => ({ error: String(e) }));
  if (res && !res.error) {
    const before = JSON.stringify([state.games, state.books, state.canEdit]);
    applyData(res); state.error = null; state.lastSyncT = Date.now();
    if (res.state_changed) { const s = await api.get_settings().catch(() => null); if (s) { state.settings = s; bgRender(); } }
    $("#banner").hidden = true;
    if (before !== JSON.stringify([state.games, state.books, state.canEdit])) bgRender(true);
    else if (manual) bgRender();
    refreshUpdated();
    setTimeout(addMissingRanked, 1500);
    scriptNotice(res);
  } else {
    state.error = res?.error || "Unknown error";
    if (state.games.length) {
      const b = $("#banner");
      b.hidden = false;
      b.innerHTML = `Couldn't open your library: ${esc(state.error)} Showing your last saved list. <button class="ghost" id="bSettings">Settings</button>`;
      $("#bSettings").addEventListener("click", () => openSettings(true));
    } else render();
  }
  syncLabel();
}
function scheduleRefresh() {
  clearInterval(refreshTimer);
  refreshTimer = every((+state.settings.refresh_minutes || 2) * 60000, () => sync(false));
}
async function refreshUpdated() {
  if (!api) return;
  const list = state.games.filter(g => owned(g) || g.status === "Wishlist").map(g => ({ name: g.name, platform: g.platform }));
  const res = await Promise.resolve(api.updated(list)).catch(() => null);
  if (!res) return;
  const changed = JSON.stringify(Object.keys(res).sort()) !== JSON.stringify(Object.keys(state.updated).sort());
  state.updated = res;
  if (changed) bgRender(true);
  noteMajor(res);
}
/* a game you own just got a major update or expansion: say so once, louder than a patch */
function noteMajor(res) {
  const told = uiGet("major_told", {}), fresh = [];
  for (const [name, u] of Object.entries(res)) {
    const key = `${Math.floor(u.date / 86400)}|${u.title}`;
    if (!u.major || told[name] === key) continue;
    told[name] = key;
    const g = state.games.find(x => x.name === name);
    if (g && owned(g)) fresh.push([name, u]);
  }
  if (!fresh.length) return;
  for (const n of Object.keys(told)) if (!res[n]) delete told[n];     // forget the ones that aren't new any more
  uiSet("major_told", told);
  try { FX.play.notify(); } catch {}
  const [name, u] = fresh[0];
  toast(fresh.length === 1 ? `${u.major}: ${name}. ${u.title}` : `${fresh.length} of your games just got a major update or expansion: ${fresh.map(f => f[0]).slice(0, 3).join(", ")}${fresh.length > 3 ? "…" : ""}`,
    "major", { label: "Open", run: () => openGameByName(name) });
}

/* ---------- updates ---------- */
async function checkForUpdate(manual) {
  if (!api) return;
  const r = await Promise.resolve(api.update_check()).catch(() => null);
  updateInfo = r;
  const btn = $("#updateBtn");
  // "Masterlog 1.0.54 · Wave 11: Lightweight" → the wave's name on the button
  const wave = (r?.title || "").split("·").slice(1).join("·").trim();   // "Wave 11: Lightweight · Hotfix 1"
  if (r?.available) { btn.hidden = false; btn.textContent = `Update to ${r.latest}${wave ? ` · ${wave.replace(/^Wave \d+: /, "")}` : ""}`; btn.title = r.title || ""; }
  else btn.hidden = true;
  $("#versionText").textContent = `Version ${state.settings.version || "dev"}${r?.latest && !r.available ? " · you're up to date" : r?.available ? ` · ${r.latest} is available` : ""}`;
  if (manual) toast(r?.error ? `Couldn't check: ${r.error}` : r?.available ? `Version ${r.latest} is ready to install.` : "You're on the latest version.", r?.error ? "err" : "ok");
}
async function installUpdate() {
  if (!updateInfo?.available) return;
  if (!updateInfo.can_install) { api.open(updateInfo.page); return; }
  const btn = $("#updateBtn");
  btn.disabled = true; btn.textContent = "Downloading…";
  const poll = setInterval(async () => {
    const p = await api.update_progress();
    if (p.state === "downloading" && p.total) btn.textContent = `Downloading ${Math.round(p.done / p.total * 100)}%`;
    if (p.state === "checking") btn.textContent = "Checking the signature…";
    if (p.state === "installing") btn.textContent = "Installing…";
    if (p.state === "restarting") btn.textContent = "Restarting…";
  }, 300);
  const res = await api.update_apply();
  if (res?.error) { clearInterval(poll); btn.disabled = false; btn.textContent = `Update to ${updateInfo.latest}`; toast(res.error, "err"); }
}

/* ---------- settings ---------- */
function showSettingsTab(t) {
  document.querySelectorAll("[data-stab]").forEach(b => b.setAttribute("aria-selected", String(b.dataset.stab === t)));
  document.querySelectorAll("[data-spane]").forEach(p => { p.hidden = p.dataset.spane !== t; });
  if (t === "accounts") renderAccounts();
  if (t === "sheet") { renderBackups(); paintSyncSettings(); }
  if (t === "assistant") renderAssistantSettings();
  if (t === "pad") padTester();
  if (t === "health") paintHealth();
  if (t === "logos") paintLogos();
  if (t === "about") { paintWaves(); paintUsage(); }
}
/* which kind of controller, so hints show the letters printed on it */
function padFamily(id = "") {
  if (/054c|dualsense|dualshock|wireless controller|playstation/i.test(id)) return "ps";
  if (/057e|nintendo|pro controller|joy-?con/i.test(id)) return "nin";
  if (/28de|steam/i.test(id)) return "deck";
  return "xbox";
}
const PAD_LABELS = {
  xbox: ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu", "LS", "RS", "Up", "Down", "Left", "Right", "Guide"],
  deck: ["A", "B", "X", "Y", "L1", "R1", "L2", "R2", "View", "Menu", "L3", "R3", "Up", "Down", "Left", "Right", "Steam"],
  ps: ["✕", "○", "□", "△", "L1", "R1", "L2", "R2", "Create", "Options", "L3", "R3", "Up", "Down", "Left", "Right", "PS"],
  nin: ["B", "A", "Y", "X", "L", "R", "ZL", "ZR", "−", "+", "LS", "RS", "Up", "Down", "Left", "Right", "Home"],
};
const PAD_NAMES = { xbox: "Xbox-style controller", deck: "Steam Input controller", ps: "PlayStation controller", nin: "Nintendo controller" };
function padTester() {
  if (padTester.on) return;
  padTester.on = true;
  const loop = () => {
    const pane = document.querySelector('[data-spane="pad"]');
    if (!pane || pane.hidden || !$("#settings").open) { padTester.on = false; return; }
    const pad = [...(navigator.getGamepads?.() || [])].find(p => p && p.connected);
    if (pad) {
      const fam = padFamily(pad.id), labels = PAD_LABELS[fam];
      $("#padName").textContent = PAD_NAMES[fam];
      $("#padHelp").textContent = pad.id.replace(/\s*\(.*?Vendor.*?\)/i, "").slice(0, 80) + (pad.mapping === "standard" ? "" : " · not in the standard layout: add Masterlog to Steam to fix the buttons");
      const pressed = pad.buttons.map((b, i) => b.pressed ? labels[i] || `#${i}` : null).filter(Boolean);
      const [lx = 0, ly = 0, rx = 0, ry = 0] = pad.axes;
      $("#padTest").innerHTML = `${pressed.length ? pressed.map(p => `<kbd>${esc(p)}</kbd>`).join("") : `<span class="muted">Press a button to test it</span>`}
        <span class="sticks"><i style="--x:${lx};--y:${ly}"></i><i style="--x:${rx};--y:${ry}"></i></span>`;
      $("#padNow").classList.add("on");
    } else { $("#padNow").classList.remove("on"); $("#padTest").innerHTML = ""; }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}
function openSettings(showHowTo, tab = "sheet") {
  const f = $("#settingsForm"), st = state.settings;
  f.sheet_url.value = st.sheet_url || "";
  f.sgdb_key.value = "";
  f.refresh_minutes.value = String(st.refresh_minutes || 2);
  f.sound_on.checked = st.sound_on !== false;
  f.ambient_volume.value = st.ambient_volume ?? 0.35;
  f.fx_volume.value = st.fx_volume ?? 0.5;
  if ($("#backdropPick")) $("#backdropPick").value = st.backdrop === "towers" ? "towers" : "dream";
  f.intro.checked = st.intro !== false;
  f.big_picture.checked = !!st.big_picture;
  f.smooth_scroll.checked = st.smooth_scroll !== false;
  f.fx_level.value = st.fx_level || "full";
  const dn = $("#drawNote");
  if (dn) { dn.hidden = gpuDrawing(); dn.textContent = "Your graphics card isn't drawing Masterlog right now, so the background stays still to keep it smooth. Updating the graphics driver and restarting Masterlog usually brings it back."; }
  f.oled_care.checked = st.oled_care !== false;
  f.oled_dim.value = String(st.oled_dim || 5);
  f.close_to_tray.value = st.close_to_tray ? "1" : "";
  f.start_with_windows.checked = !!st.start_with_windows;
  f.close_to_tray.disabled = f.start_with_windows.disabled = !st.tray_available;
  if (!st.can_autostart) f.start_with_windows.disabled = true;
  $("#startupNote").textContent = !st.tray_available ? "The tray isn't available in this build." : !st.can_autostart ? "Starting with Windows works in the installed Masterlog.exe." : "";
  f.native_titlebar.checked = !!st.native_titlebar;
  f.pad_scroll.value = st.pad_scroll || 1; $("#padScrollVal").textContent = `${(+f.pad_scroll.value).toFixed(1)}×`;
  f.steam_cc.value = st.steam_cc || "GE";
  f.ps_locale.value = st.ps_locale || "en-us";
  f.money_gel.checked = st.money === "GEL";
  f.auto_names.checked = st.auto_names !== false;
  f.eshop_country.value = st.eshop_country || "DE";
  if (f.xbox_market) f.xbox_market.value = st.xbox_market || "US";
  f.ebay_id.value = ""; f.ebay_secret.value = "";
  $("#ebayState").textContent = st.has_ebay ? "eBay is connected. Paste new keys to replace them, or type a space in both to remove." : "Optional.";
  $("#ebayState").className = st.has_ebay ? "ok" : "";
  ambienceState();
  $("#igdbState").textContent = st.has_igdb ? "IGDB is connected. Paste new values to replace them." : "Not connected.";
  $("#igdbState").className = st.has_igdb ? "ok" : "";
  f.youtube_key.value = ""; f.reddit_id.value = "";
  $("#redditState").textContent = st.has_reddit ? "Reddit app connected. Type a single space and Save to remove it." : "Not needed.";
  f.nexus_key.value = "";
  $("#pcsState").textContent = st.joined && !st.sealed ? "This PC is waiting for your account keys: open Masterlog on your other PC once and they arrive sealed." : st.sealed ? "Account keys are shared between your PCs, sealed." : "";
  $("#nexusState").textContent = st.has_nexus ? "Nexus Mods is connected. Paste a new key to replace it, or type a space to remove it." : "Optional. Collections installed through Vortex show up without it.";
  $("#nexusState").className = st.has_nexus ? "ok" : "";
  $("#redditState").className = st.has_reddit ? "ok" : "";
  $("#ytState").textContent = st.has_youtube ? "Using the official YouTube API. Type a single space and Save to remove it." : "Not needed: trailers are found on YouTube without it. A key (Google Cloud → YouTube Data API v3) just makes the search official.";
  $("#ytState").className = st.has_youtube ? "ok" : "";
  $("#keyState").textContent = st.has_sgdb_key ? "A key is saved. Paste a new one to replace it." : "Covers for every platform, including PS5 and Switch. Without a key, covers come from Steam only.";
  $("#connState").textContent = st.connected ? "Connected. You can edit and add from the app." : st.link_kind === "csv" ? "Read-only: this is a published sheet link. Use the connection script below to edit from the app." : "Paste the Web app link from the connection script.";
  $("#connState").className = st.connected ? "ok" : "";
  $("#settingsForm .howto").open = !!showHowTo && !st.connected;
  scriptState(st.connected && st.script);
  $("#versionText").textContent = `Masterlog ${st.version || "dev"}`;
  showSettingsTab(tab);
  $("#settings").showModal();
}
/* Settings → Sheet: the connection script is behind and Google refused to let it update itself */
function scriptState(sc) {
  $("#scriptBox").hidden = !sc;
  if (!sc) return;
  $("#scriptFix").hidden = false;
  const s = $("#scriptState");
  s.className = "";
  s.textContent = `Your connection script is version ${sc.current || "?"}; Masterlog has version ${sc.bundled}. ${sc.problem} Everything still works with the one you have. `;
  const b = document.createElement("button"); b.type = "button"; b.className = "linkish"; b.textContent = "Try again";
  b.addEventListener("click", retryScript);
  s.append(b);
}
async function retryScript() {
  const s = $("#scriptState");
  s.textContent = "Updating the connection script…";
  const r = await api.retry_script_update().catch(e => ({ error: String(e) }));
  if (r?.ok) {
    state.settings.script = null;
    s.textContent = `Your connection script is now version ${r.version}.`; s.className = "ok";
    $("#scriptFix").hidden = true;
  } else {
    scriptState({ ...(state.settings.script || {}), problem: r?.error || "It didn't work." });
    $("#scriptFix").open = true;
  }
}
function ambienceState() {
  const a = state.settings.ambience;
  $("#ambState").textContent = a ? `${a.name}${a.intro_end ? ` · intro ${a.intro_end.toFixed(1)} s, then a seamless loop` : " · loops"}` : "None chosen. Without one, Masterlog stays quiet between clicks.";
  $("#ambClear").hidden = !a;
}
async function chooseAmbience(clear) {
  const r = clear ? await api.clear_ambience() : await api.choose_ambience();
  if (!r) return;
  if (r.error) return toast(r.error, "err");
  state.settings.ambience = r.ambience || null;
  ambienceState(); applySound();
  try { FX.startAmbient(false); } catch {}
  toast(clear ? "Ambience removed." : "Ambience set.", "ok");
}
function soundSettings() {
  const f = $("#settingsForm");
  return { sound_on: f.sound_on.checked, ambient_volume: +f.ambient_volume.value, fx_volume: +f.fx_volume.value, intro: f.intro.checked, big_picture: f.big_picture.checked,
    smooth_scroll: f.smooth_scroll.checked, native_titlebar: f.native_titlebar.checked, pad_scroll: +f.pad_scroll.value,
    steam_cc: f.steam_cc.value, ps_locale: f.ps_locale.value, money: f.money_gel.checked ? "GEL" : "native", auto_names: f.auto_names.checked,
    eshop_country: f.eshop_country.value, xbox_market: f.xbox_market?.value || "US", fx_level: f.fx_level.value,
    oled_care: f.oled_care.checked, oled_dim: +f.oled_dim.value,
    ...(state.settings.tray_available ? { close_to_tray: f.close_to_tray.value === "1", start_with_windows: f.start_with_windows.checked } : {}) };
}
/* Effects: Full, Light (moving only under the pointer) or Off. Off also keeps the background and the holiday scenery still. */
function applyFx(st = state.settings) {
  const lvl = st.fx_level || "full";
  document.body.classList.toggle("fx-light", lvl === "light");
  document.body.classList.toggle("fx-off", lvl === "off");
  document.body.classList.toggle("soft-draw", !gpuDrawing());
}
/* Is the graphics card drawing the page? Without it (an old or missing driver, Windows' basic display driver, or Masterlog's
   own safe start), the processor redraws every moving layer, many times a second, and the whole app lags. Then the background
   stays still by itself. Asked once: the answer only changes with a restart. */
function gpuDrawing() {
  if (gpuDrawing.v !== undefined) return gpuDrawing.v;
  let gpu = "";
  try {
    const gl = document.createElement("canvas").getContext("webgl", { failIfMajorPerformanceCaveat: true });
    if (gl) {
      const ext = gl.getExtension("WEBGL_debug_renderer_info");
      gpu = String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER) || "");
      gl.getExtension("WEBGL_lose_context")?.loseContext();
    }
  } catch {}
  if (window.MOCK_GPU !== undefined) gpu = window.MOCK_GPU;      // previews and tests
  gpuDrawing.renderer = gpu;
  return (gpuDrawing.v = !!gpu && !/swiftshader|basic render|llvmpipe|softpipe|software/i.test(gpu));
}
function applySound(st = state.settings) {
  try { FX.configure({ on: st.sound_on !== false, ambient: st.ambient_volume ?? 0.35, fx: st.fx_volume ?? 0.5, track: st.ambience || null }); } catch {}
  const on = st.sound_on !== false;
  $("#soundBtn").innerHTML = on
    ? `<svg viewBox="0 0 24 24" width="20" height="20"><path fill="currentColor" d="M4 9v6h4l5 4V5L8 9H4zm12.5 3a4.5 4.5 0 0 0-2.5-4v8a4.5 4.5 0 0 0 2.5-4zM14 3.2v2.1a7 7 0 0 1 0 13.4v2.1a9 9 0 0 0 0-17.6z"/></svg>`
    : `<svg viewBox="0 0 24 24" width="20" height="20"><path fill="currentColor" d="M4 9v6h4l5 4V5L8 9H4zm12.6 3 2.7-2.7-1.3-1.3-2.7 2.7-2.7-2.7-1.3 1.3 2.7 2.7-2.7 2.7 1.3 1.3 2.7-2.7 2.7 2.7 1.3-1.3z"/></svg>`;
  $("#soundBtn").title = on ? "Sound on" : "Sound off";
}
async function saveSettings() {
  const f = $("#settingsForm");
  const hadKey = state.settings.has_sgdb_key;
  const res = await api.save_settings({ sheet_url: f.sheet_url.value.trim(), sgdb_key: f.sgdb_key.value.trim(), refresh_minutes: +f.refresh_minutes.value, ...soundSettings() });
  state.settings = res;
  applySound(); applyFx();
  if (res.startup_error) toast(res.startup_error, "err");
  if (res.pair_error) toast(`Couldn't connect: ${res.pair_error}`, "err");
  else if (res.need_code) openCodePair(res.need_code);
  else if (res.pending) openSheetApproval(res.pending);
  else if (res.paired) toast(`Connected to ${typeof res.paired === "string" ? res.paired : "your sheet"}.`, "ok");
  if (!hadKey && state.settings.has_sgdb_key) { await api.clear_covers(); covers.clear(); }
  const iid = f.igdb_id.value.trim(), isec = f.igdb_secret.value.trim();
  if (iid && isec) {
    const r = await api.set_igdb(iid, isec);
    if (r.error) toast(r.error, "err");
    else { toast("IGDB connected. Missing covers will fill in as you browse.", "ok"); covers.forEach((v, k) => { if (!v) covers.delete(k); }); state.settings.has_igdb = true; render(); }
    f.igdb_id.value = ""; f.igdb_secret.value = "";
  }
  if (f.ebay_id.value || f.ebay_secret.value) {
    const r = await api.set_ebay_keys(f.ebay_id.value, f.ebay_secret.value);
    if (r.error) toast(r.error, "err"); else { state.settings.has_ebay = !r.removed; toast(r.removed ? "eBay removed." : "eBay connected. Physical prices appear in Deals shortly.", "ok"); }
    f.ebay_id.value = ""; f.ebay_secret.value = "";
  }
  if (f.nexus_key.value) {
    const r = await api.set_nexus_key(f.nexus_key.value);
    if (r.error) toast(r.error, "err"); else { state.settings.has_nexus = !r.removed; toast(r.removed ? "Nexus Mods removed." : `Nexus Mods connected${r.name ? ` as ${r.name}` : ""}.`, "ok"); }
    f.nexus_key.value = "";
  }
  if (f.reddit_id.value) {
    const r = await api.set_reddit_app(f.reddit_id.value);
    if (r.error) toast(r.error, "err"); else { state.settings.has_reddit = !r.removed; toast(r.removed ? "Reddit app removed." : "Reddit connected. News reloads now.", "ok"); newsState.data = {}; }
    f.reddit_id.value = "";
  }
  const yk = f.youtube_key.value;
  if (yk) {
    const r = await api.set_youtube_key(yk);
    if (r.error) toast(r.error, "err");
    else { state.settings.has_youtube = !r.removed; toast(r.removed ? "YouTube key removed." : "YouTube API connected.", "ok"); }
    f.youtube_key.value = "";
  }
  scheduleRefresh();
  sync(true);
}
async function copyScript() {
  const text = await api?.connection_script();
  if (!text) return;
  try { await navigator.clipboard.writeText(text); }
  catch { const t = document.createElement("textarea"); t.value = text; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }
  toast("Script copied. Paste it into Apps Script.", "ok");
}
async function copyManifest() {
  const text = await api?.connection_manifest();
  if (!text) return;
  try { await navigator.clipboard.writeText(text); }
  catch { const t = document.createElement("textarea"); t.value = text; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }
  toast("Manifest copied. Paste it over everything in appsscript.json.", "ok");
}

/* ---------- linked accounts ---------- */
const ACCOUNTS = {
  steam: { name: "Steam", color: "#66C0F4", fields: [["a", "Steam Web API key", "password"], ["b", "Your profile link or SteamID64", "text"]],
    help: `<ol><li>Get a free key at <button type="button" class="linkish" data-url="https://steamcommunity.com/dev/apikey">steamcommunity.com/dev/apikey</button> (any domain name works, e.g. <i>localhost</i>).</li><li>In Steam, set <b>Profile → Edit Profile → Privacy → Game details</b> to <b>Public</b>.</li><li>Paste the key and your profile link.</li></ol>` },
  psn: { name: "PlayStation", color: "#2E7BFF", fields: [["a", "NPSSO code", "password"]],
    help: `<ol><li>Sign in at <button type="button" class="linkish" data-url="https://www.playstation.com/">playstation.com</button> in your browser.</li><li>In the same browser, open <button type="button" class="linkish" data-url="https://ca.account.sony.com/api/v1/ssocookie">ca.account.sony.com/api/v1/ssocookie</button>.</li><li>Copy the 64-character code after <b>"npsso"</b> and paste it here. It's like a password: don't share it.</li></ol><p class="fine">PS5, PS4 and PS3 games come in through their trophy lists and play history. Sony doesn't keep play time for PS3 games.</p><p class="fine">This uses Sony's unofficial mobile-app access. It can stop working if Sony changes it; your account is only read.</p>` },
  xbox: { name: "Xbox", color: "#107C10", fields: [],
    help: `<ol><li>Press <b>Sign in with Microsoft</b>. Masterlog shows a short code.</li><li>Open <button type="button" class="linkish" data-url="https://www.microsoft.com/link">microsoft.com/link</button>, type the code and sign in with the account your Xbox profile uses.</li><li>Come back here. Masterlog links on its own once you're done.</li></ol><p class="fine">Masterlog never sees your password. It keeps a read-only token on this PC. Your Xbox library is only the games your Microsoft account holds a license for (bought, redeemed or on Game Pass), so games you only launched through Steam or elsewhere stay out. Hours, achievements and Gamerscore come from your play history. Free, no key needed. Older Xbox 360 purchases may not be listed by Microsoft.</p>
      <div class="xbcode" hidden></div>` },
  heroic: { name: "Heroic (Epic + GOG)", color: "#9F7AEA", fields: [],
    help: `<p class="fine">Reads Heroic's library files on this PC. No password, nothing leaves your computer. Open Heroic at least once first.</p>` },
  itch: { name: "itch.io", color: "#FA5C5C", fields: [["a", "itch.io API key", "password"]],
    help: `<ol><li>Create a key at <button type="button" class="linkish" data-url="https://itch.io/user/settings/api-keys">itch.io/user/settings/api-keys</button>.</li><li>Paste it here.</li></ol>` },
  ea: { name: "EA app", color: "#FF4747", fields: [], exiled: true,
    help: `<p class="fine">Reads the games installed on this PC through the EA app. EA has no free way to read your whole account, so games you own but haven't installed can't be found. No password, nothing leaves your computer. Windows only.</p>` },
  ubisoft: { name: "Ubisoft Connect", color: "#0070FF", fields: [], exiled: true,
    help: `<p class="fine">Reads the games installed on this PC through Ubisoft Connect. Ubisoft has no free way to read your whole account, so games you own but haven't installed can't be found. No password, nothing leaves your computer. Windows only.</p>` },
  nintendo: { name: "Nintendo", color: "#E60012", soon: true },
};
async function renderAccounts() {
  const box = $("#accountsBox");
  const st = await Promise.resolve(api?.accounts_status()).catch(() => null) || {};
  box.innerHTML = Object.entries(ACCOUNTS).map(([k, a]) => {
    const s = st[k] || {};
    if (a.soon) return `<div class="acct"><div class="acct-head"><span class="sw" style="background:${a.color}"></span><span class="acct-id"><span class="acct-name"><b>${a.name}</b></span><span class="st">Experimental, coming in a later update. Nintendo doesn't share libraries, so this will use the Parental Controls app's play time.</span></span></div></div>`;
    const state_ = s.error ? `<span class="st err">${esc(s.error)}</span>` : s.linked ? `<span class="st ok">Linked${s.who ? ` as ${esc(s.who)}` : ""}${s.games ? ` · ${s.games} games` : ""}${s.synced ? ` · synced ${ago(s.synced)}` : ""}</span>` : `<span class="st">${k === "heroic" && !s.found ? "Heroic not found on this PC" : "Not linked"}</span>`;
    return `<div class="acct" data-acct="${k}"><div class="acct-head"><span class="sw" style="background:${a.color}"></span><span class="acct-id"><span class="acct-name"><b>${a.name}</b>${a.exiled ? `<span class="exiletag" title="Launchers you're phasing out">Exiled</span>` : ""}</span>${state_}</span>
      <span class="acct-act">${s.linked ? `<button type="button" class="ghost small" data-unlink="${k}">Unlink</button>` : `<button type="button" class="primary small" data-linkopen="${k}">Link</button>`}</span></div>
      <div class="form" data-linkform="${k}" hidden>${a.help}${a.fields.map(([n, l, t]) => `<label>${l}<input name="acct_${k}_${n}" type="${t}" autocomplete="off"></label>`).join("")}
        <div class="row"><span class="spacer"></span><button type="button" class="primary small" data-link="${k}">${k === "heroic" ? "Link Heroic" : a.exiled ? "Read this PC" : k === "xbox" ? "Sign in with Microsoft" : `Link ${a.name}`}</button></div></div></div>`;
  }).join("") + familyRowHTML() + `<div class="row"><button type="button" class="ghost small" id="syncAccounts">Check accounts now</button><button type="button" class="ghost small" id="reviewImports">Review games not in Masterlog</button><button type="button" class="ghost small" id="showHidden">Hidden games</button></div>`;
}
function familyRowHTML() {
  const d = familyState.data || {};
  const st = !d.linked ? `<span class="st">Not linked</span>` : d.none ? `<span class="st">You're not in a Steam Family</span>`
    : `<span class="st${d.valid ? " ok" : ""}">${d.apps?.length || 0} shared games${d.family ? ` from ${esc(d.family)}` : ""}${d.t ? ` · checked ${ago(new Date(d.t * 1000).toISOString())}` : ""}${d.valid ? "" : " · sign in again to refresh"}</span>`;
  return `<div class="acct"><div class="acct-head"><span class="sw" style="background:#66C0F4"></span><span class="acct-id"><span class="acct-name"><b>Steam Family</b></span>${st}</span>
    <span class="acct-act">${d.linked ? `<button type="button" class="ghost small" data-famlink>${d.valid ? "Check now" : "Sign in again"}</button><button type="button" class="ghost small" data-famunlink>Unlink</button>` : `<button type="button" class="primary small" data-famlink>Sign in to Steam</button>`}</span></div>
    <p class="fine">Shows the games your family shares with you, in Library → Steam Family and on Home. You sign in on Steam's own page in a Masterlog window; Masterlog keeps only a short-lived read-only token, on this PC.</p></div>`;
}
async function linkFamily() {
  const r = await Promise.resolve(api?.steam_family_link()).catch(e => ({ error: String(e) }));
  if (!r || r.error) return toast(r?.error || "Couldn't open Steam's sign-in.", "err");
  toast(r.done ? "Checking your Steam Family…" : "Sign in to Steam in the window that opened. It closes on its own when you're done.");
  let n = 0;
  const tick = async () => { await loadFamily(); if (familyState.data?.apps?.length || familyState.data?.none || ++n > 60) { renderAccounts(); if (familyState.data?.apps?.length) toast(`Found ${familyState.data.apps.length} games shared by your Steam Family.`, "ok"); return; } setTimeout(tick, 4000); };
  setTimeout(tick, 3000);
}
async function linkAccount(k) {
  const v = n => $(`[name="acct_${k}_${n}"]`)?.value.trim() || "";
  const btn = $(`[data-link="${k}"]`); btn.disabled = true; btn.textContent = "Linking…";
  const res = await Promise.resolve(api?.link_account(k, v("a"), v("b"))).catch(e => ({ error: String(e) }));
  btn.disabled = false;
  if (!res || res.error) { toast(res?.error || "Couldn't link.", "err"); btn.textContent = "Try again"; return; }
  if (res.pending) return waitForXbox(res, btn);
  try { FX.play.notify(); } catch {}
  toast(`${ACCOUNTS[k].name} linked${res.who ? ` as ${res.who}` : ""}${res.games ? `. Found ${res.games} games` : ""}. Matching them to your list…`, "ok");
  renderAccounts();
  pollAccounts(true);
}
/* Xbox: you sign in on Microsoft's own page with a short code; Masterlog checks every few seconds until you're done */
function waitForXbox(res, btn) {
  const box = $('[data-linkform="xbox"] .xbcode');
  if (box) { box.hidden = false; box.innerHTML = `<p>Your code</p><b class="code">${esc(res.code)}</b><button type="button" class="ghost small" data-url="${esc(res.url)}">Open microsoft.com/link</button><p class="fine">Waiting for you to sign in…</p>`; }
  btn.textContent = "Get a new code";
  clearTimeout(waitForXbox.t);
  const tick = async () => {
    const r = await Promise.resolve(api?.xbox_link_poll()).catch(e => ({ error: String(e) }));
    if (r?.pending) { waitForXbox.t = setTimeout(tick, 5000); return; }
    if (box) box.hidden = true;
    if (!r || r.error) { toast(r?.error || "Couldn't link Xbox.", "err"); btn.textContent = "Try again"; return; }
    try { FX.play.notify(); } catch {}
    toast(`Xbox linked as ${r.who}. Matching your games to your list…`, "ok");
    renderAccounts();
    pollAccounts(true);
  };
  waitForXbox.t = setTimeout(tick, 5000);
}
let accountsPoll = null, importOffered = false, platSynced = new Set();
function pollAccounts(fast) {
  clearTimeout(accountsPoll);
  let quick = fast ? 5 : 0;     // a few quick looks after you ask, then back to every 2 minutes
  const run = async () => {
    let held = false;
    const d = await Promise.resolve(api?.account_data()).catch(() => null);
    if (d) {
      const before = JSON.stringify(state.facts);
      state.facts = d.facts || {}; state.candidates = d.candidates || []; state.steamWish = d.wishlist || []; state.wishAppids = new Set(d.wish_appids || []);
      if (before !== JSON.stringify(state.facts)) bgRender(true);
      if (d.unreviewed?.length && state.candidates.length && !importOffered && state.canEdit) { importOffered = true; openImport(d.unreviewed); }
      if (state.canEdit) held = await noteBought(d.bought || []) || offerNew(d.new || []);
      if (d.expired?.length) remindExpired(d.expired);
      syncTrophies();
    }
    clearTimeout(accountsPoll);
    accountsPoll = setTimeout(run, d?.running || quick-- > 0 ? 4000 : held ? 13000 : 120000);
  };
  accountsPoll = setTimeout(run, fast ? 2500 : 0);
}
/* a linked account whose sign-in ran out (PlayStation, Xbox) stops updating: say so once a day, not only in Settings */
function remindExpired(list) {
  const day = new Date().toDateString(), told = uiGet("expired_told", {});
  const fresh = list.filter(s => told[s] !== day);
  if (!fresh.length) return;
  uiSet("expired_told", { ...told, ...Object.fromEntries(fresh.map(s => [s, day])) });
  const names = fresh.map(s => SRC_LABEL[s] || s).join(" and "), many = fresh.length > 1;
  toast(`Your ${names} sign-in ran out, so ${many ? "they stopped" : "it stopped"} updating. Link ${many ? "them" : "it"} again with a fresh code.`,
    "err", { label: "Accounts", run: () => openSettings(false, "accounts") });
}
/* Masterlog came back to the front, or you pressed Sync: did you buy something on Steam meanwhile? */
async function checkPurchases(manual) {
  if (manual) offeredNew = "";        // you asked: say it again, also when you missed it the first time
  const r = await Promise.resolve(api?.accounts_nudge?.(!!manual)).catch(() => null);
  if (r) pollAccounts(false);
}
/* a message with a button is still up (or nobody is looking): the next one waits its turn */
const toastBusy = () => state.bg || (!$("#toast").hidden && !!$("#toast .toast-act"));
/* a game on your wishlist that you bought moves to your library, once: put it back and it stays there.
   Returns true when something is still waiting to be said. */
async function noteBought(list) {
  const done = uiGet("bought_done", {});
  const todo = list.filter(b => !done[b.id]).map(b => ({ ...b, g: state.games.find(g => g.row === b.row && g.name === b.game && g.status === "Wishlist") })).filter(b => b.g);
  if (!todo.length) return false;
  if (toastBusy() || noteBought.busy) return true;
  const move = todo.filter(b => b.move), ask = todo.find(b => !b.move);
  const put = (b, status) => Promise.resolve(api?.edit("games", b.g.row, b.game, status)).catch(() => null);
  const remember = l => uiSet("bought_done", { ...uiGet("bought_done", {}), ...Object.fromEntries(l.map(b => [b.id, 1])) });
  if (move.length) {
    const moved = [];
    noteBought.busy = true;
    for (const b of move) {
      const r = await put(b, b.wished ? { status: "Library" } : { status: "Library", platform: b.platform });
      if (r && !r.error) { b.g.status = "Library"; if (!b.wished) b.g.platform = b.platform; moved.push(b); }
    }
    remember(moved);
    noteBought.busy = false;
    if (!moved.length) return true;
    bgRender(true);
    setTimeout(() => sync(false), 1500);
    try { FX.play.notify(); } catch {}
    toast(moved.length === 1 ? `You bought ${moved[0].game}. It moved from your wishlist to your library.` : `You bought ${moved.length} games from your wishlist. They're in your library now.`,
      "party", { label: "Undo", run: async () => { for (const b of moved) await put(b, { status: "Wishlist" }); sync(true); } });
    return true;
  }
  remember([ask]);
  try { FX.play.notify(); } catch {}
  toast(`${ask.game} is on your ${SRC_LABEL[ask.source]} account now, and on your wishlist for ${ask.wished}.`, "party", { label: "Move to library", run: async () => {
    const r = await put(ask, { status: "Library", platform: ask.platform, format: "Digital" });
    toast(r && !r.error ? `${ask.game} is in your library.` : `Couldn't save: ${r?.error || "no connection"}`, r && !r.error ? "ok" : "err");
    sync(true);
  } });
  return true;
}
let offeredNew = "";
function offerNew(items) {
  if (!items.length) return false;
  const key = items.map(i => i.id).sort().join(",");
  if (key === offeredNew) return false;
  if (toastBusy() || $("#importDialog").open) return true;
  offeredNew = key;
  try { FX.play.notify(); } catch {}
  const n = items.length, bought = items.filter(i => !i.wishlist).length;
  toast(n === 1 ? `${items[0].name} just showed up on your ${SRC_LABEL[items[0].source] || ""} ${items[0].wishlist ? "wishlist" : "account"}.` : `${n} new games on your accounts${bought ? ` (${bought} bought)` : ""}.`,
    "party", { label: "Review", run: () => openImport(null, { fresh: items }) });
  return false;
}
async function syncTrophies() {
  // tick the sheet's 100% / Plat box when Steam or PlayStation says you've done it all
  if (!state.canEdit) return;
  for (const g of state.games.filter(g => factsOf(g).ps5_version && g.upgrade && g.upgrade !== "No upgrade" && !g.upgrade_owned && !platSynced.has("up:" + g.name)).slice(0, 6)) {
    platSynced.add("up:" + g.name);
    const r = await Promise.resolve(api?.edit("games", g.row, g.name, { upgrade_owned: true })).catch(() => null);
    if (r && !r.error) { g.upgrade_owned = true; toast(`${g.name}: your PlayStation account has the PS5 version, so the upgrade is marked as owned.`, "ok"); }
  }
  const todo = state.games.filter(g => factsOf(g).complete && !g.platinum && !platSynced.has(g.name)).slice(0, 8);
  for (const g of todo) {
    platSynced.add(g.name);
    await Promise.resolve(api?.edit("games", g.row, g.name, { platinum: true })).catch(() => null);
    g.platinum = true;
  }
  if (todo.length) { render(); toast(todo.length === 1 ? `${todo[0].name}: every achievement unlocked. Badge earned!` : `${todo.length} games just earned their 100% badge.`, "party"); }
}
/* ---------- games on your accounts: pick the ones you care about, by cover ---------- */
const SRC_LABEL = { steam: "Steam", psn: "PlayStation", xbox: "Xbox", heroic: "Heroic", itch: "itch.io", ea: "EA app", ubisoft: "Ubisoft Connect" };
function openImport(sources, opts = {}) {
  const fresh = new Set((opts.fresh || []).map(c => c.id));
  const owned_ = state.candidates.filter(c => !sources || sources.includes(c.source));
  const wish = state.steamWish || [];
  if (!owned_.length && !wish.length) return toast("Everything on your accounts is already in Masterlog.", "ok");
  owned_.sort((a, b) => fresh.has(b.id) - fresh.has(a.id) || (b.minutes || 0) - (a.minutes || 0) || a.name.localeCompare(b.name));
  const all = [...owned_, ...wish.map(w => ({ ...w, wishlist: true }))];
  const tile = (c, i) => `<div class="itile" data-i="${i}" role="checkbox" aria-checked="false" tabindex="0" title="${esc(c.name)}">
      <div class="iart" data-cand="${i}"><span>${esc(c.name)}</span></div>
      ${fresh.has(c.id) ? `<span class="inew">New</span>` : ""}<span class="icheck">✓</span>
      <button type="button" class="ihide" data-hide="${i}" title="Never suggest this game">Never</button>
      <div class="iname">${esc(c.name)}</div><small>${esc(c.platform)} · ${esc(SRC_LABEL[c.source] || c.source)}${c.minutes ? ` · ${Math.round(c.minutes / 6) / 10} h` : ""}</small></div>`;
  const wStart = owned_.length;
  // platform pills: only the platforms these games are on, same colours as the Library's
  const pleaves = all.map(c => PLAT_LEAVES.filter(l => l.match(c)).map(l => l.key));
  const pkeys = new Set(pleaves.flat());
  $("#importForm").innerHTML = `<h2>${opts.fresh?.length ? `New on your accounts` : `Games on your accounts`}</h2>
    <p class="fine">Pick only the ones you're interested in; nothing is added until you say so. "Never" hides a game for good (you can bring it back in Settings → Accounts).</p>
    <p class="fine">Only games are listed: soundtracks, artbooks, demos, servers, editors and other tools from your libraries are left out.</p>
    ${pkeys.size > 1 ? `<div class="iplats" id="impPlats"></div>` : ""}
    ${owned_.length ? `<div class="ihead"><h3>You own these (<span class="icount">${owned_.length}</span>)</h3><label class="iall"><input type="checkbox" data-impall="own"> Select all</label></div><div class="igrid" data-sec="own">${owned_.map((c, i) => tile(c, i)).join("")}</div>` : ""}
    ${wish.length ? `<div class="ihead"><h3>On your Steam wishlist (<span class="icount">${wish.length}</span>)</h3><label class="iall"><input type="checkbox" data-impall="wish"> Select all</label></div><p class="fine">Picked ones go to your Masterlog wishlist.</p><div class="igrid" data-sec="wish">${wish.map((c, i) => tile({ ...c, wishlist: true }, wStart + i)).join("")}</div>` : ""}
    <div class="row sticky"><label class="iall"><input type="checkbox" data-impall="all"> Select everything</label><span id="impCount" class="muted">Nothing picked</span><span class="spacer"></span><button value="later" class="ghost">Not now</button><button value="add" class="primary" id="impAdd" disabled>Add picked</button></div>`;
  const form = $("#importForm");
  form._list = all; form._picked = new Set();
  form._leaves = pleaves; form._pkeys = pkeys; form._plats = new Set();
  importFilter(form);
  $("#importDialog").showModal();
  // covers load as they scroll into view
  const io = new IntersectionObserver(es => es.forEach(e => {
    if (!e.isIntersecting) return; io.unobserve(e.target);
    const c = all[+e.target.dataset.cand];
    Promise.resolve(api?.candidate_cover(c.name, c.platform, c.appid || null, c.art || null)).then(uri => { if (uri) e.target.innerHTML = `<img alt="" decoding="async" src="${uri}">`; }).catch(() => {});
  }), { root: form, rootMargin: "200px" });
  form.querySelectorAll(".iart").forEach(el => io.observe(el));
}
function importPick(form, i, on) {
  const t = form.querySelector(`.itile[data-i="${i}"]`);
  if (!t) return;
  const want = on === undefined ? !form._picked.has(i) : on;
  want ? form._picked.add(i) : form._picked.delete(i);
  t.setAttribute("aria-checked", String(want));
  if (on === undefined) { importCount(form); try { FX.play.tab(); } catch {} }
}
/* only the games on the platforms you picked (none picked: all of them) */
function importFilter(form) {
  const sel = form._plats || new Set(), box = form.querySelector("#impPlats");
  if (box) box.innerHTML = platTreeHTML(sel, form._pkeys, "ip");
  form.querySelectorAll(".itile").forEach(t => { t.hidden = !!sel.size && !(form._leaves[+t.dataset.i] || []).some(k => sel.has(k)); });
  form.querySelectorAll(".igrid").forEach(g => {
    const shown = g.querySelectorAll(".itile:not([hidden])").length, total = g.querySelectorAll(".itile").length;
    const head = g.previousElementSibling?.matches(".ihead") ? g.previousElementSibling : g.previousElementSibling?.previousElementSibling;
    g.hidden = !shown;
    if (head?.matches(".ihead")) { head.hidden = !shown; const n = head.querySelector(".icount"); if (n) n.textContent = sel.size ? `${shown} of ${total}` : total; }
    const note = g.previousElementSibling?.matches("p.fine") ? g.previousElementSibling : null;
    if (note) note.hidden = !shown;
  });
  importCount(form);
}
function importPlat(form, keys) {
  const P = form._plats, on = keys.every(k => P.has(k));
  keys.forEach(k => on ? P.delete(k) : P.add(k));
  try { FX.play.tab(); } catch {}
  importFilter(form);
}
function importCount(form) {
  const n = form._picked.size;
  $("#impCount").textContent = n ? `${n} picked` : "Nothing picked";
  $("#impAdd").disabled = !n;
  // the select-all boxes follow what's picked: ticked when all, half when some
  form.querySelectorAll("[data-impall]").forEach(b => {
    const tiles = [...form.querySelectorAll(b.dataset.impall === "all" ? ".itile:not([hidden])" : `.igrid[data-sec="${b.dataset.impall}"] .itile:not([hidden])`)];
    const on = tiles.filter(t => t.getAttribute("aria-checked") === "true").length;
    b.checked = !!tiles.length && on === tiles.length; b.indeterminate = on > 0 && on < tiles.length;
  });
}
/* Select all / Deselect all, for one section or everything: only the games the platform filter shows */
function importAll(form, sec, on) {
  const tiles = form.querySelectorAll(sec === "all" ? ".itile:not([hidden])" : `.igrid[data-sec="${sec}"] .itile:not([hidden])`);
  tiles.forEach(t => importPick(form, +t.dataset.i, on));
  importCount(form);
  try { FX.play.tab(); } catch {}
}
async function importHide(form, i) {
  const c = form._list[i];
  await Promise.resolve(api?.hide_games([c.id])).catch(() => null);
  form._picked.delete(i);
  form.querySelector(`.itile[data-i="${i}"]`)?.remove();
  importFilter(form);
  state.candidates = state.candidates.filter(x => x.id !== c.id);
  state.steamWish = (state.steamWish || []).filter(x => x.id !== c.id);
  toast(`${c.name} won't be suggested again.`, "", { label: "Undo", run: () => api?.hide_games([c.id], true).then(() => pollAccounts(true)) });
}
async function submitImport(form, action) {
  await api?.accounts_seen();   // whatever you didn't pick stays reviewable, but no longer counts as new
  if (action !== "add") return;
  const chosen = [...form._picked].map(i => form._list[i]);
  if (!chosen.length) return;
  toast(`Adding ${chosen.length} game${chosen.length === 1 ? "" : "s"}…`);
  const res = await Promise.resolve(api?.import_games(chosen.map(c => ({ name: c.name, platform: c.platform, store_link: c.url, wishlist: !!c.wishlist })))).catch(e => ({ error: String(e) }));
  if (!res || res.error) return toast(res?.error || "Couldn't add them.", "err");
  try { FX.play.notify(); } catch {}
  toast(`Welcome aboard: ${res.added.length} game${res.added.length === 1 ? "" : "s"} added.${res.failed.length ? ` ${res.failed.length} couldn't be added.` : ""}`, "party");
  sync(true);
}
async function showHidden() {
  const list = await Promise.resolve(api?.hidden_games()).catch(() => []) || [];
  if (!list.length) return toast("No hidden games.", "ok");
  $("#importForm").innerHTML = `<h2>Hidden from suggestions (${list.length})</h2><p class="fine">Click a game to let Masterlog suggest it again.</p>
    <div class="hiddenlist">${list.map(c => `<button type="button" class="chip" data-unhide="${esc(c.id)}">${esc(c.name)} · ${esc(SRC_LABEL[c.source] || c.source)}</button>`).join("")}</div>
    <div class="row"><span class="spacer"></span><button value="close" class="ghost">Close</button></div>`;
  $("#importForm")._list = []; $("#importForm")._picked = new Set(); $("#importForm")._plats = new Set();
  $("#importDialog").showModal();
}

/* ---------- clock ---------- */
function tick() {
  const now = new Date();
  $("#time").textContent = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  $("#date").textContent = now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  syncLabel();
}

/* ---------- PS2 boot towers ----------
   Each tower rises and falls on the graphics card (a transform animation), so the background moves smoothly at the
   screen's own refresh rate and costs the page nothing; it rests with every other animation when Masterlog isn't in front. */
function towers(force) {
  const c = $("#towers");
  if (!c || (c.childElementCount && !force)) return;
  const rnd = (a, b) => a + Math.random() * (b - a), kind = state.settings.backdrop === "towers" ? "towers" : "dream";
  c.className = kind;
  if (kind === "towers") {
    const n = 26;
    c.innerHTML = Array.from({ length: n }, (_, i) => {
      const base = rnd(0.25, 0.8), depth = rnd(0.35, 1), top = Math.min(0.98, base + 0.12), low = Math.max(0.05, base - 0.12);
      const half = rnd(10, 26);
      return `<i style="left:${((i / n) * 100 + rnd(0, 3.3)).toFixed(2)}%;width:${(rnd(8, 30) * depth).toFixed(1)}px;height:${(top * 100).toFixed(1)}%;--lo:${(low / top).toFixed(3)};--d:${depth.toFixed(2)};animation-duration:${half.toFixed(1)}s;animation-delay:-${rnd(0, half * 2).toFixed(1)}s"></i>`;
    }).join("");
    return;
  }
  /* Dreamscape (2.0): a midnight haze with a faint horizon, glass blocks drifting up and turning slowly, and dust.
     Every piece moves by transform and opacity only, so it all runs on the graphics card like the towers do. */
  const blocks = Array.from({ length: 12 }, () => {
    const d = rnd(0.3, 1), s = (rnd(28, 120) * d).toFixed(0), dur = rnd(60, 140) / (0.6 + d * 0.4);
    return `<b style="left:${rnd(-4, 100).toFixed(1)}%;width:${s}px;height:${s}px;--d:${d.toFixed(2)};--r0:${rnd(0, 90).toFixed(0)}deg;--r1:${rnd(120, 300).toFixed(0)}deg;--x:${rnd(-80, 80).toFixed(0)}px;animation-duration:${dur.toFixed(0)}s;animation-delay:-${rnd(0, dur).toFixed(0)}s"></b>`;
  }).join("");
  const dust = Array.from({ length: 70 }, () => `${rnd(0, 100).toFixed(1)}vw ${rnd(0, 200).toFixed(1)}vh 0 ${rnd(0, 1.2).toFixed(1)}px rgba(var(--tint), ${rnd(0.15, 0.6).toFixed(2)})`).join(",");
  // the still parts come first, so the moving ones never sit under them (that made the browser give each its own layer)
  c.innerHTML = `<div class="horizon"></div><div class="floor"></div><div class="haze h1"></div><div class="haze h2"></div>${blocks}<div class="dust" style="box-shadow:${dust}"></div>`;
}
document.addEventListener("change", e => {
  if (e.target.id !== "backdropPick") return;
  state.settings.backdrop = e.target.value;
  api?.set_pref("backdrop", e.target.value);
  towers(true);
});

/* ---------- your own platform logos on the cases' top strip (the Python side is logos.py) ---------- */
const logoState = { items: {}, spec: null };
async function loadLogos() {
  const r = await Promise.resolve(api?.logos?.()).catch(() => null);
  if (!r) return;
  logoState.items = r.items || {}; logoState.spec = r.spec;
  applyLogos();
}
// one style rule per platform, so a logo is drawn by every case without being copied into each one
function applyLogos() {
  let el = $("#logoStyles");
  if (!el) { el = document.createElement("style"); el.id = "logoStyles"; document.head.appendChild(el); }
  el.textContent = Object.entries(logoState.items).map(([p, l]) => {
    const c = `.case.p-${p.replace(/\W+/g, "")} .band`, url = `url("${l.uri}")`;
    return l.mode === "band"
      ? `${c}{background:${url} center/cover no-repeat!important}${c} .wm,${c} .emblem.sw{display:none}`
      : `${c} .wm,${c} .emblem.sw{display:none}${c}::before{content:"";flex:1 1 auto;min-width:0;height:64%;align-self:center;background:${url} left center/contain no-repeat}`;
  }).join("\n");
}
function paintLogos() {
  const sp = logoState.spec;
  $("#logoSpec").innerHTML = sp ? `<div><b>Logo on the strip</b><span>${sp.mark.size[0]} × ${sp.mark.size[1]} px (6:1) · ${sp.mark.formats.join(" or ")}</span><small>${esc(sp.mark.note)}. Any 6:1 size works; SVG stays sharp at every size.</small></div>
    <div><b>Whole strip</b><span>${sp.band.size[0]} × ${sp.band.size[1]} px (6:1) · ${sp.band.formats.join(", ")}</span><small>${esc(sp.band.note)}.</small></div>` : "";
  const sample = p => caseHTML({ id: -1, name: "Sample", platform: p, status: "Library" }, { noLabel: true });
  $("#logoList").innerHTML = Object.keys(PLAT).map(p => {
    const l = logoState.items[p];
    return `<div class="logorow"><div class="logoprev">${sample(p)}</div><div class="logoinfo"><b>${esc(plat(p).label)}</b><small>${esc(p)} · ${l ? (l.mode === "band" ? "your whole strip" : "your logo") : "the platform's name"}</small></div>
      <div class="logoacts"><button type="button" class="ghost small" data-logo="mark" data-plat="${esc(p)}">Logo…</button><button type="button" class="ghost small" data-logo="band" data-plat="${esc(p)}">Whole strip…</button>${l ? `<button type="button" class="ghost small" data-logo="remove" data-plat="${esc(p)}">Remove</button>` : ""}</div></div>`;
  }).join("");
  // the previews show covers' strips only: no art to fetch
  $("#logoList").querySelectorAll(".art").forEach(a => { a.innerHTML = ""; });
}
async function logoAction(btn) {
  const p = btn.dataset.plat, a = btn.dataset.logo;
  if (a === "remove") await Promise.resolve(api?.remove_logo?.(p)).catch(() => null);
  else {
    const r = await Promise.resolve(api?.set_logo?.(p, a)).catch(e => ({ error: String(e) }));
    if (!r) return;   // the file dialog was closed
    if (r.error) return toast(r.error, "err");
    toast(`${plat(p).label}: ${a === "band" ? "your strip" : "your logo"} is on every ${p} case now.`, "ok");
  }
  await loadLogos();
  paintLogos();
  render();
}

/* ---------- Settings → About: every update, by named wave ---------- */
async function paintWaves() {
  const box = $("#waveList");
  if (!box || box.dataset.done) return;
  const r = await Promise.resolve(api?.waves?.()).catch(() => null);
  if (!r?.waves?.length) return;
  box.dataset.done = "1";
  box.innerHTML = r.waves.map((w, i) => `<details class="wave ${w.current ? "now" : ""}" ${i === 0 ? "open" : ""}>
    <summary><span class="wn">Wave ${w.n}</span><b>${esc(w.title)}</b><small>${esc(w.versions)} · ${esc(fmtDate(w.date))}</small>${w.current ? `<i>You're here</i>` : ""}</summary>
    <ul>${(w.highlights || []).map(h => `<li>${esc(h)}</li>`).join("")}</ul>
    ${(w.hotfixes || []).slice().reverse().map(h => `<div class="hotfix ${h.current ? "now" : ""}"><b>Hotfix ${h.n}</b><small>${esc(h.v)} · ${esc(fmtDate(h.date))}${h.current ? " · you're here" : ""}</small>
      <ul>${(h.notes || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("")}</details>`).join("");
}

/* ---------- Settings → About: what you use on this PC (2.5) ----------
   A count of the tabs, game page tabs and features you open, kept on this PC only and never sent anywhere. After a few
   weeks it shows what you never open, so a cleanup can drop it. Copy diagnostics includes it (names and counts only). */
const USE_NAMES = {
  home: "Home", backlog: "Backlog", modding: "Modding", modpacks: "Modding → Modpacks", modemu: "Modding → Emulation", modretro: "Retro Bay",
  played: "Completed", library: "Library", wishlist: "Wishlist", ranking: "Top 100", stats: "History", timeline: "History → Timeline",
  hunt: "History → Achievements", friends: "Friends", shelf: "Books → Shelf", books: "Books → All books", bookyears: "Books → Read",
  breaking: "News", leaks: "Leaks and rumors", yours: "News → Your games",
  "page:overview": "Game page", "page:ratings": "Game page → Ratings", "page:dlc": "Game page → DLC", "page:milestones": "Game page → Milestones",
  "page:watch": "Game page → Watch", "page:wiki": "Game page → Wiki", "page:news": "Game page → News", "page:edit": "Modify",
  play: "Play button", walk: "Walk the shelves", idle: "Card idling", claude: "Ask Claude", whatnext: "What should I play?",
  review: "Year in review", bigpic: "Big Picture",
};
function noteUse(k) {
  if (!USE_NAMES[k] || !state.settings.ui_state) return;     // not before your settings have loaded, so nothing else in ui_state is lost
  const u = uiGet("usage", null), n = { ...(u?.n || {}) };
  n[k] = (n[k] || 0) + 1;
  uiSet("usage", { since: u?.since || Date.now(), n });
}
function usageParts() {
  const u = uiGet("usage", null);
  if (!u?.since) return null;
  const n = u.n || {};
  return { since: new Date(u.since), days: Math.max(1, Math.round((Date.now() - u.since) / 864e5)),
    used: Object.entries(n).filter(([k]) => USE_NAMES[k]).sort((a, b) => b[1] - a[1]), never: Object.keys(USE_NAMES).filter(k => !n[k]) };
}
/* for Copy diagnostics: one line, names and counts */
function usageText() {
  const u = usageParts();
  if (!u) return "";
  return `since ${isoDay(u.since)} (${u.days} d): ${u.used.map(([k, c]) => `${USE_NAMES[k]} ${c}`).join(", ")}${u.never.length ? `; never: ${u.never.map(k => USE_NAMES[k]).join(", ")}` : ""}`;
}
function paintUsage() {
  const box = $("#usageBox");
  if (!box) return;
  const u = usageParts();
  box.innerHTML = !u ? `<p class="fine">Nothing counted yet.</p>`
    : `<p class="fine">Counted on this PC only, since ${esc(fmtDate(isoDay(u.since)))} (${u.days} ${u.days === 1 ? "day" : "days"}). Copy diagnostics includes it.</p>
      <div class="usage">${u.used.slice(0, 12).map(([k, c]) => `<span class="use"><b>${c}</b>${esc(USE_NAMES[k])}</span>`).join("")}</div>
      ${u.never.length ? `<p class="fine usage-never"><b>Never opened:</b> ${u.never.map(k => esc(USE_NAMES[k])).join(", ")}</p>` : ""}`;
}

/* ---------- weekly backups of the sheet, on this PC (backup.py) ---------- */
async function renderBackups() {
  const box = $("#backupsBox");
  if (!box || !api?.backups) return;
  const d = await Promise.resolve(api.backups()).catch(() => null);
  if (!d) return;
  const last = d.list[0];
  box.innerHTML = `<label class="check"><input type="checkbox" id="backupsOn" ${d.on ? "checked" : ""}> Back up the sheet to this PC every week</label>
    <p class="fine">${last ? `Last backup ${ago(new Date(last.t * 1000).toISOString())} (${d.list.length} kept, ${Math.max(1, Math.round(last.size / 1024))} KB).` : "No backup yet."} Each one is a zip with every tab as a CSV file and the whole thing as JSON; the last 8 are kept.
    <button type="button" class="linkish" data-backupnow>Back up now</button> · <button type="button" class="linkish" data-backupopen>Open the folder</button></p>`;
}
document.addEventListener("click", async e => {
  if (e.target.closest("[data-backupnow]")) {
    const r = await Promise.resolve(api?.backup_now()).catch(err => ({ error: String(err) }));
    toast(r?.error || `Backed up: ${r.file}.`, r?.error ? "err" : "ok");
    return renderBackups();
  }
  if (e.target.closest("[data-backupopen]")) return api?.open_backups();
});
document.addEventListener("change", e => {
  if (e.target.id !== "backupsOn") return;
  state.settings.backups = e.target.checked;
  api?.set_pref("backups", e.target.checked);
});
