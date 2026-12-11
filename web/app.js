/* Masterlog on your phone (2.1): browse your library, open a game, change its status and progress.
   Talks only to your own connection script (the link from Masterlog's QR code), joins with a code from your
   authenticator app, and reads and writes the same encrypted sync files as your PCs. Nothing about your library
   is in this page or on GitHub: it lives on this phone (IndexedDB) and, sealed, in your own Drive.
   Can't do here: launching games, linking accounts, card idling, covers your PCs found by themselves. */
"use strict";

const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const enc = new TextEncoder(), dec = new TextDecoder();
const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const LABEL_FILE = enc.encode("masterlog library v1"), LABEL_WRAP = enc.encode("masterlog wrap");
const TABS = ["games", "plays", "books"];
const FIELD = /^[a-z0-9%_ ]{1,40}$/;
const MAX_TEXT = 20000;

/* ---------- this phone's own storage ---------- */
const idb = (() => {
  let p;
  const open = () => p || (p = new Promise((ok, no) => {
    const r = indexedDB.open("masterlog", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("kv");
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  }));
  const tx = async (mode, fn) => { const db = await open(); return new Promise((ok, no) => { const t = db.transaction("kv", mode); const r = fn(t.objectStore("kv")); t.oncomplete = () => ok(r?.result); t.onerror = () => no(t.error); }); };
  return { get: k => tx("readonly", s => s.get(k)), set: (k, v) => tx("readwrite", s => s.put(v, k)), clear: () => tx("readwrite", s => s.clear()) };
})();

/* This phone's pairing. Safari can't read a stored X25519 key back (WebKit bug 312279): the whole record came back
   empty, so the phone asked for a code on every start and was added again each time. So the pairing is kept as plain
   values, the private key as bytes locked with an AES key (which Safari does keep), and the keys in their own record. */
const CONF_FIELDS = ["url", "key", "device", "name", "pub", "privBox"];
async function saveConf() {
  if (!S.conf) return;
  const plain = {};
  for (const k of CONF_FIELDS) if (S.conf[k] != null) plain[k] = S.conf[k];
  await idb.set("conf", plain);
  await idb.set("keys", { lock: S.conf.lock || null, seal: S.conf.seal || null });
}
async function loadConf() {
  let conf = null, keys = null;
  try { conf = await idb.get("conf"); } catch {}
  try { keys = await idb.get("keys"); } catch {}
  if (!conf || typeof conf !== "object") return null;
  const out = {};
  for (const k of CONF_FIELDS) if (conf[k] != null) out[k] = conf[k];
  out.lock = keys?.lock || null;
  out.seal = keys?.seal || conf.seal || null;          // pairings from before 2.3.9 kept it in the same record
  if (conf.priv && !out.privBox) out.priv = conf.priv;  // same: only in memory until the encryption key arrives
  return out;
}
async function lockPriv(privateKey) {
  const lock = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, lock, await crypto.subtle.exportKey("pkcs8", privateKey)));
  return { lock, privBox: { iv: b64(iv), ct: b64(ct) } };
}
async function privKey() {
  if (S.conf.priv) return S.conf.priv;
  if (!S.conf.lock || !S.conf.privBox) throw new Error("This phone lost its pairing. Connect it again with a code.");
  const pk = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(S.conf.privBox.iv) }, S.conf.lock, unb64(S.conf.privBox.ct));
  return crypto.subtle.importKey("pkcs8", pk, { name: "X25519" }, false, ["deriveBits"]);
}

const S = { conf: null, lib: { rows: {}, meta: {}, seen: {}, pending: 0 }, view: "playing", q: "", status: "idle", error: "", covers: {} };

/* ---------- your connection script ---------- */
function validLink(url) {
  try { const u = new URL(url); return u.protocol === "https:" && u.hostname === "script.google.com" && /^\/macros\/s\/[\w-]{20,}\/exec$/.test(u.pathname) && !u.search && !u.hash; }
  catch { return false; }
}
async function call(body) {
  if (!validLink(S.conf?.url)) throw new Error("No connection link.");
  const r = await fetch(S.conf.url, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "text/plain;charset=utf-8" }, redirect: "follow", credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store" });
  const out = await r.json();
  if (out.error) { const e = new Error(out.error); e.code = out.code; throw e; }
  return out;
}
const authed = body => call({ ...body, key: S.conf.key });

