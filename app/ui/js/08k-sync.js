/* Masterlog front end, part 8k: sync between your devices, and keeping it yours (2.1).
   The sync light, the close warning, Settings → Sync & security (authenticator codes, recovery codes, your devices,
   adding a phone, lock everyone out), daily snapshots and exports. Loads after 08j, before 09-start. */
"use strict";

/* ---------- the sync light ---------- */
function cloudLabel() {
  const c = state.cloud;
  if (!c || c.state === "off") return setSync("ok", "Saved on this PC");
  const when = c.last_ok ? ago(new Date(c.last_ok * 1000)) : "";
  if (c.state === "busy") return setSync("busy", "Syncing…");
  if (c.state === "nokey") return setSync("busy", "Waiting for your other PC");
  if (c.state === "offline") return setSync("err", c.pending ? "Offline · changes saved here, will sync" : `Offline${when ? ` · synced ${when}` : ""}`);
  if (c.state === "error") return setSync("err", c.pending ? "Not synced yet · changes saved here" : "Sync problem · see Settings");
  if (c.pending) return setSync("busy", "Saving to your devices…");
  setSync("ok", when ? `Synced ${when}` : "Synced");
}
async function pollCloud() {
  if (!api?.cloud_status) return;
  const c = await Promise.resolve(api.cloud_status()).catch(() => null);
  if (!c) return;
  const before = state.cloud?.version;
  state.cloud = c;
  cloudLabel();
  if (before !== undefined && c.version !== before) sync(false);    // something came in from another device
  if ($("#settings")?.open && !$("#syncBox")?.hidden) paintSyncBox();
}
async function syncNow() {
  setSync("busy", "Syncing…");
  checkPurchases(true);
  const c = await Promise.resolve(api?.cloud_now?.()).catch(() => null);
  if (c) state.cloud = c;
  await sync(true);
  if (c?.error) toast(c.error, "err");
}
window.addEventListener("focus", () => { api?.cloud_nudge?.(); checkPurchases(); });

/* ---------- closing with changes still waiting ---------- */
async function closeApp() {
  if (state.cloud?.pending) toast("Sending your last changes to your other devices…");
  const r = await Promise.resolve(api?.win_close()).catch(() => null);
  if (r?.warn) closeWarning(r);
}
function closeWarning(c) {
  c = c || state.cloud || {};
  const d = $("#closeDialog");
  $("#closeWhy").textContent = c.state === "error"
    ? `Google didn't take them (${c.error || "unknown problem"}). If you open Masterlog on another device before this is fixed, it won't have them.`
    : "There's no internet connection. If you open Masterlog on your laptop, Deck or phone before this PC is back online, it won't have them.";
  if (!d.open) d.showModal();
}
window.closeWarning = closeWarning;
document.addEventListener("click", async e => {
  const d = $("#closeDialog");
  if (e.target.id === "closeKeep") d.close();
  if (e.target.id === "closeAnyway") { d.close(); api?.quit_app(true); }
  if (e.target.id === "closeRetry") {
    e.target.disabled = true; e.target.textContent = "Sending…";
    const r = await Promise.resolve(api?.quit_app()).catch(() => null);
    e.target.disabled = false; e.target.textContent = "Retry";
    if (r?.warn) { state.cloud = r; closeWarning(r); toast("Still couldn't send them.", "err"); }
  }
});

