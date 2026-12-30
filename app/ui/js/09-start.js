/* Masterlog front end, part 9 of 9: starting up.
   The parts load in order as plain scripts and share one global scope (see index.html). */
"use strict";

/* ---------- errors worth knowing about: kept (scrubbed) for Settings → Source status → Copy diagnostics ---------- */
const errSeen = new Map();
/* where in Masterlog's own scripts an error came from ("05-panel.js:123"), so a pasted report says which screen it was */
function errorPlace(err) {
  const m = String(err?.stack || "").match(/\/((?:js\/)?[\w.-]+\.js):(\d+)(?::\d+)?\)?\s*(?:\n|$)/);
  return m ? ` (at ${m[1].replace(/^js\//, "")}:${m[2]})` : "";
}
function noteError(where, err) {
  const msg = (String(err?.message || err || "").slice(0, 560) + errorPlace(err)).trim();
  if (!msg || /AbortError|ResizeObserver loop/.test(msg)) return;
  const k = where + "|" + msg, now = Date.now();
  if (now - (errSeen.get(k) || 0) < 5000) return;
  errSeen.set(k, now);
  try { window.pywebview?.api?.ui_error?.(where, msg)?.catch?.(() => {}); } catch {}
}
function watchApi(raw) {
  return new Proxy(raw, { get(t, k) {
    const f = t[k];
    if (typeof f !== "function") return f;
    return (...a) => {
      let p;
      try { p = f.apply(t, a); } catch (e) { noteError(`api.${String(k)}`, e); throw e; }
      return Promise.resolve(p).catch(e => { noteError(`api.${String(k)}`, e); throw e; });
    };
  } });
}
window.addEventListener("error", e => noteError(`${(e.filename || "").split("/").pop()}:${e.lineno || 0}`, e.error || e.message));
window.addEventListener("unhandledrejection", e => noteError("promise", e.reason));
/* slow moments: when the page freezes for a while, note which tab it was on, so a "it lags" report says where */
const slowLog = [];
function noteSlow(kind, ms) {
  if (ms < 250) return;
  slowLog.push({ at: new Date().toISOString().slice(11, 19), where: `${state.catalog}/${state.view}${panelItem ? `+panel:${currentPanelTab || ""}` : ""}`, kind, ms: Math.round(ms) });
  if (slowLog.length > 30) slowLog.shift();
}
try { new PerformanceObserver(l => l.getEntries().forEach(e => noteSlow("freeze", e.duration))).observe({ type: "longtask", buffered: false }); } catch {}
/* what the window looks like from the inside: no names, no keys */
function uiDiag() {
  let pads = [];
  try { pads = [...(navigator.getGamepads?.() || [])].filter(Boolean).map(p => p.id.replace(/\(.*?\)/g, "").trim().slice(0, 40)); } catch {}
  const ua = navigator.userAgent.match(/(Edg|Chrome|QtWebEngine)\/[\d.]+/g) || [];
  return { view: state.view, window: `${innerWidth}x${innerHeight}`, screen: `${screen.width}x${screen.height}`, dpr: devicePixelRatio, scale: state.settings?.scale || 1,
    engine: ua.join(" "), pads, games: state.games?.length || 0, books: state.books?.length || 0, big_picture: document.body.classList.contains("bigpic"), online: navigator.onLine,
    layers_hint: document.querySelectorAll("#view .case").length, slow: slowLog.slice(-15), use: usageText() };
}
async function copyDiagnostics(show) {
  const out = $("#diagText"), b = $("#diagCopy");
  const text = await Promise.resolve(api?.diagnostics?.(uiDiag())).catch(e => `Couldn't build the report: ${e?.message || e}`);
  if (!text) return;
  out.value = text; out.hidden = false;
  if (show) return;
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch {}
  if (!ok) { out.select(); try { ok = document.execCommand("copy"); } catch {} }
  if (b) { b.textContent = ok ? "Copied" : "Select the text below and copy it"; setTimeout(() => { b.textContent = "Copy diagnostics"; }, 2500); }
}

