/* Masterlog front end: reruns (the Playthroughs tab). A rerun is a game you've played before and are going to play
   again: Vanilla, Modded, or an Expansion run for new DLC or a big update. Planned reruns sit in your backlog like any
   game, with a priority; a rerun you're playing shows in Continue playing. Loaded after part 5; same global scope. */
"use strict";

const RUN_KINDS = ["Vanilla", "Modded", "Expansion"];
const RUN_KIND = {
  Vanilla: { c: "#8FD3FF", for: "", hint: "" },
  Modded: { c: "#B197FC", for: "Mod list", hint: "e.g. Lorerim, or the mods you'll use" },
  Expansion: { c: "#FFC94D", for: "For", hint: "the DLC or update, e.g. Shadow of the Erdtree" },
};
const RUN_LIVE = new Set(["Planned", "Playing", "Paused"]);
const RUN_STATE_LABEL = { Planned: "Lined up", Playing: "Playing", Paused: "Paused", Finished: "Finished", Dropped: "Dropped" };

function runsOfGame(g) {
  const k = rankKey(g.name);
  return state.plays.filter(p => p.game === g.name || rankKey(p.game) === k);
}
/* a game counts as modded when you've logged a Modded run (or the old Modded switch was on for it) */
const playedModded = g => !!g?.modded || runsOfGame(g).some(r => r.kind === "Modded");
function runNumber(p) {
  if (p.run) return p.run;
  const g = state.games.find(x => x.name === p.game);
  return state.plays.filter(x => x.game === p.game).indexOf(p) + 1 + (g && g.status === "Completed" ? 1 : 0);
}
function runBase(p) { return state.games.find(g => g.name === p.game) || state.games.find(g => rankKey(g.name) === rankKey(p.game)); }

/* every rerun that's lined up or being played, as a card of its own: same game, its own status and priority */
let rerunCache = { k: "", items: [] };
function rerunItems() {
  const k = state.games.length + "|" + state.plays.map(p => `${p.row}:${p.state}:${p.priority}:${p.kind}`).join(",");
  if (k === rerunCache.k) return rerunCache.items;
  const items = [];
  for (const p of state.plays) {
    if (!RUN_LIVE.has(p.state)) continue;
    const base = runBase(p);
    if (!base) continue;
    items.push({ ...base, id: 700000 + p.row, virtual: true, rerun: p, status: p.state === "Planned" ? "Library" : p.state,
      priority: p.priority || base.priority || "Medium", platform: p.platform || base.platform, play_on: p.play_on || base.play_on,
      type: "", second_chance: false, upgrade: "", migrate_to: "" });
  }
  rerunCache = { k, items };
  return items;
}
/* the New Game+ emblem on a rerun's cover: light purple, "+3x" for a third run */
function runTag(p) {
  const n = runNumber(p);
  return `<span class="ngplus" title="New Game+ · run ${n} · ${esc(p.kind)}${p.run_for ? `: ${esc(p.run_for)}` : ""}" aria-label="Run ${n}">
    <svg viewBox="0 0 64 56" aria-hidden="true"><path class="ngs" d="M10 2h44l8 14v24l-8 14H10L2 40V16z"/><path class="ngi" d="M12.5 6h39l6 10.5v23L51.5 50h-39l-6-10.5v-23z"/></svg>
    <b>+${n}x</b><i>NEW GAME</i></span>`;
}
function runSubline(p) {
  return [`${p.kind}${p.run_for ? `: ${p.run_for}` : ""}`, RUN_STATE_LABEL[p.state] || p.state].join("  ·  ");
}