/* ---------- encryption: the same as the PCs (pair.py, cloud.py) ---------- */
async function hkdf(secret, salt, info) {
  const k = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt, info: enc.encode(info) }, k, 256));
}
async function unwrap(blobB64) {
  const blob = unb64(blobB64), eph = blob.slice(0, 32), nonce = blob.slice(32, 44), ct = blob.slice(44);
  const ephKey = await crypto.subtle.importKey("raw", eph, { name: "X25519" }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: "X25519", public: ephKey }, await privKey(), 256));
  const salt = new Uint8Array(64); salt.set(eph); salt.set(unb64(S.conf.pub), 32);
  const k = await crypto.subtle.importKey("raw", await hkdf(shared, salt, "masterlog wrap v1"), "AES-GCM", false, ["decrypt"]);
  const raw = await crypto.subtle.decrypt({ name: "AES-GCM", iv: nonce, additionalData: LABEL_WRAP }, k, ct);
  return crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);   // kept on this phone, never readable again
}
async function gz(bytes, how) {
  const s = new Blob([bytes]).stream().pipeThrough(how === "in" ? new CompressionStream("gzip") : new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(s).arrayBuffer());
}
async function openFile(bytes) {
  if (bytes[0] !== 77 || bytes[1] !== 76 || bytes[2] !== 49) throw new Error("Not a Masterlog file.");
  const raw = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes.slice(3, 15), additionalData: LABEL_FILE }, S.conf.seal, bytes.slice(15));
  return JSON.parse(dec.decode(await gz(new Uint8Array(raw), "out")));
}
async function sealFile(obj) {
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: LABEL_FILE }, S.conf.seal, await gz(enc.encode(JSON.stringify(obj)), "in")));
  const out = new Uint8Array(15 + ct.length); out.set([77, 76, 49]); out.set(nonce, 3); out.set(ct, 15);
  return out;
}

/* ---------- your library: rows with a time on every field, newest edit wins (store.py) ---------- */
const alive = r => !r.del || Math.max(0, ...Object.values(r.ft).map(t => t[0])) > r.del;
const later = (a, b) => !b || a[0] > b[0] || (a[0] === b[0] && String(a[1]) > String(b[1]));
function cleanRow(it) {
  if (!it || typeof it.u !== "string" || !/^[0-9a-f]{8,40}$/.test(it.u) || !TABS.includes(it.tab) || typeof it.f !== "object" || typeof it.ft !== "object") return null;
  const out = { u: it.u, tab: it.tab, f: {}, ft: {}, del: Number.isInteger(it.del) && it.del > 0 ? it.del : 0 };
  for (const [k, t] of Object.entries(it.ft).slice(0, 80)) {
    const v = it.f[k] ?? "";
    if (!FIELD.test(k) || typeof v !== "string" || !Array.isArray(t) || t.length !== 2 || !Number.isInteger(t[0]) || typeof t[1] !== "string") continue;
    out.f[k] = v.slice(0, MAX_TEXT); out.ft[k] = [t[0], t[1].slice(0, 40)];
  }
  return out;
}
/* "Use this device's library everywhere" on a PC starts a new library epoch: copies from before it are ignored,
   and a newer one replaces what's here (store.py does the same) */
