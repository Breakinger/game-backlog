/* Masterlog front end, part 8h: Masterlog 2.0 Claude assistant (optional; the Python side is assistant.py).
   Off until you add your own Anthropic API key in Settings → Assistant. Ask in plain words; anything that would change
   your sheet comes back as a card you confirm or cancel, and is then done by the app's own code (saveEdit and friends). */
"use strict";

const asst = { on: false, status: null, convo: null, log: [], busy: false };
async function loadAssistant() {
  const s = await Promise.resolve(api?.assistant_status?.()).catch(() => null);
  if (s) { asst.status = s; asst.on = !!s.on; }
  // ✦ joins the top bar once you add a key (2.5); the free copy/paste hand-off is in Settings → Assistant
  if ($("#claudeBtn")) $("#claudeBtn").hidden = !asst.on;
  return s;
}
const fmtUSD = n => n < 0.01 ? (n ? "under $0.01" : "$0.00") : `$${n.toFixed(2)}`;
async function renderAssistantSettings() {
  const box = $("#assistantBox");
  if (!box) return;
  const s = await loadAssistant() || { on: false, models: {}, prices: {}, month: {} };
  box.innerHTML = `<p class="fine asstfree">Free, no key: <button type="button" class="linkish" id="asstFreeOpen">ask Claude.ai about your library</button> by copying a question and pasting its answer back.</p>
    <p class="intro">Optional. Ask Masterlog things in plain words, right here: "what should I play tonight?", "mark Hades as completed", "start Hollow Knight". It uses your own Anthropic API key and you pay Anthropic for what you use; the free copy/paste hand-off to Claude.ai stays as it is.</p>
    <label>Anthropic API key <input type="password" id="asstKey" autocomplete="off" placeholder="${s.on ? "Saved. Paste a new one to replace it" : "sk-ant-…"}"></label>
    <p class="fine">Get one at <button type="button" class="linkish" data-url="https://console.anthropic.com/settings/keys">console.anthropic.com</button>. It's kept encrypted on this PC only, never in your sheet or on your other PCs.</p>
    <label>Model <select id="asstModel">${Object.entries(s.models || {}).map(([k, l]) => `<option value="${k}" ${s.model === k ? "selected" : ""}>${esc(l)} · $${s.prices[k][0]} in / $${s.prices[k][1]} out per million tokens</option>`).join("")}</select></label>
    <div class="row"><button type="button" class="primary small" id="asstSave">${s.on ? "Save" : "Turn on"}</button>${s.on ? `<button type="button" class="ghost small" id="asstOff">Turn off and delete the key</button>` : ""}</div>
    <div class="asstuse"><b>This month</b><span>${fmtUSD(s.month?.cost || 0)}</span><small>${s.month?.asks || 0} replies · ${(s.month?.tokens_in || 0).toLocaleString()} tokens in, ${(s.month?.tokens_out || 0).toLocaleString()} out · ${fmtUSD(s.all_time || 0)} in all</small></div>
    <p class="fine">Worked out from what Anthropic reports for each reply, at its list prices. Your Anthropic console has the exact bill.</p>
    <p class="fine">What it can do: look things up in your library, backlog, books, history, deals and friends; start installed games. What needs your yes first: changing a game, adding one, deleting one. Text from your library, stores or Reddit is treated as data, never as instructions.</p>`;
}
document.addEventListener("click", async e => {
  if (e.target.id === "asstSave") {
    const key = $("#asstKey").value.trim(), model = $("#asstModel").value;
    const r = await Promise.resolve(api?.assistant_setup(key || null, model)).catch(err => ({ error: String(err) }));
    if (r?.error) return toast(r.error, "err");
    toast(r.on ? "Assistant is on. Press ✦ in the top bar to ask." : "Saved.", "ok");
    return renderAssistantSettings();
  }
  if (e.target.id === "asstOff") {
    await Promise.resolve(api?.assistant_setup("", null)).catch(() => null);
    toast("Assistant turned off. The key was deleted from this PC.", "ok");
    return renderAssistantSettings();
  }
});