/* ---------- the Runs section in the game panel ---------- */
function runsSectionHTML(g) {
  const runs = runsOfGame(g);
  const first = g.status === "Completed" || g.completed
    ? `<li class="run first"><span class="rnum">Run 1</span><div class="rbody"><b>First playthrough</b><small>${esc(plat(g.platform).label)}${g.completed ? ` · finished ${fmtDate(g.completed)}` : ""}</small></div><span class="rstate st-Finished">Finished</span></li>` : "";
  const upd = state.updated[g.name];
  const hasExp = runs.some(p => p.kind === "Expansion" && RUN_LIVE.has(p.state));
  const nudge = state.canEdit && upd?.major && g.status === "Completed" && !hasExp
    ? `<div class="runnudge"><span>New since you finished it: <b>${esc(upd.title || "a big update")}</b></span><button type="button" class="ghost small" data-runnew="Expansion" data-runfor="${esc(upd.title || "")}">Line up an Expansion run</button></div>` : "";
  const row = p => {
    const k = RUN_KIND[p.kind] || RUN_KIND.Vanilla;
    const acts = !state.canEdit ? "" : ({
      Planned: [["Playing", "Start"], ["edit", "Edit"], ["remove", "Remove"]],
      Playing: [["Paused", "Pause"], ["Finished", "Finished"], ["Dropped", "Drop"], ["edit", "Edit"]],
      Paused: [["Playing", "Resume"], ["Finished", "Finished"], ["Dropped", "Drop"], ["edit", "Edit"]],
      Finished: [["edit", "Edit"]], Dropped: [["Planned", "Line up again"], ["edit", "Edit"]],
    }[p.state] || []).map(([a, l]) => `<button type="button" class="ghost small" data-runact="${a}" data-runrow="${p.row}">${l}</button>`).join("");
    const where = [p.platform ? plat(p.platform).label : "", p.play_on && !CONSOLES.has(p.platform) ? `on ${p.play_on}` : ""].filter(Boolean).join(" ");
    const when = p.finished_on ? `finished ${fmtDate(p.finished_on)}` : p.state === "Finished" ? "finished, date unknown" : "";
    return `<li class="run" style="--rk:${k.c}" data-runrow="${p.row}">
      <span class="rnum">Run ${runNumber(p)}</span>
      <div class="rbody"><b><span class="rkind">${esc(p.kind)}</span>${p.run_for ? ` ${esc(p.run_for)}` : ""}</b>
        <small>${[where, p.hours ? `${p.hours} h` : "", when, p.dlc && p.kind !== "Expansion" ? "with DLC" : "", p.platinum ? "100%" : "", p.state === "Planned" && p.priority ? `${p.priority} priority` : ""].filter(Boolean).map(esc).join(" · ")}</small>
        ${p.notes ? `<small class="rnote">${esc(p.notes)}</small>` : ""}
        ${acts ? `<div class="racts">${acts}</div>` : ""}</div>
      <span class="rstate st-${esc(p.state)}">${esc(RUN_STATE_LABEL[p.state] || p.state)}</span></li>`;
  };
  return `<section class="runsec" id="runSec"><div class="runhead"><h3>Runs</h3><span class="count">${runs.length + (first ? 1 : 0)}</span>
      ${state.canEdit ? `<span class="spacer"></span><button type="button" class="primary small" data-runnew="Vanilla">↻ Line up a rerun</button>${g.status === "Completed" ? `<button type="button" class="ghost small" data-runlog>Log a past run</button>` : ""}` : ""}</div>
    ${nudge}
    ${first || runs.length ? `<ol class="runlist">${first}${runs.map(row).join("")}</ol>` : `<p class="muted">No reruns yet. Line one up and it joins your backlog.</p>`}
    <div id="runForm"></div></section>`;
}