const epochOf = m => m && typeof m === "object" && Number.isInteger(m.t) ? [m.t, String(m.d || "")] : [0, ""];
const epochCmp = (a, b) => a[0] - b[0] || (a[1] > b[1] ? 1 : a[1] < b[1] ? -1 : 0);
const validEpoch = v => v && typeof v === "object" && typeof v.id === "string" && v.id.length <= 40 && typeof v.from === "string" && v.from.length <= 40;
function merge(snap) {
  const cmp = epochCmp(epochOf(snap?.meta?.epoch), epochOf(S.lib.meta.epoch));
  if (cmp < 0) return 0;
  if (cmp > 0) return adopt(snap);
  let n = 0;
  for (const raw of Array.isArray(snap?.rows) ? snap.rows.slice(0, 50000) : []) {
    const it = cleanRow(raw);
    if (!it) continue;
    const mine = S.lib.rows[it.u] || (S.lib.rows[it.u] = { tab: it.tab, f: {}, ft: {}, del: 0 });
    if (mine.tab !== it.tab) continue;
    for (const [k, t] of Object.entries(it.ft)) if (later(t, mine.ft[k])) { mine.f[k] = it.f[k]; mine.ft[k] = t; n++; }
    if (it.del > (mine.del || 0)) { mine.del = it.del; n++; }
  }
  for (const k of ["ranking", "options", "title"]) {
    const m = snap?.meta?.[k], cur = S.lib.meta[k];
    if (m && typeof m === "object" && Number.isInteger(m.t) && (!cur || m.t > cur.t)) { S.lib.meta[k] = { v: m.v, t: m.t, d: String(m.d || "").slice(0, 40) }; n++; }
  }
  return n;
}
function adopt(snap) {
  const e = snap.meta.epoch;
  if (!validEpoch(e.v) || !Array.isArray(snap.rows)) return 0;
  const theirs = {};
  for (const raw of snap.rows.slice(0, 50000)) { const it = cleanRow(raw); if (it) theirs[it.u] = it; }
  for (const [u, r] of Object.entries(S.lib.rows))
    if (!theirs[u]) r.del = Math.max(e.t, ...Object.values(r.ft).map(t => t[0])) + 1;
  for (const [u, it] of Object.entries(theirs)) {
    const mine = S.lib.rows[u];
    if (mine && mine.tab !== it.tab) continue;
    S.lib.rows[u] = { tab: it.tab, f: it.f, ft: it.ft, del: it.del };
  }
  for (const k of ["ranking", "options", "title"]) {
    const m = snap.meta[k];
    if (m && typeof m === "object" && Number.isInteger(m.t)) S.lib.meta[k] = { v: m.v, t: m.t, d: String(m.d || "").slice(0, 40) };
  }
  S.lib.meta.epoch = { v: { id: e.v.id, from: e.v.from }, t: e.t, d: String(e.d || "").slice(0, 40) };
  S.lib.pending = S.lib.pending || Date.now(); S.edits = (S.edits || 0) + 1;     // send the chosen library back up as this phone's copy
  return Object.keys(theirs).length || 1;
}
function live(tab) {
  return Object.entries(S.lib.rows).filter(([, r]) => r.tab === tab && alive(r)).map(([u, r]) => ({ u, ...r.f }))
    .sort((a, b) => (+a._pos || 0) - (+b._pos || 0));
}
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };   // your date, not UTC's
const STAMPS = [["games", "completed", "status", "Completed"], ["games", "dropped", "status", "Dropped"], ["plays", "finished on", "finished", "TRUE"], ["books", "finished", "status", "Read"]];
function edit(uid, changes) {
  const r = S.lib.rows[uid], t = Date.now(), dev = S.conf.device, before = { ...r.f };
  for (const [k, v] of Object.entries(changes)) if (r.f[k] !== v) { r.f[k] = String(v).slice(0, MAX_TEXT); r.ft[k] = [t, dev]; }
  for (const [tab, date, by, when] of STAMPS) {        // the sheet's formulas, as on your PCs
    if (tab !== r.tab) continue;
    if (r.f[by] === when && !r.f[date]) { r.f[date] = today(); r.ft[date] = [t, dev]; }
    else if (r.f[by] !== when && before[by] === when && r.f[date] && !r.f["_m_" + date]) { r.f[date] = ""; r.ft[date] = [t, dev]; }
  }
  S.lib.pending = S.lib.pending || t; S.edits = (S.edits || 0) + 1;
  save(); render(); pushSoon();
}