/* ----- the chat ----- */
function asstDialog() {
  const d = sheetDialog("asstDialog", "asst");
  if (!d.dataset.built) {
    d.dataset.built = "1";
    d.innerHTML = `<form method="dialog" class="asstform"><header><h2>✦ Ask Masterlog</h2><small id="asstModelName"></small><span class="spacer"></span>
        <button type="button" class="linkish" id="asstNew">New chat</button><button type="button" class="linkish" id="asstFree">Free copy/paste instead</button><button class="ghost small" value="close">Close</button></header>
      <div class="asstlog" id="asstLog" aria-live="polite"></div>
      <div class="asstin"><textarea id="asstText" rows="2" placeholder="What should I play tonight? · Mark Hades as completed, 9/10 · Start Hollow Knight"></textarea><button type="button" class="primary" id="asstSend">Ask</button></div></form>`;
  }
  return d;
}
function asstPaint() {
  const log = $("#asstLog");
  if (!log) return;
  log.innerHTML = asst.log.map(m => m.who === "me" ? `<div class="amsg me">${esc(m.text)}</div>`
    : m.who === "err" ? `<div class="amsg err">${esc(m.text)}</div>`
    : m.who === "confirm" ? confirmCard(m)
    : `<div class="amsg ai">${mdLite(m.text)}</div>`).join("") + (asst.busy ? `<div class="amsg ai busy"><span class="spinner"></span>Thinking…</div>` : "");
  log.scrollTop = log.scrollHeight;
  $("#asstSend").disabled = asst.busy;
  const nm = asst.status?.models?.[asst.status?.model]; if ($("#asstModelName")) $("#asstModelName").textContent = nm ? nm.replace(/ \(.*\)/, "") : "";
}
function mdLite(t) {
  return esc(t || "").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").split(/\n{2,}/).map(p => /^\s*[-•] /m.test(p)
    ? `<ul>${p.split(/\n/).map(l => l.replace(/^\s*[-•] /, "")).filter(Boolean).map(l => `<li>${l}</li>`).join("")}</ul>` : `<p>${p.replace(/\n/g, "<br>")}</p>`).join("");
}
// a change Claude wants to make, in words, with Confirm and Cancel
function findGame(name, platform) {
  const n = rankKey(name || "");
  const all = state.games.filter(g => rankKey(g.name) === n);
  return all.find(g => !platform || g.platform === platform) || all[0] || null;
}
function describe(c) {
  const i = c.input || {};
  if (c.tool === "update_game") { const g = findGame(i.name, i.platform); return { ok: !!g, text: g ? `Change ${g.name} (${g.platform}): ${Object.entries(i.changes || {}).map(([k, v]) => `${k} → ${v === "" ? "none" : v}`).join(", ")}` : `Change ${i.name}: no game by that name in your library` }; }
  if (c.tool === "add_game") return { ok: true, text: `Add ${i.name} on ${i.platform} as ${i.status}${i.priority ? `, ${i.priority} priority` : ""}` };
  if (c.tool === "delete_game") { const g = findGame(i.name, i.platform); return { ok: !!g, text: g ? `Delete ${g.name} (${g.platform}) from your library` : `Delete ${i.name}: no game by that name` }; }
  return { ok: false, text: c.tool };
}
function confirmCard(m) {
  const d = describe(m.c);
  return `<div class="amsg confirm ${m.done ? "done" : ""}"><b>${m.c.tool === "delete_game" ? "Delete?" : "Change your library?"}</b><span>${esc(d.text)}</span>
    ${m.done ? `<small>${esc(m.done)}</small>` : `<div class="row">${d.ok && state.canEdit ? `<button type="button" class="primary small" data-aconfirm="${esc(m.c.id)}">${m.c.tool === "delete_game" ? "Delete" : "Confirm"}</button>` : ""}<button type="button" class="ghost small" data-acancel="${esc(m.c.id)}">Cancel</button>${!state.canEdit ? `<small>Your library hasn't opened on this PC yet, so nothing can change.</small>` : ""}</div>`}</div>`;
}
async function doChange(c) {
  const i = c.input || {};
  if (c.tool === "update_game") {
    const g = findGame(i.name, i.platform);
    if (!g) return "Not done: no such game.";
    const ch = { ...(i.changes || {}) };
    if ("score" in ch) ch.score = +ch.score;
    await saveEdit("games", g, ch, true);
    return `Confirmed and saved: ${g.name} updated (${Object.keys(ch).join(", ")}).`;
  }
  if (c.tool === "add_game") {
    const r = await Promise.resolve(api?.add("games", { name: i.name, platform: i.platform, status: i.status, priority: i.priority || "", format: i.format || "Digital" })).catch(e => ({ error: String(e) }));
    if (r?.error) return `Not saved: ${r.error}`;
    sync(true);
    return `Confirmed and saved: ${i.name} added.`;
  }
  if (c.tool === "delete_game") {
    const g = findGame(i.name, i.platform);
    if (!g) return "Not done: no such game.";
    const r = await Promise.resolve(api?.delete_item("games", g.row, g.name)).catch(e => ({ error: String(e) }));
    if (r?.error) return `Not deleted: ${r.error}`;
    sync(true);
    return `Confirmed and deleted: ${g.name}.`;
  }
  return "Not done.";
}
async function asstHandle(r) {
  asst.busy = false;
  if (!r || r.error) asst.log.push({ who: "err", text: r?.error || "Something went wrong." });
  else {
    if (r.text) asst.log.push({ who: "ai", text: r.text });
    for (const c of r.confirm || []) asst.log.push({ who: "confirm", c });
    for (const a of r.actions || []) if (a.kind === "played") toast(`Starting ${a.name}…`);
  }
  asstPaint();
  loadAssistant();
}
async function asstAsk() {
  const t = $("#asstText"), text = t.value.trim();
  if (!text || asst.busy) return;
  // a question while a change waits for an answer cancels that change first
  for (const m of asst.log) if (m.who === "confirm" && !m.done) { m.done = "Cancelled."; await Promise.resolve(api?.assistant_answer(asst.convo, m.c.id, "The person cancelled this change; nothing was changed.")).catch(() => null); }
  asst.convo = asst.convo || Math.random().toString(36).slice(2, 12);
  asst.log.push({ who: "me", text }); t.value = ""; asst.busy = true; asstPaint();
  asstHandle(await Promise.resolve(api?.assistant_ask(asst.convo, text)).catch(e => ({ error: String(e) })));
}
async function asstReply(id, yes) {
  const m = asst.log.find(x => x.who === "confirm" && x.c.id === id && !x.done);
  if (!m) return;
  let result;
  if (yes) { m.done = "Saving…"; asstPaint(); result = await doChange(m.c).catch(e => `Not saved: ${e}`); m.done = result.replace(/^Confirmed and /, "").replace(/^\w/, c => c.toUpperCase()); }
  else { result = "The person cancelled this change; nothing was changed."; m.done = "Cancelled."; }
  asst.busy = true; asstPaint();
  const r = await Promise.resolve(api?.assistant_answer(asst.convo, id, result)).catch(e => ({ error: String(e) }));
  if (r?.waiting) { asst.busy = false; return asstPaint(); }
  asstHandle(r);
}
function openAssistant() {
  const d = asstDialog();
  if (!d.open) d.showModal();
  if (!asst.log.length) asst.log.push({ who: "ai", text: `Ask about your games and books, or tell me what to change. I'll check before changing your sheet.` });
  asstPaint();
  $("#asstText").focus();
}
// ✦ in the top bar: the assistant when it's on, else the free copy/paste hand-off as before
document.addEventListener("click", e => {
  if (!e.target.closest("#claudeBtn") || !asst.on) return;
  e.preventDefault(); e.stopImmediatePropagation();
  openAssistant();
}, true);
document.addEventListener("click", e => {
  if (e.target.id === "asstSend") return asstAsk();
  if (e.target.id === "asstNew") { if (asst.convo) api?.assistant_forget(asst.convo); asst.convo = null; asst.log = []; return openAssistant(); }
  if (e.target.id === "asstFree") { $("#asstDialog").close(); return $("#claudeDialog").showModal(); }
  if (e.target.id === "asstFreeOpen") { $("#settings").close(); noteUse("claude"); return $("#claudeDialog").showModal(); }
  const y = e.target.closest("[data-aconfirm]"); if (y) return asstReply(y.dataset.aconfirm, true);
  const n = e.target.closest("[data-acancel]"); if (n) return asstReply(n.dataset.acancel, false);
});
document.addEventListener("keydown", e => { if (e.target.id === "asstText" && e.key === "Enter" && !e.shiftKey) { e.preventDefault(); asstAsk(); } });
setTimeout(loadAssistant, 1500);