/* ---------- Settings → Sync & security ---------- */
const KIND_ICON = { pc: "🖥", deck: "🎮", phone: "📱" };
async function paintSyncBox() {
  const box = $("#syncBox");
  if (!box || !api?.security) return;
  const c = state.cloud || {};
  const line = !c.state || c.state === "off" ? "Not set up: your library is saved on this PC only. Set up sync below to keep your other devices in step."
    : c.state === "nokey" ? c.error
    : c.state === "offline" ? `Offline.${c.pending ? " Your latest changes are saved here and go up as soon as you're back online." : ""}`
    : c.state === "error" ? `Couldn't sync: ${c.error}`
    : `On. ${c.last_ok ? `Last synced ${ago(new Date(c.last_ok * 1000))}${c.took ? ` (${c.took} s)` : ""}.` : ""}${c.pending ? " Sending your latest changes…" : ""}`;
  box.innerHTML = `<div class="syncline"><span class="sync ${c.state === "ok" ? "ok" : c.state === "offline" || c.state === "error" ? "err" : "busy"}"><span class="dot"></span></span>
    <b>Sync</b> <span class="syncmsg">${esc(line)}</span>${c.fix === "drive" ? `<button type="button" class="primary small" data-openscript>Open Apps Script</button>` : ""}${c.state && c.state !== "off" ? `<button type="button" class="ghost small" data-syncnow>Sync now</button>` : ""}</div>`;
}
async function paintSecurity() {
  const box = $("#secBox");
  if (!box || !api?.security) return;
  const s = await Promise.resolve(api.security()).catch(err => ({ error: String(err) }));
  paintSyncBox();
  if (!s?.connected) { box.innerHTML = ""; return; }
  if ((s.script || 0) < 11) {
    box.innerHTML = `<div class="secnote"><b>One step left: update your connection script (about 3 minutes).</b>
      <p class="fine">Sync already works. Authenticator codes, disconnecting devices and adding your phone need version 11 of the script. Follow <b>How to set up sync</b> below: paste the new script and the manifest, then <b>Manage deployments → Edit → New version → Deploy</b>. Your link stays the same.</p></div>`;
    return;
  }
  const devices = (s.devices || []).slice().sort((a, b) => (b.last || 0) - (a.last || 0));
  oldCopies = olderCopies(devices, s.me);
  box.innerHTML = `<div class="sec">
    <h3>Authenticator codes</h3>
    ${s.totp ? `<p class="fine">On. Adding a device needs the 6-digit code from your authenticator app. Recovery codes left: <b>${s.recovery_left ?? "?"}</b> of 8.</p>
      <div class="row"><button type="button" class="ghost small" data-totp="again">Move to a new phone or get new recovery codes</button></div>`
    : `<p class="fine">Off. Turn them on so no one can add a device to your library without your phone (Google Authenticator, Microsoft Authenticator, 2FAS, Authy…).</p>
      <div class="row"><button type="button" class="primary small" data-totp="on">Turn on authenticator codes</button></div>`}
    <h3>Your devices</h3>
    <ul class="devlist">${devices.length ? devices.map(d => `<li><span class="devic">${KIND_ICON[d.kind] || "🖥"}</span><b>${esc(d.name || "Device")}</b>
      <small>${d.id === s.me ? "this one" : d.last ? `last seen ${ago(new Date(d.last))}` : ""}${oldCopies.includes(d.id) ? " · older copy" : ""}</small><span class="spacer"></span>
      ${d.id === s.me ? "" : `<button type="button" class="ghost small" data-revoke="${esc(d.id)}">Disconnect</button>`}</li>`).join("")
      : `<li class="fine">Only this PC so far${s.me === "main" ? " (your first one)" : ""}.</li>`}</ul>
    ${oldCopies.length ? `<p class="fine">The same device was added more than once. The newest stays; the older copies can go.</p>
      <div class="row"><button type="button" class="ghost small" data-oldcopies>Disconnect ${oldCopies.length} older ${oldCopies.length === 1 ? "copy" : "copies"}</button></div>` : ""}
    <div class="row"><button type="button" class="ghost small" data-phone>Add your phone</button>
      ${s.totp ? `<button type="button" class="ghost small danger" data-lockdown>Lock out every other device</button>` : ""}</div>
    <div id="phoneBox"></div>
    <h3>Use this device's library everywhere</h3>
    <p class="fine">For when one device has the library you want: your other devices swap theirs for this one's (games, books, covers, banners and settings) the next time they sync. Each keeps a snapshot of what it had first. You only need this once.</p>
    <div class="row"><button type="button" class="ghost small" data-everywhere>Use this device's library everywhere</button></div>
    <h3>Export</h3>
    <div class="row"><button type="button" class="ghost small" data-export="csv">Save as CSV (zip)</button>
      ${s.sheet === false ? "" : `<button type="button" class="ghost small" data-export="sheet">Write to my Google Sheet</button>`}</div>
    <p class="fine">Writing to your sheet only fills in what changed; it never deletes rows, and the sheet's own formulas are left alone.</p>
  </div>`;
}
async function paintSnapshots() {
  const box = $("#snapBox");
  if (!box || !api?.snapshot_list) return;
  const s = await Promise.resolve(api.snapshot_list()).catch(() => null);
  if (!s) return;
  const drive = Object.entries(s.drive || {}).sort((a, b) => b[1].localeCompare(a[1]));
  const item = (label, name, where) => `<li>${esc(label)} <span class="spacer"></span><button type="button" class="linkish" data-restore="${esc(name)}" data-where="${where}">Restore</button></li>`;
  box.innerHTML = `<details class="howto"><summary>Snapshots: your library as it was on each of the last 30 days</summary>
    <p class="fine">One a day on this PC and one in your Drive (encrypted). Restoring brings every game, replay, book and your ranking back to that day on all your devices; what you added after it is removed. A snapshot of right now is kept first, so you can go back.</p>
    <ul class="snaplist">${(s.device || []).map(x => item(x.name === "before-restore" ? "Just before your last restore" : x.name.startsWith("before-swap-") ? `Just before this device took another's library (${x.name.slice(12, 22)})` : x.name, x.name, "device")).join("") || `<li class="fine">The first one is made today.</li>`}</ul>
    ${drive.length ? `<p class="fine">In your Drive (for a new or replaced PC):</p><ul class="snaplist">${drive.map(([f, day]) => item(day, f, "drive")).join("")}</ul>` : ""}
  </details>`;
}
function paintSyncSettings() { paintSyncBox(); paintSecurity(); paintSnapshots(); }

/* the dialogs (in the pair dialog's frame) */
function pairFrame(html) {
  if ($("#settings").open) $("#settings").close();
  const d = $("#pairDialog");
  if (!d.open) d.showModal();
  $("#pairBody").dataset.stage = "sec";
  $("#pairBody").innerHTML = html;
  $("#pairBody").querySelector("input")?.focus();
}
/* the same phone or PC added again (a phone that lost its pairing): every copy but the one seen last */
let oldCopies = [];
function olderCopies(devices, me) {
  const newest = {}, out = [];
  for (const d of devices) {           // newest first
    const k = `${d.kind || ""}|${(d.name || "").trim().toLowerCase()}`;
    if (d.id === me) { newest[k] = me; continue; }
    if (newest[k] === undefined) newest[k] = d.id; else out.push(d.id);
  }
  return out;
}
function disconnectOld(list, done = 0) {
  if (!list.length) { $("#pairDialog").close(); toast(`Disconnected ${done} older ${done === 1 ? "copy" : "copies"}.`, "ok"); openSettings(true); showSettingsTab("sheet"); return; }
  const total = done + list.length;
  askCode(`Disconnect older copies (${done + 1} of ${total})`,
    done ? "Done. Each code works once, so type the next one your authenticator app shows (it changes every 30 seconds)."
      : "Their keys stop working at once. Type the code from your authenticator app. Each code works once, so you'll type a new one for each copy.",
    async code => {
      const r = await api.device_revoke(list[0], code);
      if (!r?.error || /isn't connected/.test(r.error)) disconnectOld(list.slice(1), done + 1);
      return r?.error && !/isn't connected/.test(r.error) ? r : null;
    });
}
function askCode(title, help, then) {
  pairFrame(`<h2 id="pairTitle">${esc(title)}</h2><p>${esc(help)}</p>
    <form class="codeform" id="codeForm"><input id="codeIn" inputmode="numeric" autocomplete="one-time-code" maxlength="12" placeholder="123 456" aria-label="Code">
    <button class="primary">Continue</button></form><p class="fine" id="codeErr" role="alert"></p>`);
  $("#codeForm").addEventListener("submit", async e => {
    e.preventDefault();
    const btn = e.target.querySelector("button"); btn.disabled = true;
    const r = await then($("#codeIn").value.replace(/\s/g, ""));
    btn.disabled = false;
    if (r?.error) { $("#codeErr").textContent = r.error; $("#codeIn").select(); }
  });
}
async function totpOn(again) {
  const start = async code => {
    const r = await Promise.resolve(api.totp_begin(code || "")).catch(err => ({ error: String(err) }));
    if (r?.error) return r;
    pairFrame(`<h2 id="pairTitle">Scan this with your authenticator app</h2>
      <div class="qrwrap"><img class="qr" alt="QR code for your authenticator app" src="${r.qr}"></div>
      <p class="fine">Can't scan? Choose "Enter a setup key" in the app and type: <code class="secret">${esc(r.secret)}</code> (time-based).</p>
      <p>Then type the 6-digit code it shows:</p>
      <form class="codeform" id="codeForm"><input id="codeIn" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="123 456" aria-label="Code">
      <button class="primary">Turn on</button></form><p class="fine" id="codeErr" role="alert"></p>`);
    $("#codeForm").addEventListener("submit", async e => {
      e.preventDefault();
      const f = await Promise.resolve(api.totp_finish($("#codeIn").value.replace(/\s/g, ""))).catch(err => ({ error: String(err) }));
      if (f?.error) { $("#codeErr").textContent = f.error; return; }
      showRecovery(f.codes);
    });
    return null;
  };
  if (again) askCode("Enter a code from your current authenticator", "Moving codes to a new phone (or making new recovery codes) needs a code from the app you use now. Lost it? Use a recovery code.", start);
  else { const r = await start(""); if (r?.error) toast(r.error, "err"); }
}
function showRecovery(codes) {
  pairFrame(`<h2 id="pairTitle">Authenticator codes are on</h2>
    <p>Keep these 8 recovery codes safe. Each one adds a device once, if you lose the phone with your authenticator app. They're shown only now.</p>
    <ol class="recov">${codes.map(c => `<li><code>${esc(c)}</code></li>`).join("")}</ol>
    <p class="fine">Keep them offline: a password manager, a USB stick or a printout. Not in your Google Sheet or Drive: anyone who gets into your Google account could use them there.</p>
    <div class="row"><button type="button" class="ghost" id="recCopy">Copy</button><button type="button" class="ghost" id="recSave">Save as .txt</button><span class="spacer"></span><button type="button" class="primary" id="recDone">I've saved them</button></div>`);
  $("#recCopy").addEventListener("click", () => navigator.clipboard?.writeText(`Masterlog recovery codes\n${codes.join("\n")}`).then(() => toast("Copied.", "ok")));
  $("#recSave").addEventListener("click", async () => { const r = await api.save_recovery(codes); toast(r?.error || `Saved to ${r.path}`, r?.error ? "err" : "ok"); });
  $("#recDone").addEventListener("click", () => { $("#pairDialog").close(); openSettings(true); showSettingsTab("sheet"); });
}
async function showPhone() {
  const box = $("#phoneBox");
  const r = await Promise.resolve(api.phone_link()).catch(err => ({ error: String(err) }));
  if (r?.error) { box.innerHTML = `<p class="fine err">${esc(r.error)}</p>`; return; }
  box.innerHTML = `<div class="phonebox"><img class="qr" alt="QR code for Masterlog on your phone" src="${r.qr}">
    <div><ol class="pairsteps"><li>Point your phone's camera at the code and open the link.</li>
      <li>iPhone: tap <b>Share → Add to Home Screen</b>. Android: <b>⋮ → Install app</b>.</li>
      <li>Open Masterlog from your Home Screen and type the code from your authenticator app.</li></ol>
    <p class="fine">The code only holds your connection link, which opens nothing without a code from your authenticator. It disappears in 2 minutes.</p></div></div>`;
  clearTimeout(showPhone.t);
  showPhone.t = setTimeout(() => { if ($("#phoneBox")) $("#phoneBox").innerHTML = ""; }, 120000);
}
document.addEventListener("click", async e => {
  const t = e.target;
  if (t.closest("[data-syncnow]")) { await syncNow(); paintSyncSettings(); }
  if (t.closest("[data-openscript]")) api.open("https://script.google.com/home");   // your scripts: pick the Masterlog one
  if (t.closest("[data-totp]")) totpOn(t.closest("[data-totp]").dataset.totp === "again");
  if (t.closest("[data-phone]")) showPhone();
  if (t.closest("[data-oldcopies]")) disconnectOld(oldCopies.slice());
  const rv = t.closest("[data-revoke]");
  if (rv) askCode("Disconnect this device?", "Its key stops working at once. Type the code from your authenticator app to confirm.", async code => {
    const r = await api.device_revoke(rv.dataset.revoke, code);
    if (!r?.error) { $("#pairDialog").close(); toast("Disconnected.", "ok"); openSettings(true); showSettingsTab("sheet"); }
    return r;
  });
  if (t.closest("[data-lockdown]")) askCode("Lock out every other device?", "Every other PC, Deck and phone stops syncing at once and needs a new code to come back, and your library gets a new encryption key. This PC stays connected. Type the code from your authenticator app to confirm.", async code => {
    const r = await api.lockdown(code);
    if (!r?.error) { $("#pairDialog").close(); toast("Every other device is locked out.", "ok"); openSettings(true); showSettingsTab("sheet"); }
    return r;
  });
  const ex = t.closest("[data-export]");
  if (ex) {
    ex.disabled = true;
    const r = await Promise.resolve(ex.dataset.export === "csv" ? api.export_csv() : api.export_sheet()).catch(err => ({ error: String(err) }));
    ex.disabled = false;
    if (r?.error) toast(r.error, "err");
    else if (r.tabs) toast(`Written to your sheet: ${Object.values(r.tabs).reduce((n, x) => n + x.changed, 0)} rows changed, ${Object.values(r.tabs).reduce((n, x) => n + x.added, 0)} added.`, "ok");
    else toast(`Saved ${r.file}.`, "ok");
  }
  const ev = t.closest("[data-everywhere]");
  if (ev) {
    if (!ev.dataset.armed) { ev.dataset.armed = "1"; ev.textContent = "Click again: replace the library on every other device"; return; }
    ev.disabled = true;
    const r = await Promise.resolve(api.library_everywhere()).catch(err => ({ error: String(err) }));
    if (r?.error) { toast(r.error, "err"); ev.disabled = false; return; }
    toast(`Done. Your other devices take this library (${r.rows} items) the next time they sync.`, "ok");
    ev.textContent = "Sent to your other devices";
    sync(true);
  }
  const rs = t.closest("[data-restore]");
  if (rs) {
    if (!rs.dataset.armed) { rs.dataset.armed = "1"; rs.textContent = "Click again to restore"; return; }
    rs.disabled = true;
    const r = await Promise.resolve(api.snapshot_restore(rs.dataset.restore, rs.dataset.where)).catch(err => ({ error: String(err) }));
    if (r?.error) { toast(r.error, "err"); rs.disabled = false; return; }
    toast("Restored. Your other devices follow in a moment.", "ok");
    sync(true); paintSnapshots();
  }
});

/* a new device joining with a code */
function openCodePair(title) {
  askCode("Enter a code from your authenticator app", `Your connection${typeof title === "string" ? ` (${title})` : ""} needs a code to add this device: the 6-digit code from the app, or one of your recovery codes.`, async code => {
    const r = await Promise.resolve(api.pair_code(code)).catch(err => ({ error: String(err) }));
    if (r?.error) return r;
    pairFrame(`<h2 id="pairTitle">This device is connected</h2><p class="pair-ok">✓ Your library is coming over now.</p>
      <p>Your account keys (Steam, PlayStation and the rest) come sealed from one of your other PCs: they arrive the next time Masterlog is open there.${r.recovery_left !== undefined && r.recovery_left !== null ? ` You have ${r.recovery_left} recovery codes left.` : ""}</p>`);
    state.settings = await api.get_settings(); sync(true);
    return null;
  });
}