/* ---------- keeping in step ---------- */
let pushTimer = null, busy = false;
const save = () => idb.set("lib", S.lib);
function setStatus(st, err = "") { S.status = st; S.error = err; paintSync(); }
function pushSoon(ms = 2500) { clearTimeout(pushTimer); pushTimer = setTimeout(() => cycle(true), ms); }
async function cycle(pushOnly) {
  if (busy || !S.conf?.key) return;
  busy = true; setStatus("busy");
  try {
    const got = await authed({ action: "state_get" });
    if (!S.conf.seal) {
      if (!got.wrapped) { setStatus("nokey", "Waiting for one of your PCs to send the encryption key. Open Masterlog on a PC."); return; }
      S.conf.seal = await unwrap(got.wrapped); await saveConf();
    }
    if (!pushOnly) await pull(got.state || {});
    if (S.lib.pending || !(got.state || {})["sync:" + S.conf.device]) await push();
    loadCovers(got.state || {});
    setStatus("ok"); S.lastOk = Date.now();
  } catch (e) {
    if (e.code === "auth") { setStatus("error", "This phone was disconnected. Connect it again with a code."); S.conf.key = ""; await saveConf(); render(); }
    else setStatus(navigator.onLine === false || e instanceof TypeError ? "offline" : "error", navigator.onLine === false || e instanceof TypeError ? "No internet connection." : e.message);
  } finally { busy = false; paintSync(); }
}
async function pull(state) {
  let changed = 0;
  for (const [name, sec] of Object.entries(state)) {
    if (!name.startsWith("sync:") || name.startsWith("sync:~") || name === "sync:" + S.conf.device) continue;
    const info = sec?.data || {}, dev = name.slice(5);
    if (!(sec.t > (S.lib.seen[dev] || 0)) || typeof info.n !== "string" || !/^ml-sync-[a-z0-9]{1,32}\.bin$/.test(info.n)) continue;
    try {
      const f = await authed({ action: "file_get", name: info.n });
      changed += merge(await openFile(unb64(f.data)));
      S.lib.seen[dev] = sec.t;
    } catch { /* sealed with another key, or damaged: skip it */ }
  }
  await save();
  if (changed) render();
}
async function push() {
  const stamp = S.edits || 0, t = Math.max(Date.now(), (S.lib.sentT || 0) + 1);
  const snap = { v: 1, dev: S.conf.device, name: S.conf.name, t, rows: Object.entries(S.lib.rows).map(([u, r]) => ({ u, tab: r.tab, f: r.f, ft: r.ft, del: r.del || 0 })), meta: S.lib.meta };
  const name = "ml-sync-" + S.conf.device + ".bin";
  await authed({ action: "file_put", name, data: b64(await sealFile(snap)), mime: "application/octet-stream" });
  await authed({ action: "state_put", sections: { ["sync:" + S.conf.device]: { t, data: { n: name, name: S.conf.name, kind: "phone" } } } });
  S.lib.sentT = t;
  if ((S.edits || 0) === stamp) S.lib.pending = 0;      // an edit made during the upload goes up next round
  await save();
}