/* ---------- in the background (minimized, or closed to the tray): rest ----------
   Animations stop, repeating checks skip their turn, and nothing redraws; on the way back, whatever changed meanwhile
   is drawn once and the sheet is read again if it's due. Card idling carries on (it runs in Masterlog's Python side). */
function setBackground(on) {
  on = !!on;
  if (!!state.bg === on) return;
  state.bg = on;
  document.body.classList.toggle("bg", on);
  try { FX.duck(on); } catch {}
  if (on) return;
  if (bgDirty || bgPanelDirty) bgRender(bgPanelDirty);
  if (Date.now() - (state.lastSyncT || 0) > (+state.settings.refresh_minutes || 2) * 60000) sync(false);
  checkPurchases();
  tick();
}
window.setBackground = setBackground;
document.addEventListener("visibilitychange", () => setBackground(document.hidden));

/* ---------- start ---------- */
async function start() {
  api = window.pywebview?.api ? watchApi(window.pywebview.api) : null;
  bindGlobal(); tick(); every(15000, tick);
  if (!api) { $("#intro")?.remove(); towers(); render(); return; }
  state.settings = await api.get_settings();
  applySound(); applyScale(state.settings.scale || 1); applyFx(); applySimple();
  // started with Windows into the tray: no intro, and rest until the window is opened
  if (state.settings.launched_hidden) setBackground(true);
  loadLogos();
  Object.assign(newsState.seen, uiGet("news_seen", {}));
  state.dlcMarks = await Promise.resolve(api.dlc_marks()).catch(() => ({})) || {};
  document.body.classList.toggle("bigpic", !!state.settings.big_picture);
  if (state.settings.intro !== false && !window.SKIP_INTRO && !state.settings.launched_hidden) await new Promise(r => playIntro(r));
  else $("#intro")?.remove();
  try { FX.startAmbient(false); } catch {}
  towers();
  state.mode = ["list", "side"].includes(state.settings.view_mode) ? state.settings.view_mode : "covers";
  const cached = await api.cached();
  if (cached?.games?.length) applyData(cached);
  render(); syncLabel(); scheduleRefresh();
  paintCards(); loadAssistant();      // card idling and Ask Claude show in the top bar only once they're set up
  if (state.settings.pair_pending) openSheetApproval(state.settings.pair_pending);
  sync(false);
  setTimeout(() => checkForUpdate(false), 4000);
  every(6 * 3600 * 1000, () => checkForUpdate(false));
  every(5 * 60 * 1000, refreshUpdated);
  setTimeout(checkNewsDot, 15000); every(15 * 60 * 1000, checkNewsDot);
  setTimeout(() => loadDeals(false), 6000); every(30 * 60 * 1000, () => loadDeals(false));
  every(60 * 1000, pollRenames);
  setTimeout(loadFamily, 3000); every(10 * 60 * 1000, loadFamily);
  setTimeout(loadInstalled, 2500); every(5 * 60 * 1000, () => loadInstalled());
  setTimeout(loadFriends, 5000); every(10 * 60 * 1000, () => loadFriends());
  setTimeout(setupChrome, 600);
  every(4000, pollCloud);
  every(5000, async () => { const a = await Promise.resolve(api?.itch_added()).catch(() => []); if (a?.length) { toast(`Added to your wishlist from itch.io: ${a.join(", ")}.`, "party"); sync(true); } });
  every(15 * 60 * 1000, () => { if (state.catalog === "news") loadNews(state.view, true); });
  pollAccounts(false);
}
/* a start that fails says so on screen, with the reason and a way to try again, instead of leaving an empty window */
function bootFailed(err) {
  noteError("start", err);
  if ($("#bootFail")) return;
  const box = document.createElement("div");
  box.id = "bootFail";
  box.innerHTML = `<h2>Masterlog couldn't start</h2><p>${esc(String(err?.message || err || "Unknown error")).slice(0, 400)}</p>
    <div class="row"><button type="button" class="primary" onclick="location.reload()">Try again</button></div>`;
  document.body.append(box);
  $("#intro")?.remove();
}
const boot = () => start().catch(bootFailed);
if (window.pywebview?.api) boot();
else window.addEventListener("pywebviewready", boot, { once: true });
