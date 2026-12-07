/* Masterlog front end, part 8i: Recent games on Home and the Installed filter.
   Recent games works like Steam's shelf: what you played last, grouped by when (Today, Yesterday, This week, then by
   month), the newest one wide with its time played and a Play button, then whatever else you're still playing.
   When you last played comes from your linked accounts (Steam, PlayStation, Xbox, Heroic), Steam's own files on this
   PC, and games you start from Masterlog. Loaded after part 8h; same global scope. */
"use strict";

const RECENT_DAYS = 120, RECENT_MAX = 20;
/* when you last played it, in milliseconds (0: no idea) */
function playedAt(g) {
  if (!g || g.family) return 0;
  const lp = factsOf(g).last_played, t = [uiGet("launched", {})[g.name] || 0];
  if (lp) t.push(typeof lp === "number" ? lp * 1000 : Date.parse(String(lp)));
  for (const c of installedOf(g)) if (c.last) t.push(c.last * 1000);
  const v = Math.max(...t.filter(x => x > 0 && isFinite(x)), 0);
  return v > Date.now() + 864e5 ? 0 : v;   // a clock that's off doesn't put a game in the future
}
const byPlayed = (a, b) => playedAt(b) - playedAt(a) || byPrio(a, b);
function noteLaunch(name) {
  const all = Object.entries({ ...uiGet("launched", {}), [name]: Date.now() }).sort((a, b) => b[1] - a[1]).slice(0, 60);
  uiSet("launched", Object.fromEntries(all));
}
/* Today, Yesterday, This week, then the month ("November", or "November 2025" from another year) */
function playedGroup(t) {
  const day = new Date(); day.setHours(0, 0, 0, 0);
  if (t >= +day) return "Today";
  if (t >= +day - 864e5) return "Yesterday";
  if (t >= +day - 6 * 864e5) return "This week";
  const d = new Date(t);
  return d.toLocaleDateString("en-US", d.getFullYear() === day.getFullYear() ? { month: "long" } : { month: "long", year: "numeric" });
}
const playMinutes = m => (m < 60 ? `${Math.max(1, Math.round(m))} min` : `${m < 600 ? Math.round(m / 6) / 10 : Math.round(m / 60)} hrs`);

/* Home's first row: recently played, then Continue playing (what you're playing or paused that isn't in it already) */
function recentShelf(G, RUNS) {
  const cut = Date.now() - RECENT_DAYS * 864e5;
  const recent = G.filter(g => g.status !== "Wishlist" && playedAt(g) > cut).sort(byPlayed).slice(0, RECENT_MAX);
  const seen = new Set(recent.map(g => g.name));
  const cont = G.filter(g => g.status === "Playing" && g.type !== "Live service").concat(RUNS.filter(r => r.rerun.state === "Playing"),
    G.filter(g => g.status === "Paused").sort(byPrio), RUNS.filter(r => r.rerun.state === "Paused")).filter(g => !seen.has(g.name));
  const groups = [];
  for (const g of recent) {
    const label = playedGroup(playedAt(g)), last = groups[groups.length - 1];
    last && last.label === label ? last.items.push(g) : groups.push({ label, items: [g] });
  }
  if (cont.length) groups.push({ label: "Continue playing", items: cont });
  return { title: recent.length ? "Recent games" : "Continue playing", recent: true, items: recent.concat(cont), groups, view: "library",
    preset: recent.length ? { sort: "played" } : { status: "Playing" } };
}
function installedShelf(G) {
  return { title: "Installed on this PC", items: G.filter(g => g.status !== "Wishlist" && installedOf(g).length).sort(byPlayed), view: "library", preset: { status: "Installed", sort: "played" } };
}

/* the newest game, wide: its cover, then when you last played it, the hours, and Play */
function recentFeatHTML(g) {
  const f = factsOf(g), t = playedAt(g), inst = installedOf(g);
  const total = f.minutes ? playMinutes(f.minutes) : g.hours ? `${g.hours} hrs` : "";
  const stats = [f.recent_minutes && [playMinutes(f.recent_minutes), "last two weeks"], total && [total, "in total"]].filter(Boolean);
  const btn = inst.length ? `<button type="button" class="rplay" data-play="${g.id}" data-store="${esc(inst[0].store)}">${PLAY_SVG}<span>Play</span></button>`
    : `<button type="button" class="ghost small" data-open="${g.id}" data-kind="game">Details</button>`;
  return `<div class="rfeat" style="--rc:${plat(g.platform).chip}">${caseHTML(g)}<div class="rinfo">
    ${t ? `<small>Last played</small><b class="rwhen">${esc(ago(new Date(t)))}</b>` : `<b class="rwhen">${esc(statusOf(g))}</b>`}
    ${stats.length ? `<div class="rstats">${stats.map(([v, l]) => `<span><b>${esc(v)}</b><small>${l}</small></span>`).join("")}</div>` : ""}
    <div class="ract">${btn}</div></div></div>`;
}
function recentShelfHTML(s, i) {
  const first = s.items[0];
  const groups = s.groups.map(gr => `<div class="rgroup"><div class="rlabel">${s.title === "Recent games" || gr.label !== "Continue playing" ? esc(gr.label) : ""}</div>
    <div class="ritems">${gr.items.map(g => g === first && s.title === "Recent games" ? recentFeatHTML(g) : caseHTML(g)).join("")}</div></div>`).join("");
  return `<section class="shelf recentshelf">
      <div class="shelf-head"><h2>${esc(s.title)}</h2><span class="count">${s.items.length}</span><button class="more" data-go="${s.view}" data-shelf="${i}">See all</button></div>
      <div class="shelf-row recent-row">${groups}</div>
    </section>`;
}
