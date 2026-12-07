/* Masterlog front end, part 8m: Masterlog 2.2 Simple mode.
   A plain list like the original spreadsheet: only Backlog, Completed and Wishlist, nothing else on screen. Set per
   device (Settings → Sound & look), and offered on the first run. Linked accounts keep filling the three lists. */
"use strict";

const FULL_TABS = TABS.games;
const SIMPLE_TABS = [["backlog", "Backlog"], ["played", "Completed"], ["wishlist", "Wishlist"]];
const SIMPLE_VIEWS = new Set(SIMPLE_TABS.map(t => t[0]));
const simpleOn = () => !!state.settings.simple_mode;
function applySimple() {
  const on = simpleOn();
  document.body.classList.toggle("simple", on);
  TABS.games = on ? SIMPLE_TABS : FULL_TABS;
  if (on) {
    if (state.catalog !== "games") { state.catalog = "games"; document.body.dataset.catalog = "games"; }
    if (!SIMPLE_VIEWS.has(state.view)) state.view = "backlog";
    $("#nowPlay") && ($("#nowPlay").hidden = true);
  }
  const box = $("#simpleMode");
  if (box) box.checked = on;
}
async function setSimple(on) {
  state.settings.simple_mode = !!on;
  await Promise.resolve(api?.set_pref("simple_mode", !!on)).catch(() => {});
  applySimple();
  if (!on && state.view === "backlog") state.view = "home";
  closePanel?.();
  render();
}
// every view change and redraw keeps to the three lists while Simple mode is on
const simpleRenderBase = renderView;
renderView = () => {
  if (simpleOn()) {
    if (state.catalog !== "games") state.catalog = "games";
    if (!SIMPLE_VIEWS.has(state.view)) state.view = "backlog";
  }
  simpleRenderBase();
};
document.addEventListener("change", e => {
  if (e.target.id === "simpleMode") setSimple(e.target.checked).then(() => toast(e.target.checked ? "Simple mode: just Backlog, Completed and Wishlist." : "Simple mode is off: everything is back.", "ok"));
  if (e.target.id === "trayNow") { state.settings.tray_now_playing = e.target.checked; api?.set_pref("tray_now_playing", e.target.checked); }
});
// keyboard shortcuts that open hidden places do nothing in Simple mode
document.addEventListener("keydown", e => {
  if (!simpleOn()) return;
  if (e.ctrlKey && (/^[lL]$/.test(e.key) || e.key === "Tab")) { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
const simpleOpenBase = openSettings;
openSettings = (showHowTo, tab) => {
  simpleOpenBase(showHowTo, tab);
  const box = $("#simpleMode"); if (box) box.checked = simpleOn();
  const tn = $("#trayNow"); if (tn) { tn.checked = state.settings.tray_now_playing !== false; tn.disabled = !state.settings.tray_available; }
};
