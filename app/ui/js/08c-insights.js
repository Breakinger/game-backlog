/* Masterlog front end, part 8c: Masterlog 2.0 insights: Year in review, What to play next, backlog forecast and yearly goals.
   The parts load in order as plain scripts and share one global scope (see index.html). */
"use strict";

/* a dialog made on demand: one per id, reused */
function sheetDialog(id, cls = "") {
  let d = document.getElementById(id);
  if (!d) {
    d = document.createElement("dialog");
    d.id = id; d.className = `settings wide xdlg ${cls}`;
    d.addEventListener("click", e => { if (e.target === d) d.close(); });   // a click outside closes it
    document.body.append(d);
  }
  return d;
}
const sum = (a, f = x => x) => a.reduce((s, x) => s + (+f(x) || 0), 0);
const avgOf = a => (a.length ? sum(a) / a.length : null);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "Assassin's Creed II", "Assassin's Creed: Origins" → "assassin's creed"
const seriesKey = n => String(n || "").toLowerCase().replace(/[™®©]/g, "").split(/\s*[:\-–(]|\s+(?:\d+|[ivx]+)\b/)[0].trim();
const genresOf = g => String(g.genre || "").split(/\s*[,/;|]\s*/).map(x => x.trim()).filter(Boolean);

/* ---------- Year in review: your year in games (and books), from the History numbers ---------- */
function reviewData(year) {
  const ys = yearStats(), y = ys.find(x => x.year === year) || { year, games: [], replays: [], hours: 0, scores: [] };
  const prev = ys.find(x => x.year === year - 1);
  const months = Array.from({ length: 12 }, () => ({ n: 0, h: 0 }));
  y.games.forEach(g => { const m = +g.completed.slice(5, 7) - 1; if (months[m]) { months[m].n++; months[m].h += g.hours || 0; } });
  y.replays.forEach(p => { const m = +p.finished_on.slice(5, 7) - 1; if (months[m]) { months[m].n++; months[m].h += p.hours || 0; } });
  let streak = 0, best = 0;
  months.forEach(m => { streak = m.n ? streak + 1 : 0; best = Math.max(best, streak); });
  const plats = {}, genres = {};
  y.games.forEach(g => { const k = groupOf(g.platform) || "Other"; plats[k] = (plats[k] || 0) + 1; genresOf(g).forEach(x => { genres[x] = (genres[x] || 0) + 1; }); });
  const rated = y.games.filter(g => g.score != null).sort((a, b) => b.score - a.score || (b.hours || 0) - (a.hours || 0));
  const withHours = y.games.filter(g => g.hours);
  const books = state.books.filter(b => (b.finished || "").startsWith(String(year)));
  const reread = typeof readingYear === "function" ? readingYear(year) : { rereads: 0, pages: 0 };
  return {
    year, y, prev, months, bestStreak: best,
    finishes: y.games.length, replays: y.replays.length, hours: Math.round(y.hours),
    avg: avgOf(y.scores), top: rated.slice(0, 5),
    longest: withHours.sort((a, b) => b.hours - a.hours)[0], quickest: withHours.filter(g => g.hours >= 1).sort((a, b) => a.hours - b.hours)[0],
    first: [...y.games].sort((a, b) => a.completed.localeCompare(b.completed))[0], last: [...y.games].sort((a, b) => b.completed.localeCompare(a.completed))[0],
    plats: Object.entries(plats).sort((a, b) => b[1] - a[1]), genres: Object.entries(genres).sort((a, b) => b[1] - a[1]).slice(0, 4),
    books, pages: reread.pages, rereads: reread.rereads, goty: myGoty()[year],
    busiest: months.reduce((bi, m, i) => (m.n > months[bi].n ? i : bi), 0),
  };
}
function reviewHTML(year) {
  const r = reviewData(year), now = new Date().getFullYear();
  if (!r.finishes && !r.replays && !r.books.length) return `<h2>${year} in review</h2><p class="muted">Nothing finished in ${year} yet. Finish a game or a book and this fills up.</p>`;
  const diff = (a, b, unit) => (b == null ? "" : a > b ? `<small class="up">▲ ${a - b} ${unit} on ${year - 1}</small>` : a < b ? `<small class="down">▼ ${b - a} ${unit} on ${year - 1}</small>` : `<small>Same as ${year - 1}</small>`);
  const tile = (n, label, extra = "") => `<div class="rtile"><b>${n}</b><span>${label}</span>${extra}</div>`;
  const mmax = Math.max(1, ...r.months.map(m => m.n));
  const pTotal = Math.max(1, sum(r.plats.map(p => p[1])));
  const gameLine = (g, i) => `<li data-open="${g.id}" data-kind="game"><span class="rk">${i + 1}</span><span class="rn">${esc(g.name)}</span><span class="rs">${scoreText(g.score)}</span>${g.hours ? `<small>${Math.round(g.hours)} h</small>` : ""}</li>`;
  const facts = [
    r.longest && `Longest: <b>${esc(r.longest.name)}</b>, ${Math.round(r.longest.hours)} hours`,
    r.quickest && r.quickest !== r.longest && `Quickest: <b>${esc(r.quickest.name)}</b>, ${Math.round(r.quickest.hours * 10) / 10} hours`,
    r.first && `First finish: <b>${esc(r.first.name)}</b> on ${fmtDate(r.first.completed)}`,
    r.last && r.last !== r.first && `${year === now ? "Latest" : "Last"} finish: <b>${esc(r.last.name)}</b> on ${fmtDate(r.last.completed)}`,
    r.bestStreak > 1 && `Longest streak: <b>${r.bestStreak} months</b> in a row with a finish`,
    r.months[r.busiest].n && `Busiest month: <b>${MONTHS[r.busiest]}</b> with ${r.months[r.busiest].n} finish${r.months[r.busiest].n > 1 ? "es" : ""}`,
  ].filter(Boolean);
  const gotyG = r.goty && state.games.find(g => rankKey(g.name) === rankKey(r.goty));
  return `<div class="rhead"><small>Masterlog</small><h2>Your ${year} in review</h2>${year === now ? `<p class="muted">So far this year, up to ${fmtDate(new Date().toISOString().slice(0, 10))}.</p>` : ""}</div>
    <div class="rtiles">
      ${tile(r.finishes, r.finishes === 1 ? "game finished" : "games finished", diff(r.finishes, r.prev?.games.length, "games"))}
      ${tile(r.hours || "–", "hours played", r.prev ? diff(r.hours, Math.round(r.prev.hours), "hours") : "")}
      ${tile(r.replays, r.replays === 1 ? "replay" : "replays")}
      ${tile(r.avg == null ? "–" : r.avg.toFixed(1), "average score")}
      ${tile(r.books.length, r.books.length === 1 ? "book read" : "books read", r.pages ? `<small>${r.pages.toLocaleString()} pages</small>` : "")}
    </div>
    <div class="rgrid">
      <section><h3>Your top games</h3>${r.top.length ? `<ol class="rtop">${r.top.map(gameLine).join("")}</ol>` : `<p class="muted">Score a few games to see your favourites here.</p>`}
        ${gotyG || r.goty ? `<p class="rgoty">Your Game of the Year: <b>${esc(gotyG?.name || r.goty)}</b></p>` : ""}</section>
      <section><h3>Month by month</h3><div class="rmonths">${r.months.map((m, i) => `<div title="${MONTHS[i]}: ${m.n} finished, ${Math.round(m.h)} h"><i style="height:${m.n / mmax * 100}%"></i><small>${MONTHS[i][0]}</small></div>`).join("")}</div></section>
      <section><h3>Where you played</h3>${r.plats.length ? r.plats.slice(0, 5).map(([p, n]) => `<div class="rbar"><span>${esc(GROUP_LABEL[p] || p)}</span><span class="track"><span style="width:${n / pTotal * 100}%;background:${(PLAT[p] || GROUP_STYLE[p] || {}).accent || (GROUP_STYLE[p] || {}).chip || "#4A8CFF"}"></span></span><b>${Math.round(n / pTotal * 100)}%</b></div>`).join("") : `<p class="muted">–</p>`}
        ${r.genres.length ? `<h3>Genres</h3><p class="rgen">${r.genres.map(([g, n]) => `<span>${esc(g)} <b>${n}</b></span>`).join("")}</p>` : ""}</section>
      <section><h3>Moments</h3><ul class="rfacts">${facts.map(f => `<li>${f}</li>`).join("") || "<li>–</li>"}</ul>
        ${r.books.length ? `<h3>Books</h3><ul class="rfacts">${r.books.slice(0, 6).map(b => `<li data-open="${b.id}" data-kind="book"><b>${esc(b.name)}</b> by ${esc(b.author)}</li>`).join("")}</ul>` : ""}</section>
    </div>
    <div class="row"><button type="button" class="ghost small" data-rcopy="${year}">Copy as text</button><span class="spacer"></span>
      <button type="button" class="ghost" data-ryear="${year - 1}" ${yearStats().some(x => x.year === year - 1) ? "" : "disabled"}>◀ ${year - 1}</button>
      ${year < now ? `<button type="button" class="ghost" data-ryear="${year + 1}">${year + 1} ▶</button>` : ""}
      <button type="button" class="primary" data-rclose>Close</button></div>`;
}
function reviewText(year) {
  const r = reviewData(year);
  return [`My ${year} in games (Masterlog)`, `${r.finishes} games finished, ${r.hours} hours, ${r.replays} replays${r.avg != null ? `, average score ${r.avg.toFixed(1)}` : ""}`,
    ...(r.top.length ? ["Top games:", ...r.top.map((g, i) => `${i + 1}. ${g.name} (${scoreText(g.score)})`)] : []),
    ...(r.books.length ? [`${r.books.length} books read${r.pages ? `, ${r.pages} pages` : ""}`] : [])].join("\n");
}
function openReview(year = new Date().getFullYear()) {
  noteUse("review");
  const d = sheetDialog("reviewDialog", "reviewdlg");
  d.innerHTML = `<div class="xbody">${reviewHTML(year)}</div>`;
  d.dataset.year = year;
  if (!d.open) d.showModal();
  try { FX.play.open(); } catch {}
  uiSet("review_seen", `${year}`);
}
document.addEventListener("click", e => {
  const d = e.target.closest("#reviewDialog");
  if (!d) return;
  const y = e.target.closest("[data-ryear]"); if (y) return openReview(+y.dataset.ryear);
  if (e.target.closest("[data-rclose]")) return d.close();
  const c = e.target.closest("[data-rcopy]");
  if (c) { navigator.clipboard?.writeText(reviewText(+c.dataset.rcopy)).then(() => toast("Copied your year in review.", "ok")).catch(() => toast("Couldn't copy.", "err")); return; }
  const o = e.target.closest("[data-open]"); if (o) { d.close(); return openPanel(o.dataset.kind || "game", o.dataset.open); }
});
/* Home offers it once the year is nearly over, and through January for the year before */
function reviewBanner() {
  const now = new Date(), m = now.getMonth(), year = m === 0 ? now.getFullYear() - 1 : now.getFullYear();
  if (m !== 11 && m !== 0) return "";
  if (uiGet("review_seen") === String(year) || uiGet("review_hidden") === String(year)) return "";
  const r = reviewData(year);
  if (!r.finishes) return "";
  return `<section class="rbanner"><div><small>Year in review</small><b>Your ${year}: ${r.finishes} games, ${r.hours} hours</b></div>
    <button class="primary" data-review="${year}">See it</button><button class="ghost small" data-reviewhide="${year}">Not now</button></section>`;
}

/* ---------- What to play next: picks from your backlog by mood, time and what you've loved before ---------- */
const MOODS = {
  story: { label: "A good story", re: /rpg|adventure|narrative|visual novel|story|mystery|horror/i },
  action: { label: "Action", re: /shooter|action|fighting|hack|racing|sport|beat/i },
  chill: { label: "Something chill", re: /simulation|puzzle|platform|farming|building|city|casual|indie|sandbox|strategy|management/i },
  challenge: { label: "A challenge", re: /souls|roguelike|roguelite|strategy|tactic|metroidvania|platform|fighting/i },
  new: { label: "Something different", re: null },
};
const TIMES = { any: { label: "Any length" }, short: { label: "A short one (under 15 h)", max: 15 }, mid: { label: "A weekend or two (15–40 h)", min: 10, max: 40 }, long: { label: "Something big (40 h+)", min: 35 } };
/* rough lengths by genre (main story), used when IGDB hasn't given one */
function guessLength(g) {
  const k = genresOf(g).join(" ").toLowerCase();
  const est = /mmo|live service/.test(k) || g.type === "Live service" ? 80 : /rpg/.test(k) ? 45 : /strategy|simulation|sandbox/.test(k) ? 35 : /open world|action-adventure|adventure/.test(k) ? 22
    : /shooter|racing|horror/.test(k) ? 12 : /platform|puzzle|indie/.test(k) ? 10 : 18;
  const t = state.facts?.[g.name]?.ttb;
  return t ? Math.round(t) : est;
}
function tasteProfile() {
  const done = state.games.filter(g => g.score != null && ["Completed", "Dropped"].includes(g.status));
  const all = avgOf(done.map(g => g.score)) ?? 7;
  const by = (keyOf) => { const m = {}; done.forEach(g => keyOf(g).forEach(k => { (m[k] = m[k] || []).push(g.score); })); return m; };
  return { all, genre: by(genresOf), dev: by(g => [g.developer].filter(Boolean)), series: by(g => [seriesKey(g.name)]), plat: by(g => [groupOf(g.platform)]) };
}
function nextPicks(mood = "any", time = "any", seed = 0) {
  const taste = tasteProfile(), T = TIMES[time] || TIMES.any;
  const pool = state.games.filter(g => ["Library", "Playing", "Paused"].includes(g.status) || (g.status === "Dropped" && g.second_chance));
  const recentGenres = new Set(state.games.filter(g => g.completed && Date.now() - parseDate(g.completed) < 120 * 864e5).flatMap(genresOf));
  const out = pool.map(g => {
    const why = [], gen = genresOf(g);
    let s = { Extreme: 4, High: 3, Medium: 2, Low: 0.6 }[g.priority] ?? 1.3;
    if (g.priority === "Extreme" || g.priority === "High") why.push(`${g.priority} priority`);
    const gScores = gen.map(x => taste.genre[x]).filter(Boolean).flat();
    if (gScores.length >= 2) { const a = avgOf(gScores); s += (a - taste.all) * 1.2; if (a >= taste.all + 0.3) why.push(`you rate ${esc(gen[0])} games ${a.toFixed(1)} on average`); }
    const ser = taste.series[seriesKey(g.name)];
    if (ser?.length) { const a = avgOf(ser); s += (a - taste.all) * 1.5 + 0.5; if (a >= 7) why.push(`you gave the series ${a.toFixed(1)}`); }
    const dv = taste.dev[g.developer];
    if (dv?.length) { const a = avgOf(dv); s += (a - taste.all); if (a >= 7.5) why.push(`from ${esc(g.developer)}, who you rate ${a.toFixed(1)}`); }
    const len = guessLength(g), left = g.hours && g.hours >= len * 0.9 ? null : Math.max(1, Math.round(len - (g.hours || 0)));
    if (g.status === "Paused" || g.status === "Playing") { s += 1.2; why.push(g.hours ? `you're ${Math.round(g.hours)} h in` : "already started"); }
    if (g.status === "Dropped") { s -= 0.8; why.push("waiting for its second chance"); }
    const l = left ?? 5;   // well into a game you've played longer than usual: treat it as nearly done
    if (T.max && l > T.max * 1.3) s -= 3; else if (T.min && l < T.min * 0.7) s -= 2.5; else if (T.max || T.min) s += 0.8;
    const M = MOODS[mood];
    if (M?.re) { if (M.re.test(gen.join(" ")) || M.re.test(g.type || "")) s += 2; else s -= 1.5; }
    if (mood === "new") { if (gen.some(x => recentGenres.has(x))) s -= 1.5; else { s += 1; why.push("a change from what you played lately"); } }
    if (installedOf(g).length) { s += 0.6; why.push("installed on this PC"); }
    // a little shuffle, so asking again gives new ideas
    s += (Math.sin((g.id + 1) * 9301 + seed * 49297) + 1) * (seed ? 1.1 : 0.15);
    return { g, s, why, left };
  }).sort((a, b) => b.s - a.s);
  return out.slice(0, 3);
}
const nextState = { mood: "any", time: "any", seed: 0 };
function nextHTML() {
  const picks = nextPicks(nextState.mood, nextState.time, nextState.seed);
  const chip = (group, k, label) => `<button type="button" class="chip ${nextState[group] === k ? "on" : ""}" data-np="${group}:${k}">${label}</button>`;
  return `<h2>What should I play?</h2>
    <div class="npchips"><small>In the mood for</small>${chip("mood", "any", "Anything")}${Object.entries(MOODS).map(([k, m]) => chip("mood", k, m.label)).join("")}</div>
    <div class="npchips"><small>Time</small>${Object.entries(TIMES).map(([k, t]) => chip("time", k, t.label)).join("")}</div>
    ${picks.length ? `<div class="nppicks">${picks.map(({ g, why, left }) => `<div class="nppick">${caseHTML(g, { sub: left == null ? `${Math.round(g.hours)} h in` : `about ${left} h ${g.hours ? "left" : "to finish"}` })}
      <div><b>${esc(g.name)}</b><ul>${(why.length ? why : ["fits what you asked for"]).slice(0, 3).map(w => `<li>${w}</li>`).join("")}</ul>
      <div class="row">${installedOf(g).length ? `<button type="button" class="playbtn mini" data-play="${g.id}">${PLAY_SVG}<span>Play</span></button>` : ""}<button type="button" class="ghost small" data-open="${g.id}" data-kind="game">Details</button></div></div></div>`).join("")}</div>`
    : `<p class="muted">Nothing in your backlog fits that. Try another mood or length.</p>`}
    <p class="fine">Picked from your Library, Paused and Second chance games: priority, how you've scored similar games, series and studios you like, and how long each one runs (from IGDB when it knows, otherwise a guess by genre).</p>
    <div class="row"><button type="button" class="ghost" data-npshuffle>Other ideas</button><span class="spacer"></span><button type="button" class="primary" data-npclose>Close</button></div>`;
}
function openNext() {
  const d = sheetDialog("nextDialog", "nextdlg");
  d.innerHTML = `<div class="xbody">${nextHTML()}</div>`;
  activateArt(d);
  if (!d.open) d.showModal();
}
document.addEventListener("click", e => {
  const d = e.target.closest("#nextDialog");
  if (!d) return;
  const c = e.target.closest("[data-np]");
  if (c) { const [k, v] = c.dataset.np.split(":"); nextState[k] = v; nextState.seed = 0; return openNext(); }
  if (e.target.closest("[data-npshuffle]")) { nextState.seed++; try { FX.play.move(); } catch {} return openNext(); }
  if (e.target.closest("[data-npclose]")) return d.close();
  const o = e.target.closest("[data-open], .case"); if (o) { d.close(); return openPanel(o.dataset.kind || "game", o.dataset.open || o.dataset.id); }
});