/* covers: the ones you picked (links) and your own images (from your Drive); the rest show their title */
function norm(s) {
  return String(s).toLowerCase().replace(/&/g, "and").replace(/[™®©:'’!.,\-–()]/g, " ")
    .replace(/\b(the|edition|remastered|remake|definitive|goty|game of the year)\b/g, " ").replace(/\s+/g, " ").trim();
}
let coversBusy = false, coversSaved = 0;
const COVER_LANES = 4;            // covers fetched side by side; each one appears as soon as it arrives
const coverMime = name => name.endsWith(".png") ? "png" : name.endsWith(".webp") ? "webp" : "jpeg";
function showCover(key) {
  const uri = S.covers[key];
  if (!uri) return;
  for (const el of document.querySelectorAll(`.cv[data-cv="${CSS.escape(key)}"]`)) {
    if (el.querySelector("img")?.getAttribute("src") === uri) continue;
    const img = document.createElement("img"); img.alt = ""; img.loading = "lazy"; img.src = uri;
    el.replaceChildren(img);
  }
}
async function loadCovers(state) {
  if (coversBusy) return;
  coversBusy = true;
  try {
    const picked = state.covers?.data || {}, files = state.files?.data || {};
    const links = {};
    for (const [k, c] of Object.entries(picked)) if (typeof c?.url === "string" && c.url.startsWith("https://")) { S.covers[k] = links[k] = c.url; showCover(k); }
    idb.set("coverlinks", links);
    const cache = (await idb.get("covers")) || {}, todo = [];
    for (const [name, f] of Object.entries(files)) {
      if (!name.startsWith("cover-") || typeof f?.key !== "string" || !/\.(jpe?g|png|webp)$/.test(name)) continue;
      if (cache[name]?.t === f.t) { S.covers[f.key] = cache[name].uri; showCover(f.key); }
      else todo.push([name, f]);
    }
    let got = 0;
    const lane = async () => {
      for (let job; (job = todo.shift());) {
        const [name, f] = job;
        try {
          const r = await authed({ action: "file_get", name });
          if (typeof r?.data !== "string") continue;
          cache[name] = { t: f.t, key: f.key, uri: `data:image/${coverMime(name)};base64,${r.data}` };
        } catch { continue; }
        S.covers[f.key] = cache[name].uri; showCover(f.key);
        if (++got % 8 === 0) await idb.set("covers", cache);   // a closed app keeps what already arrived
      }
    };
    await Promise.all(Array.from({ length: COVER_LANES }, lane));
    if (got || !coversSaved) { await idb.set("covers", cache); coversSaved = 1; }
  } finally { coversBusy = false; }
}
async function cachedCovers() {
  const cache = (await idb.get("covers")) || {}, links = (await idb.get("coverlinks")) || {};
  for (const c of Object.values(cache)) if (typeof c?.key === "string" && typeof c?.uri === "string" && c.uri.startsWith("data:image/")) S.covers[c.key] = c.uri;
  for (const [k, u] of Object.entries(links)) if (typeof u === "string" && u.startsWith("https://")) S.covers[k] = u;
}

/* ---------- screens ---------- */
const VIEWS = [["playing", "Playing"], ["backlog", "Backlog"], ["wishlist", "Wishlist"], ["completed", "Completed"], ["all", "All games"], ["books", "Books"]];
const OPT = (tab, header, fallback) => { const o = S.lib.meta.options?.v?.[tab]?.[header]; return Array.isArray(o) && o.length ? o : fallback; };
function paintSync() {
  const b = $("#syncBtn"), txt = { busy: "Syncing…", ok: S.lib.pending ? "Saving…" : "Synced", offline: S.lib.pending ? "Offline · saved on this phone" : "Offline", error: "Sync problem", nokey: "Waiting for your PC", idle: "" }[S.status] ?? "";
  b.className = "sync " + ({ ok: "ok", offline: "err", error: "err" }[S.status] || "busy");
  $("#syncText").textContent = txt;
  b.title = S.error || "";
  const note = $("#syncNote"), drive = S.status === "error" && NO_DRIVE.test(S.error);
  note.hidden = !(S.status === "error" && S.error);
  note.textContent = drive ? "Your connection script isn't allowed to use your Google Drive yet, and your library syncs through it. One time, on your PC: open the script at script.google.com, pick doGet at the top, click Run, then Review permissions → your account → Advanced → Go to the script → Allow." : S.error ? "Couldn't sync: " + S.error : "";
}
const NO_DRIVE = /DriveApp\.|auth\/drive/;     // Google's answer, in your Google language, when the script may not use your Drive
function render() {
  const m = $("#main");
  if (!S.conf?.url) return paintJoin(m, "link");
  if (!S.conf.key) return paintJoin(m, "code");
  const isBooks = S.view === "books";
  let items = isBooks ? live("books") : live("games");
  const st = g => g.status || (isBooks ? "To read" : "Library");
  if (!isBooks) items = items.filter(g => ({ playing: st(g) === "Playing", backlog: ["Library", "Paused"].includes(st(g)) && g.priority, wishlist: st(g) === "Wishlist", completed: st(g) === "Completed", all: true }[S.view]));
  if (S.q) items = items.filter(g => (g.game || g.book || "").toLowerCase().includes(S.q.toLowerCase()));
  if (S.view === "completed") items.sort((a, b) => String(b.completed || "").localeCompare(String(a.completed || "")));
  m.innerHTML = `<nav class="views">${VIEWS.map(([k, l]) => `<button type="button" data-view="${k}" class="${k === S.view ? "on" : ""}">${l}</button>`).join("")}</nav>
    <input id="q" type="search" placeholder="Search" value="${esc(S.q)}" autocomplete="off">
    ${S.status === "nokey" ? `<p class="note">${esc(S.error)}</p>` : ""}
    <ul class="list">${items.slice(0, 400).map(g => {
      const name = g.game || g.book || "", cover = S.covers[norm(name)];
      return `<li><button type="button" data-open="${esc(g.u)}"><span class="cv" data-cv="${esc(norm(name))}">${cover ? `<img alt="" loading="lazy" src="${esc(cover)}">` : `<i>${esc(name.slice(0, 18))}</i>`}</span>
        <span class="tx"><b>${esc(name)}</b><small>${esc(isBooks ? [g.author, st(g)].filter(Boolean).join(" · ") : [g.platform, st(g), g.hours ? `${g.hours} h` : ""].filter(Boolean).join(" · "))}</small></span></button></li>`;
    }).join("") || `<li class="empty">${Object.keys(S.lib.rows).length ? "Nothing here." : !S.conf?.seal ? "Waiting for your PC to send the key. Open Masterlog on your PC: it takes a few seconds once it's open." : "Your library arrives in a moment…"}</li>`}</ul>`;
  const q = $("#q");
  q.addEventListener("input", () => { S.q = q.value; const pos = q.selectionStart; render(); const n = $("#q"); n.focus(); n.setSelectionRange(pos, pos); });
}
function paintJoin(m, step) {
  m.innerHTML = step === "link" ? `<section class="join"><h1>Masterlog on your phone</h1>
      <p>On your PC: Masterlog → Settings → Sync &amp; security → <b>Add your phone</b>, then scan the code with your camera.</p>
      <p class="fine">Or paste the connection link here:</p>
      <form id="linkForm"><input id="link" type="url" placeholder="https://script.google.com/macros/s/…/exec" autocomplete="off"><button>Continue</button></form>
      <p class="err" id="err" role="alert"></p></section>`
    : `<section class="join"><h1>Enter a code</h1>
      ${standalone() || !/iPhone|iPad/.test(navigator.userAgent) ? "" : `<p class="tip">First add Masterlog to your Home Screen: tap <b>Share</b> → <b>Add to Home Screen</b>, then open it from there.</p>`}
      <p>Type the 6-digit code from your authenticator app (or a recovery code).</p>
      <form id="codeForm"><input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12" placeholder="123 456"><button>Connect</button></form>
      <p class="err" id="err" role="alert"></p></section>`;
  $("#linkForm")?.addEventListener("submit", async e => {
    e.preventDefault();
    const url = $("#link").value.trim();
    if (!validLink(url)) { $("#err").textContent = "That isn't a Masterlog connection link."; return; }
    S.conf = { ...(S.conf || {}), url }; await saveConf(); render();
  });
  $("#codeForm")?.addEventListener("submit", async e => {
    e.preventDefault();
    const btn = e.target.querySelector("button"); btn.disabled = true;
    try { await join($("#code").value.replace(/\s/g, "")); }
    catch (err) { $("#err").textContent = err.code === "need_totp" ? "Turn on authenticator codes in Masterlog on your PC first." : err.message; }
    btn.disabled = false;
  });
}
async function join(code) {
  if (!window.crypto?.subtle || !("CompressionStream" in window)) throw new Error("This browser is too old for Masterlog (it needs iOS 17 or newer).");
  const kp = await crypto.subtle.generateKey({ name: "X25519" }, true, ["deriveBits"]).catch(() => { throw new Error("This browser can't do the encryption Masterlog needs (iOS 17 or newer)."); });
  const pub = b64(await crypto.subtle.exportKey("raw", kp.publicKey));
  const locked = await lockPriv(kp.privateKey);        // before pairing, so a failure here can't leave a stray device
  await idb.set("probe", { lock: locked.lock, box: locked.privBox }).catch(() => {});
  const back = await idb.get("probe").catch(() => null);
  if (!(back?.lock instanceof CryptoKey) || back?.box?.ct !== locked.privBox.ct)
    throw new Error("This browser won't keep Masterlog's pairing, so it would ask for a code every time. Open it in Safari (not a Private tab) or from its Home Screen icon.");
  await idb.set("probe", null);
  const name = /iPhone/.test(navigator.userAgent) ? "iPhone" : /iPad/.test(navigator.userAgent) ? "iPad" : /Android/.test(navigator.userAgent) ? "Android phone" : "Browser";
  const out = await call({ action: "pair", name, kind: "phone", pub, code });
  if (out.need_code) throw new Error("Type the code first.");
  if (!out.key) throw new Error(out.error || "That didn't work.");
  const device = [...crypto.getRandomValues(new Uint8Array(8))].map(b => b.toString(16).padStart(2, "0")).join("");
  S.conf = { url: S.conf.url, key: out.key, device, name, pub, seal: null, ...locked };
  await saveConf();
  history.replaceState(null, "", location.pathname);
  render(); cycle(false);
  waitForKey();
}
function waitForKey() {      // your PC sends the encryption key at its next sync (seconds when Settings is open there)
  const t = setInterval(() => { if (S.conf?.seal || !S.conf?.key) return clearInterval(t); cycle(false); }, 10000);
}
function standalone() { return matchMedia("(display-mode: standalone)").matches || navigator.standalone === true; }

function openItem(uid) {
  const r = S.lib.rows[uid];
  if (!r) return;
  const f = r.f, books = r.tab === "books", d = $("#sheet");
  const statuses = OPT(r.tab, "Status", books ? ["To read", "Reading", "Read", "Dropped"] : ["Library", "Wishlist", "Playing", "Paused", "Completed", "Dropped"]);
  const prios = ["", ...OPT(r.tab, "Priority", ["Low", "Medium", "High", "Extreme"])];
  const runs = books ? [] : live("plays").filter(p => p.game === f.game);
  const sel = (n, list, v) => `<select name="${n}">${list.map(x => `<option value="${esc(x)}"${x === (v || "") ? " selected" : ""}>${esc(x || "No priority")}</option>`).join("")}</select>`;
  $("#sheetBody").innerHTML = `<form id="editForm" method="dialog" data-uid="${esc(uid)}">
    <h2 id="sheetTitle" tabindex="-1" autofocus>${esc(f.game || f.book)}</h2>
    <p class="fine">${esc(books ? [f.author, f.series && `${f.series}${f.number ? ` #${f.number}` : ""}`].filter(Boolean).join(" · ") : [f.platform, f.genre, f.developer].filter(Boolean).join(" · "))}</p>
    <label>Status ${sel("status", statuses.includes(f.status) ? statuses : [f.status || statuses[0], ...statuses], f.status || statuses[0])}</label>
    <label>Priority ${sel("priority", prios, f.priority)}</label>
    ${books ? "" : `<div class="two"><label>Hours <input name="hours" inputmode="decimal" value="${esc(f.hours)}"></label><label>Score <input name="score" inputmode="decimal" value="${esc(f.score)}"></label></div>
      <label class="check"><input type="checkbox" name="100% plat" ${f["100% plat"] === "TRUE" ? "checked" : ""}> 100% / Platinum</label>
      <div class="playclock" id="playClock">${clockHTML(uid)}</div>`}
    ${f.completed ? `<p class="fine">Completed ${esc(f.completed)}</p>` : ""}
    ${runs.length ? `<p class="fine">Replays: ${runs.map(p => esc([p.platform, p["run status"] || (p.finished === "TRUE" ? "Finished" : "Playing")].filter(Boolean).join(" "))).join(", ")}</p>` : ""}
    <label>Notes <textarea name="notes" rows="3">${esc(f.notes)}</textarea></label>
    <div class="row"><button value="cancel" class="ghost">Close</button><button value="save" class="primary">Save</button></div></form>`;
  d.showModal();
  $("#sheetTitle").focus({ preventScroll: true });   // not the Status list: on iPhone a focused list opens its picker
  $("#editForm").addEventListener("submit", e => {
    if (e.submitter?.value !== "save") return;
    const fd = new FormData(e.target), ch = {};
    for (const k of ["status", "priority", "notes", ...(books ? [] : ["hours", "score"])]) ch[k] = String(fd.get(k) ?? "").trim();
    if (!books) ch["100% plat"] = fd.get("100% plat") ? "TRUE" : "FALSE";
    for (const k of ["hours", "score"]) if (ch[k] && !/^\d+([.,]\d+)?$/.test(ch[k])) delete ch[k];
    edit(uid, ch);
  });
}

/* the play clock: for a console Masterlog can't see (your PS2), start it when you play and stop it when you're done;
   the time is added to the game's hours. It lives on this phone, so it keeps running with the app closed. */
const clockGet = () => { try { return JSON.parse(localStorage.getItem("ml_clock") || "null"); } catch { return null; } };
function clockHTML(uid) {
  const c = clockGet();
  if (c?.uid === uid) return `<button type="button" class="primary" data-clock="stop">Stop the clock (${Math.max(1, Math.round((Date.now() - c.since) / 60000))} min)</button>`;
  return `<button type="button" class="ghost" data-clock="start" ${c ? "disabled" : ""}>Playing it now</button><small>${c ? `The clock is running for ${esc(S.lib.rows[c.uid]?.f.game || "another game")}.` : "Start it when you play on a console; the time is added to Hours."}</small>`;
}
function clockClick(uid, act) {
  if (act === "start") localStorage.setItem("ml_clock", JSON.stringify({ uid, since: Date.now() }));
  else {
    const c = clockGet(), r = c && S.lib.rows[c.uid];
    localStorage.removeItem("ml_clock");
    if (r) {
      const add = (Date.now() - c.since) / 36e5, had = parseFloat(String(r.f.hours || "0").replace(",", ".")) || 0;
      const hours = String(Math.round((had + add) * 10) / 10);
      const inp = $("#editForm [name=hours]"); if (inp) inp.value = hours;
      edit(c.uid, { hours });
    }
  }
  const box = $("#playClock"); if (box) box.innerHTML = clockHTML(uid);
}

document.addEventListener("click", e => {
  const k = e.target.closest("[data-clock]"); if (k && $("#playClock")) { const uid = $("#editForm")?.dataset.uid; if (uid) clockClick(uid, k.dataset.clock); return; }
  const v = e.target.closest("[data-view]"); if (v) { S.view = v.dataset.view; render(); scrollTo(0, 0); }
  const o = e.target.closest("[data-open]"); if (o) openItem(o.dataset.open);
  if (e.target.closest("#syncBtn")) cycle(false);
});
document.addEventListener("visibilitychange", () => { if (document.hidden) { if (S.lib.pending) cycle(true); } else cycle(false); });
addEventListener("online", () => cycle(false));

(async function start() {
  S.conf = await loadConf();
  navigator.storage?.persist?.().catch(() => {});      // ask the phone not to clear Masterlog's storage when space runs low
  S.lib = (await idb.get("lib")) || S.lib;
  const m = /[#&]c=([\w-]+)/.exec(location.hash);
  if (m && !S.conf?.key) {
    let url = "";
    try { url = atob(m[1].replace(/-/g, "+").replace(/_/g, "/")); } catch {}
    if (validLink(url)) { S.conf = { ...(S.conf || {}), url }; await saveConf(); }
  }
  await cachedCovers();
  render(); paintSync();
  if (S.conf?.key) { cycle(false); if (!S.conf.seal) waitForKey(); }
  setInterval(() => { if (!document.hidden) cycle(false); }, 120000);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
