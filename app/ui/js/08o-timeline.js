/* Masterlog front end, part 8o: Masterlog 2.2 Play timeline (History → Timeline).
   A calendar of the hours you played each day, and a bar for each game from the day you started it to the day you
   finished or dropped it. Hours come from emulator sessions Masterlog timed, hours your linked accounts added since
   the last check, and hours you type in Modify (for games no account tracks). Start dates fill in when a game goes to
   Playing or is first played, and can be set in Modify. */
"use strict";

const tl = { year: new Date().getFullYear(), day: null };
const isoDay = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const DAY_FMT = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
const TL_MONTHS = Array.from({ length: 12 }, (_, m) => new Intl.DateTimeFormat(undefined, { month: "short" }).format(new Date(2026, m, 1)));
function loadTimeline() {
  if (Date.now() - playLog.t > 60e3) loadPlayLog(true).then(() => { if (state.view === "timeline") bgRender(); });
}
function dayTotals(year) {
  const days = new Map();
  for (const [day, game, mins] of playLog.list) {
    if (!day.startsWith(String(year))) continue;
    const d = days.get(day) || { mins: 0, games: new Map() };
    d.mins += +mins || 0;
    d.games.set(game, (d.games.get(game) || 0) + (+mins || 0));
    days.set(day, d);
  }
  return days;
}
function tlStreak(days) {
  let best = 0, run = 0, prev = null;
  for (const k of [...days.keys()].sort()) {
    const t = parseDate(k).getTime();
    run = prev && Math.round((t - prev) / 86400000) === 1 ? run + 1 : 1;
    best = Math.max(best, run); prev = t;
  }
  return best;
}
const tlCover = g => { const c = g && covers.get(coverKey(g)); return c ? `<img alt="" src="${c}">` : g ? `<div class="art" data-kind="game" data-id="${g.id}"></div>` : `<span>?</span>`; };
const tlGame = name => state.games.find(g => g.name === name);
function calendarHTML(year, days) {
  const first = new Date(year, 0, 1, 12), start = new Date(first);
  start.setDate(first.getDate() - ((first.getDay() + 6) % 7));     // the Monday on or before 1 January
  const cells = [], months = [], today = isoDay(new Date());
  let col = 0;
  for (let d = new Date(start), i = 0; d.getFullYear() <= year && i < 54 * 7; d.setDate(d.getDate() + 1), i++) {
    col = Math.floor(i / 7);
    const k = isoDay(d), inYear = d.getFullYear() === year, v = days.get(k);
    if (inYear && d.getDate() === 1) months.push(`<span style="grid-column:${col + 1}">${TL_MONTHS[d.getMonth()]}</span>`);
    const lvl = !v ? 0 : v.mins < 60 ? 1 : v.mins < 120 ? 2 : v.mins < 240 ? 3 : 4;
    const tip = inYear ? `${DAY_FMT.format(d)}: ${v ? `${fmtMins(v.mins)} · ${[...v.games.keys()].slice(0, 3).join(", ")}` : "nothing played"}` : "";
    cells.push(inYear ? `<button type="button" class="tlday l${lvl}${k === today ? " today" : ""}${k === tl.day ? " sel" : ""}" data-tlday="${k}" title="${esc(tip)}" aria-label="${esc(tip)}"></button>` : `<i class="tlday out"></i>`);
  }
  const weeks = col + 1;
  return `<div class="tlcal" style="--weeks:${weeks}"><div class="tlcalin">
      <div class="tlmonths">${months.join("")}</div>
      <div class="tlwk" aria-hidden="true"><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span><span></span></div>
      <div class="tlgrid">${cells.join("")}</div></div>
    <div class="tllegend"><span>Less</span>${[0, 1, 2, 3, 4].map(l => `<i class="tlday l${l}"></i>`).join("")}<span>More</span></div></div>`;
}
function dayDetailHTML(days) {
  if (!tl.day) return "";
  const d = days.get(tl.day), list = playLog.list.filter(e => e[0] === tl.day);
  const via = v => v === "Accounts" ? "from your accounts" : v === "You" ? "hours you added" : v ? `in ${v}` : "";
  return `<div class="tldaybox"><h3>${esc(DAY_FMT.format(parseDate(tl.day)))}${d ? `<small>${fmtMins(d.mins)}</small>` : ""}</h3>${d ? `<ul>${list.map(e => `<li><span class="tlthumb">${tlCover(tlGame(e[1]))}</span><button type="button" class="linkish" data-tlgame="${esc(e[1])}">${esc(e[1])}</button><b>${fmtMins(e[2])}</b><small>${esc(via(e[3]))}</small></li>`).join("")}</ul>` : `<p class="fine">Nothing played that day.</p>`}</div>`;
}
/* one bar per game: started → finished, dropped, or today while you're still on it */
function ganttHTML(year) {
  const y0 = new Date(year, 0, 1, 12).getTime(), y1 = new Date(year, 11, 31, 12).getTime(), span = y1 - y0, now = Date.now();
  const firstPlayed = {};
  for (const [day, game] of playLog.list) if (!firstPlayed[game] || day < firstPlayed[game]) firstPlayed[game] = day;
  const rows = [];
  for (const g of state.games) {
    const s = g.started || firstPlayed[g.name];
    if (!s) continue;
    const endIso = g.status === "Completed" ? g.completed : g.status === "Dropped" ? g.dropped : null;
    const ongoing = ["Playing", "Paused"].includes(g.status);
    const a = parseDate(s).getTime(), b = endIso ? parseDate(endIso).getTime() : ongoing ? Math.min(now, y1) : a;
    if (b < y0 || a > y1 || b < a) continue;
    rows.push({ g, a, b, ongoing: !endIso && ongoing });
  }
  if (!rows.length) return "";
  rows.sort((x, y) => x.a - y.a);
  const pct = t => ((Math.min(Math.max(t, y0), y1) - y0) / span * 100).toFixed(2);
  const todayLine = now >= y0 && now <= y1 ? `<div class="tlgover" aria-hidden="true"><i class="tltoday" style="left:${pct(now)}%"><em>Today</em></i></div>` : "";
  const cap = (r, st) => r.ongoing ? `<i class="tlcap on" aria-hidden="true"></i>` : st === "Completed" ? `<i class="tlcap" aria-hidden="true">✓</i>` : st === "Dropped" || st === "Second chance" ? `<i class="tlcap x" aria-hidden="true">✗</i>` : "";
  return `<section class="tlgantt"><h3>Games this year<small>${rows.length}</small></h3>
    <div class="tlglegend">${[["Playing", "Playing"], ["Completed", "Finished"], ["Dropped", "Dropped"], ["Paused", "Paused"]].map(([s, l]) => `<span><i style="--c:${STATUS_COLOR[s]}"></i>${l}</span>`).join("")}</div>
    <div class="tlgbody"><div class="tlgmonths">${TL_MONTHS.map(m => `<span>${m}</span>`).join("")}</div>
    <div class="tlgrows">${todayLine}
    ${rows.slice(0, 80).map(r => {
      const st = statusOf(r.g), left = pct(r.a), width = Math.max(0.8, pct(r.b) - left), p = plat(r.g.platform);
      const tip = `${r.g.name}: started ${fmtDate(isoDay(new Date(r.a)))}${r.ongoing ? `, ${r.g.status.toLowerCase()}` : st === "Completed" ? `, finished ${fmtDate(r.g.completed)}` : st === "Dropped" || st === "Second chance" ? `, dropped ${fmtDate(r.g.dropped)}` : ""}`;
      return `<div class="tlrow"><button type="button" class="tlname" data-open="${r.g.id}" data-kind="game"><span class="tlthumb">${tlCover(r.g)}</span><span class="tlnm">${esc(r.g.name)}</span><span class="tlplat" style="--pc:${p.chip};--pt:${p.chipText || "#fff"}">${esc(p.tag || p.label.replace("PlayStation ", "PS").replace("Nintendo ", ""))}</span></button>
        <div class="tltrack"><i class="tlbar${r.ongoing ? " on" : ""}" style="left:${left}%;width:${width}%;--c:${STATUS_COLOR[st] || "#8F9BB3"}" title="${esc(tip)}">${cap(r, st)}</i></div></div>`;
    }).join("")}</div></div></section>`;
}
function timelineHTML() {
  const days = dayTotals(tl.year);
  const mins = [...days.values()].reduce((s, d) => s + d.mins, 0);
  const per = {};
  days.forEach(d => d.games.forEach((m, g) => { per[g] = (per[g] || 0) + m; }));
  const top = Object.entries(per).sort((a, b) => b[1] - a[1])[0];
  const years = new Set([new Date().getFullYear(), ...playLog.list.map(e => +e[0].slice(0, 4)), ...state.games.map(g => g.started && +g.started.slice(0, 4)).filter(Boolean)]);
  const ys = [...years].sort();
  const prev = ys.filter(y => y < tl.year).pop(), next = ys.find(y => y > tl.year);
  const gantt = ganttHTML(tl.year), streak = tlStreak(days), hrs = mins ? Math.round(mins / 60 * 10) / 10 : 0;
  const best = [...days.entries()].sort((a, b) => b[1].mins - a[1].mins)[0];
  const topG = top && tlGame(top[0]);
  const facts = [
    ["hours played", hrs], ["days with a game on", days.size], ["days in a row, at best", streak],
    best && ["on your biggest day", fmtMins(best[1].mins)],
  ].filter(Boolean);
  return `<div class="timeline">
    <header class="tlhero">
      <div class="tlyear"><button type="button" class="tlarrow" data-tlyear="${prev || ""}" ${prev ? "" : "disabled"} aria-label="Earlier year">‹</button><h2 aria-live="polite">${tl.year}</h2><button type="button" class="tlarrow" data-tlyear="${next || ""}" ${next ? "" : "disabled"} aria-label="Later year">›</button></div>
      <dl class="tlfacts">${facts.map(([l, v]) => `<div><dt>${l}</dt><dd>${v}</dd></div>`).join("")}</dl>
      ${top ? `<button type="button" class="tltop" data-tlgame="${esc(top[0])}"><span class="tlthumb big">${tlCover(topG)}</span><span><small>Played the most</small><b>${esc(top[0])}</b><em>${fmtMins(top[1])}</em></span></button>` : ""}
    </header>
    ${calendarHTML(tl.year, days)}
    ${dayDetailHTML(days)}
    ${!playLog.list.length ? `<p class="fine tlempty">Your calendar fills in as you play: games you start in an emulator from Masterlog are timed, hours your linked accounts add show up on the day they appear, and so do hours you type in Modify.</p>` : ""}
    ${gantt || `<p class="fine tlempty">Each game gets a bar here from the day you start it. Set a game to Playing, or set Started on in Modify.</p>`}
  </div>`;
}
document.addEventListener("click", e => {
  const d = e.target.closest("[data-tlday]");
  if (d) { tl.day = tl.day === d.dataset.tlday ? null : d.dataset.tlday; return render(); }
  const y = e.target.closest("[data-tlyear]");
  if (y && y.dataset.tlyear) { tl.year = +y.dataset.tlyear; tl.day = null; return render(); }
  const g = e.target.closest("[data-tlgame]");
  if (g) openGameByName(g.dataset.tlgame);
});