/* ---------- backlog forecast: at your pace, when the backlog is done ---------- */
function forecast() {
  const left = state.games.filter(g => ["Library", "Playing", "Paused"].includes(g.status) && g.type !== "Live service");
  const now = new Date(), cutoff = new Date(now.getTime() - 365 * 864e5);
  const lastYear = state.games.filter(g => g.completed && parseDate(g.completed) >= cutoff).length + state.plays.filter(p => p.finished && p.finished_on && parseDate(p.finished_on) >= cutoff).length;
  const hoursLeft = Math.round(sum(left, g => Math.max(1, guessLength(g) - (g.hours || 0))));
  const perYear = lastYear || null;
  const years = perYear ? left.length / perYear : null;
  const done = years != null ? new Date(now.getTime() + years * 365 * 864e5) : null;
  const longest = [...left].filter(g => g.priority).sort((a, b) => (PRIO_ORDER[a.priority] ?? 9) - (PRIO_ORDER[b.priority] ?? 9))[0];
  return { left: left.length, hoursLeft, perYear, years, done, longest };
}
function forecastHTML() {
  const f = forecast();
  if (!f.left) return "";
  return `<section><h3>Backlog forecast</h3><div class="kv">
    <div><small>Games to play</small><span>${f.left}</span></div>
    <div><small>Rough hours left</small><span>${f.hoursLeft.toLocaleString()}</span></div>
    <div><small>Your pace</small><span>${f.perYear ? `${f.perYear} a year` : "–"}</span></div>
    <div><small>All done around</small><span>${f.done ? (f.years > 60 ? "never, honestly" : f.done.getFullYear()) : "–"}</span></div></div>
    <p class="fine">${f.perYear ? `At the ${f.perYear} games you finished in the last 12 months, and not counting anything you buy from now on.` : "Finish a game this year to get a pace."} Live service games don't count.</p></section>`;
}

