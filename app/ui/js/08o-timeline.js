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
/* what Masterlog knew before it started timing: the dates in your sheet (started, finished, dropped, replays
   finished) and the last time each game was played (your accounts, Masterlog's Play button, the launchers on this
   PC). They mark the day without hours, so earlier years aren't blank. */
const MOMENT = { start: "Started", finish: "Finished", drop: "Dropped", replay: "Finished a replay", played: "Last played" };
let momentCache = { k: "", facts: null, map: new Map() };
function tlMoments() {
  // kept for a few seconds: the calendar, the day box and the stats all ask during one draw
  const k = `${state.games.length}|${state.plays?.length}|${playLog.t}|${Math.floor(Date.now() / 5000)}`;
  if (momentCache.k === k && momentCache.facts === state.facts) return momentCache.map;
  const today = isoDay(new Date()), map = new Map(), add = (day, game, kind) => {
    if (!day || !/^\d{4}-\d\d-\d\d/.test(day)) return;
    day = day.slice(0, 10);
    if (day > today) return;     // a date typed ahead of time isn't a day you played
    const list = map.get(day) || [];
    if (!list.some(m => m.game === game && m.kind === kind)) list.push({ game, kind });
    map.set(day, list);
  };
  for (const g of state.games) {
    if (g.status === "Wishlist" || g.family) continue;
    add(g.started, g.name, "start");
    add(g.completed, g.name, "finish");
    add(g.dropped, g.name, "drop");
    const t = playedAt(g);
    if (t) add(isoDay(new Date(t)), g.name, "played");
  }
  for (const p of state.plays || []) add(p.finished_on, p.game, "replay");
  momentCache = { k, facts: state.facts, map };
  return map;
}
const yearMoments = year => new Map([...tlMoments()].filter(([d]) => d.startsWith(String(year))));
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
function calendarHTML(year, days, moms = new Map()) {
  const first = new Date(year, 0, 1, 12), start = new Date(first);
  start.setDate(first.getDate() - ((first.getDay() + 6) % 7));     // the Monday on or before 1 January
  const cells = [], months = [], today = isoDay(new Date());
  let col = 0;
  for (let d = new Date(start), i = 0; d.getFullYear() <= year && i < 54 * 7; d.setDate(d.getDate() + 1), i++) {
    col = Math.floor(i / 7);
    const k = isoDay(d), inYear = d.getFullYear() === year, v = days.get(k);
    if (inYear && d.getDate() === 1) months.push(`<span style="grid-column:${col + 1}">${TL_MONTHS[d.getMonth()]}</span>`);
    const lvl = !v ? 0 : v.mins < 60 ? 1 : v.mins < 120 ? 2 : v.mins < 240 ? 3 : 4, m = moms.get(k);
    const mtxt = m ? m.slice(0, 3).map(x => `${MOMENT[x.kind]} ${x.game}`).join(", ") + (m.length > 3 ? ` and ${m.length - 3} more` : "") : "";
    const tip = inYear ? `${DAY_FMT.format(d)}: ${v ? `${fmtMins(v.mins)} · ${[...v.games.keys()].slice(0, 3).join(", ")}${mtxt ? ` · ${mtxt}` : ""}` : mtxt || "nothing played"}` : "";
    const mk = m ? ` mk${m.some(x => x.kind === "finish" || x.kind === "replay") ? " fin" : ""}` : "";
    cells.push(inYear ? `<button type="button" class="tlday l${lvl}${mk}${k === today ? " today" : ""}${k === tl.day ? " sel" : ""}" data-tlday="${k}" title="${esc(tip)}" aria-label="${esc(tip)}"></button>` : `<i class="tlday out"></i>`);
  }
  const weeks = col + 1;
  return `<div class="tlcal" style="--weeks:${weeks}"><div class="tlcalin">
      <div class="tlmonths">${months.join("")}</div>
      <div class="tlwk" aria-hidden="true"><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span><span></span></div>
      <div class="tlgrid">${cells.join("")}</div></div>
    <div class="tllegend">${moms.size ? `<span class="tlkey"><i class="tlday l0 mk"></i>Played, no hours</span><span class="tlkey"><i class="tlday l0 mk fin"></i>Finished</span>` : ""}<span>Less</span>${[0, 1, 2, 3, 4].map(l => `<i class="tlday l${l}"></i>`).join("")}<span>More</span></div></div>`;
}
function dayDetailHTML(days, moms = new Map()) {
  if (!tl.day) return "";
  const d = days.get(tl.day), list = playLog.list.filter(e => e[0] === tl.day), m = moms.get(tl.day) || [];
  const momHTML = m.length ? `<ul class="tlmoms">${m.map(x => `<li><span class="tlthumb">${tlCover(tlGame(x.game))}</span><button type="button" class="linkish" data-tlgame="${esc(x.game)}">${esc(x.game)}</button><small class="tlmk ${x.kind}">${MOMENT[x.kind]}</small></li>`).join("")}</ul>` : "";
  const via = v => v === "Accounts" ? "from your accounts" : v === "You" ? "hours you added" : v ? `in ${v}` : "";
  return `<div class="tldaybox"><h3>${esc(DAY_FMT.format(parseDate(tl.day)))}${d ? `<small>${fmtMins(d.mins)}</small>` : ""}</h3>${d ? `<ul>${list.map(e => `<li><span class="tlthumb">${tlCover(tlGame(e[1]))}</span><button type="button" class="linkish" data-tlgame="${esc(e[1])}">${esc(e[1])}</button><b>${fmtMins(e[2])}</b><small>${esc(via(e[3]))}</small></li>`).join("")}</ul>` : m.length ? "" : `<p class="fine">Nothing played that day.</p>`}${momHTML}</div>`;
}
/* one bar per game: started → finished, dropped, or today while you're still on it */
function ganttHTML(year) {
  const y0 = new Date(year, 0, 1, 12).getTime(), y1 = new Date(year, 11, 31, 12).getTime(), span = y1 - y0, now = Date.now();
  const firstPlayed = {};
  for (const [day, game] of playLog.list) if (!firstPlayed[game] || day < firstPlayed[game]) firstPlayed[game] = day;
  const rows = [];
  for (const g of state.games) {
    const endIso = g.status === "Completed" ? g.completed : g.status === "Dropped" ? g.dropped : null;
    const ongoing = ["Playing", "Paused"].includes(g.status), lp = ongoing && playedAt(g);
    // no start date known: the bar begins where Masterlog first saw it played (or is just the finishing day)
    const s = g.started || firstPlayed[g.name] || (lp && lp >= y0 ? isoDay(new Date(Math.min(lp, now))) : endIso);
    if (!s) continue;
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
  const moms = yearMoments(tl.year);
  const years = new Set([new Date().getFullYear(), ...playLog.list.map(e => +e[0].slice(0, 4)), ...[...tlMoments().keys()].map(d => +d.slice(0, 4))]);
  const ys = [...years].sort();
  const prev = ys.filter(y => y < tl.year).pop(), next = ys.find(y => y > tl.year);
  // a day counts as played when hours were logged, or your sheet or accounts say you played, started or finished something
  const onDays = new Map(days);
  moms.forEach((m, d) => { if (!onDays.has(d)) onDays.set(d, { mins: 0, games: new Map() }); });
  const gantt = ganttHTML(tl.year), streak = tlStreak(onDays), hrs = mins ? Math.round(mins / 60 * 10) / 10 : 0;
  const best = mins ? [...days.entries()].sort((a, b) => b[1].mins - a[1].mins)[0] : null;
  const topG = top && tlGame(top[0]);
  const fins = [...moms.entries()].flatMap(([d, m]) => m.filter(x => x.kind === "finish" || x.kind === "replay").map(x => [d, x.game])).sort((a, b) => b[0].localeCompare(a[0]));
  const started = new Set([...moms.values()].flatMap(m => m.filter(x => x.kind === "start").map(x => x.game)));
  const facts = [
    mins && ["hours played", hrs], ["games finished", new Set(fins.map(f => f[1])).size], ["days with a game on", onDays.size],
    ["days in a row, at best", streak], !mins && started.size && ["games started", started.size],
    best && ["on your biggest day", fmtMins(best[1].mins)],
  ].filter(Boolean);
  const last = !top && fins[0], lastG = last && tlGame(last[1]);
  return `<div class="timeline">
    <header class="tlhero">
      <div class="tlyear"><button type="button" class="tlarrow" data-tlyear="${prev || ""}" ${prev ? "" : "disabled"} aria-label="Earlier year">‹</button><h2 aria-live="polite">${tl.year}</h2><button type="button" class="tlarrow" data-tlyear="${next || ""}" ${next ? "" : "disabled"} aria-label="Later year">›</button></div>
      <dl class="tlfacts">${facts.map(([l, v]) => `<div><dt>${l}</dt><dd>${v}</dd></div>`).join("")}</dl>
      ${top ? `<button type="button" class="tltop" data-tlgame="${esc(top[0])}"><span class="tlthumb big">${tlCover(topG)}</span><span><small>Played the most</small><b>${esc(top[0])}</b><em>${fmtMins(top[1])}</em></span></button>`
        : last ? `<button type="button" class="tltop" data-tlgame="${esc(last[1])}"><span class="tlthumb big">${tlCover(lastG)}</span><span><small>Latest finish</small><b>${esc(last[1])}</b><em>${esc(fmtDate(last[0]))}</em></span></button>` : ""}
    </header>
    ${calendarHTML(tl.year, days, moms)}
    ${dayDetailHTML(days, moms)}
    ${!playLog.list.length ? `<p class="fine tlempty">${moms.size ? "Marked days come from your library's dates and the last time your accounts saw each game played. " : ""}Hours fill in from now on: games you start in an emulator from Masterlog are timed, hours your linked accounts add show up on the day they appear, and so do hours you type in Modify.</p>` : ""}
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