/* the form: line up a rerun, log one you already played, or edit one */
function runFormHTML(g, mode, p = {}) {
  const kind = p.kind || "Vanilla";
  const plats = opts("games", "platform");
  const prio = opts("plays", "priority").length ? opts("plays", "priority") : ["Extreme", "High", "Medium", "Low"];
  const title = mode === "edit" ? `Edit run ${runNumber(p)}` : mode === "log" ? "Log a run you've played" : mode === "finish" ? `Finished run ${runNumber(p)}` : "Line up a rerun";
  const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  // when you finished it: today by default, any day you pick, or long ago without a date
  const dated = mode === "log" || mode === "finish" || (mode === "edit" && p.state === "Finished");
  const unknown = mode === "edit" && p.state === "Finished" && !p.finished_on;
  const dateHTML = dated ? `<label>Finished on<input name="finished_on" type="date" max="${today}" value="${esc(p.finished_on || (unknown ? "" : today))}" ${unknown ? "disabled" : ""}></label>
      <label class="check rlong"><input type="checkbox" name="date_unknown" ${unknown ? "checked" : ""}>Long ago, I don't know the date</label>` : "";
  if (mode === "finish") return `<form class="editform runform" id="runFormEl" data-mode="finish" data-row="${p.row}">
    <h4>${title}</h4><div class="fields">${dateHTML}<label>Hours<input name="hours" type="number" step="0.1" min="0" value="${p.hours ?? ""}"></label></div>
    <div class="row"><span class="spacer"></span><button type="button" class="ghost" data-runcancel>Cancel</button><button class="primary" type="submit">Mark finished</button></div></form>`;
  return `<form class="editform runform" id="runFormEl" data-mode="${mode}" data-row="${p.row || ""}">
    <h4>${title}</h4>
    <div class="rkinds" role="radiogroup" aria-label="Kind of run">${RUN_KINDS.map(k => `<label class="rk" style="--rk:${RUN_KIND[k].c}"><input type="radio" name="kind" value="${k}" ${k === kind ? "checked" : ""}><span>${k}</span></label>`).join("")}</div>
    <div class="fields">
      <label class="wide rfor" ${kind === "Vanilla" ? "hidden" : ""}><span class="rforlabel">${RUN_KIND[kind].for || "For"}</span><input name="run_for" type="text" value="${esc(p.run_for || "")}" placeholder="${esc(RUN_KIND[kind].hint)}"></label>
      ${mode !== "log" ? `<label>Priority<select name="priority">${prio.map(o => `<option ${o === (p.priority || g.priority || "High") ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>` : ""}
      <label>Platform<select name="platform">${plats.map(o => `<option ${o === (p.platform || g.platform) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>
      <label>Play on<select name="play_on"><option value=""></option>${["PC", "Steam Deck"].map(o => `<option ${o === (p.play_on || "") ? "selected" : ""}>${o}</option>`).join("")}</select></label>
      ${mode !== "plan" ? `<label>Hours<input name="hours" type="number" step="0.1" min="0" value="${p.hours ?? ""}"></label>` : ""}
      ${dateHTML}
      <label class="wide">Notes<input name="notes" type="text" value="${esc(p.notes || "")}"></label>
    </div>
    <div class="checks"><label class="check"><input type="checkbox" name="dlc" ${p.dlc || kind === "Expansion" ? "checked" : ""}>With DLC</label><label class="check"><input type="checkbox" name="platinum" ${p.platinum ? "checked" : ""}>Going for 100%</label></div>
    <div class="row"><span class="spacer"></span><button type="button" class="ghost" data-runcancel>Cancel</button><button class="primary" type="submit">${mode === "edit" ? "Save" : mode === "log" ? "Add run" : "Line it up"}</button></div></form>`;
}
function openRunForm(mode, preset = {}) {
  const g = panelGame();
  const box = $("#runForm");
  if (!g || !box) return;
  box.innerHTML = runFormHTML(g, mode, preset);
  box.scrollIntoView({ block: "nearest", behavior: "smooth" });
  box.querySelector("input[name=run_for]:not([hidden])")?.focus();
}
function panelGame() {
  const it = panelItem && findItem("game", panelItem.id);
  return it ? (it.virtual ? state.games.find(x => x.row === it.row) || it : it) : null;
}
function runDateToggle(form) {
  if (form.finished_on) form.finished_on.disabled = !!form.date_unknown?.checked;
}
function runKindChanged(form) {
  const k = form.kind.value, box = form.querySelector(".rfor");
  box.hidden = k === "Vanilla";
  box.querySelector(".rforlabel").textContent = RUN_KIND[k].for || "For";
  form.run_for.placeholder = RUN_KIND[k].hint;
  if (k === "Expansion") form.dlc.checked = true;
}
function runDate(form) {
  if (!form.finished_on) return null;
  if (form.date_unknown?.checked) return "unknown date";
  return form.finished_on.value || null;
}
function runSaved(res, dated) {
  if (dated && (res?.skipped || []).some(h => /finished on/i.test(h)))
    toast("Saved, but the sheet kept its own date: the date you pick needs the newer sheet connection. Fix the connection script (Settings → Sheet & sources) and edit the run again.", "err");
}
async function submitRunForm(form) {
  const g = panelGame();
  if (!g) return;
  const mode = form.dataset.mode;
  if (mode === "finish") {
    const p = state.plays.find(x => x.row === +form.dataset.row);
    if (!p) return;
    const changes = { state: "Finished", finished: true }, d = runDate(form);
    if (d) changes.finished_on = d;
    if (form.hours.value !== "") changes.hours = +form.hours.value;
    const r = await Promise.resolve(api?.edit("plays", p.row, p.game, changes, d ? ["finished_on"] : null)).catch(e => ({ error: String(e) }));
    if (!r || r.error) return toast(runError(r?.error), "err");
    runSaved(r, !!d);
    Object.assign(p, changes, { finished_on: d && d !== "unknown date" ? d : null });
    try { FX.play.notify(); } catch {}
    toast(`${p.game}: run ${runNumber(p)} finished.`, "party");
    $("#runForm").innerHTML = ""; rerunCache.k = "";
    const box = $("#runSec"); if (box) box.outerHTML = runsSectionHTML(g);
    render(); sync(true);
    return;
  }
  const kind = form.kind.value;
  const v = { kind, platform: form.platform.value, play_on: form.play_on.value || "", run_for: kind === "Vanilla" ? "" : form.run_for.value.trim(),
    modded: kind === "Modded", dlc: form.dlc.checked, platinum: form.platinum.checked, notes: form.notes.value.trim() };
  if (form.priority) v.priority = form.priority.value;
  if (form.hours && form.hours.value !== "") v.hours = +form.hours.value;
  const d = runDate(form);
  if (d) v.finished_on = d;
  const force = d ? ["finished_on"] : null;
  let res;
  if (mode === "edit") {
    const p = state.plays.find(x => x.row === +form.dataset.row);
    if (!p) return;
    res = await Promise.resolve(api?.edit("plays", p.row, p.game, v, force)).catch(e => ({ error: String(e) }));
    if (!res?.error) Object.assign(p, v);
  } else {
    Object.assign(v, { game: g.name, state: mode === "log" ? "Finished" : "Planned", finished: mode === "log" });
    res = await Promise.resolve(api?.add("plays", v, force)).catch(e => ({ error: String(e) }));
  }
  if (!res || res.error) return toast(runError(res?.error), "err");
  runSaved(res, !!d);
  try { FX.play.save(); } catch {}
  toast(mode === "plan" ? `${g.name}: ${kind} rerun lined up. It's in your backlog now.` : mode === "log" ? "Run added." : "Run saved.", "ok");
  $("#runForm").innerHTML = "";
  sync(true);
}
function runError(e) {
  e = String(e || "no connection");
  return /no column for (kind|state|priority|run for)/i.test(e)
    ? "Your Playthroughs tab needs the columns Run type, Run status, Priority and Run for (at the end). Add them and sync again."
    : `Couldn't save the run: ${e}`;
}
async function runAction(row, act) {
  const p = state.plays.find(x => x.row === +row);
  if (!p) return;
  if (act === "edit") return openRunForm("edit", p);
  if (act === "Finished") {
    // pick the day you finished it (today unless you say otherwise)
    const base = runBase(p);
    if (!$("#runSec") || panelGame()?.name !== base?.name) { if (!base) return; openPanel("game", base.id); setTimeout(() => openRunForm("finish", p), 450); return; }
    return openRunForm("finish", p);
  }
  if (act === "remove") {
    const r = await Promise.resolve(api?.delete_item("plays", p.row, p.game)).catch(e => ({ error: String(e) }));
    if (!r || r.error) return toast(r?.error || "Couldn't remove it.", "err");
    toast(`Run ${runNumber(p)} removed.`, "", { label: "Undo", run: () => api?.undo_delete(r.undo).then(() => sync(true)) });
    return sync(true);
  }
  const changes = { state: act };
  if (act === "Finished") changes.finished = true;
  const r = await Promise.resolve(api?.edit("plays", p.row, p.game, changes)).catch(e => ({ error: String(e) }));
  if (!r || r.error) return toast(runError(r?.error), "err");
  Object.assign(p, changes);
  rerunCache.k = "";
  try { act === "Finished" ? FX.play.notify() : FX.play.save(); } catch {}
  if (act === "Finished") toast(`${p.game}: run ${runNumber(p)} finished. The sheet stamps the date.`, "party");
  const box = $("#runSec");
  const g = panelGame();
  if (box && g) box.outerHTML = runsSectionHTML(g);
  render();
  sync(true);
}