/* ---------- yearly goals: games and books ---------- */
function goals() { const g = state.settings.goals; return g && typeof g === "object" ? g : {}; }
function goalFor(year) { return goals()[year] || {}; }
function goalHTML(year = new Date().getFullYear()) {
  const g = goalFor(year), ys = yearStats().find(y => y.year === year);
  const games = ys ? ys.games.length + ys.replays.length : 0, books = state.books.filter(b => (b.finished || "").startsWith(String(year))).length;
  const day = (Date.now() - new Date(year, 0, 1)) / (365 * 864e5);
  const bar = (n, goal, what) => {
    if (!goal) return "";
    const pct = Math.min(100, n / goal * 100), due = Math.round(goal * Math.min(1, day));
    const note = n >= goal ? "Done. Nice." : year < new Date().getFullYear() ? `${goal - n} short` : n >= due ? `On track (${n - due} ahead)` : `${due - n} behind where you'd want to be`;
    return `<div class="goal"><div class="gl"><b>${n}</b> of ${goal} ${what}<small>${note}</small></div><span class="track"><span style="width:${pct}%"></span><i style="left:${Math.min(100, day * 100)}%" title="Where you'd be at an even pace"></i></span></div>`;
  };
  return `<section class="goals"><h3>${year} goals <button type="button" class="linkish" data-goaledit="${year}">${g.games || g.books ? "Change" : "Set a goal"}</button></h3>
    ${g.games || g.books ? bar(games, g.games, "games") + bar(books, g.books, "books") : `<p class="fine">Set how many games and books you want to finish this year, and see if you're on track here and on Home.</p>`}</section>`;
}
function editGoal(year) {
  const g = goalFor(year), d = sheetDialog("goalDialog");
  d.innerHTML = `<form method="dialog" class="xbody"><h2>${year} goals</h2>
    <label>Games to finish (replays count) <input type="number" min="0" max="999" name="games" value="${g.games || ""}"></label>
    <label>Books to read <input type="number" min="0" max="999" name="books" value="${g.books || ""}"></label>
    <div class="row"><span class="spacer"></span><button value="cancel" class="ghost">Cancel</button><button value="save" class="primary">Save</button></div></form>`;
  d.querySelector("form").addEventListener("submit", e => {
    if (e.submitter?.value !== "save") return;
    const f = e.target.elements, all = { ...goals(), [year]: { games: +f.games.value || 0, books: +f.books.value || 0 } };
    state.settings.goals = all; api?.set_pref("goals", all); toast("Goal saved.", "ok"); bgRender();
  });
  d.showModal();
}
function goalChip() {
  const year = new Date().getFullYear(), g = goalFor(year);
  if (!g.games) return "";
  const ys = yearStats().find(y => y.year === year), n = ys ? ys.games.length + ys.replays.length : 0;
  return `<button class="goalchip" data-go-stats title="Your ${year} goal">${n}/${g.games} games this year</button>`;
}

$("#view").addEventListener("click", e => {
  const r = e.target.closest("[data-review]"); if (r) { e.stopPropagation(); return openReview(+r.dataset.review); }
  const rh = e.target.closest("[data-reviewhide]"); if (rh) { uiSet("review_hidden", rh.dataset.reviewhide); rh.closest(".rbanner")?.remove(); return; }
  if (e.target.closest("[data-nextpick]")) { noteUse("whatnext"); return openNext(); }
  const ge = e.target.closest("[data-goaledit]"); if (ge) return editGoal(+ge.dataset.goaledit);
  if (e.target.closest("[data-go-stats]")) return go("stats");
});
