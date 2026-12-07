/* Masterlog front end, part 8p: Masterlog 2.2 achievement hunting (History → Achievements).
   Your hunt list (games you pinned), the games closest to 100%, and the ones you've finished off. Open a game to see
   what's still locked, easiest first (by how many Steam players have it). Progress comes from your linked Steam,
   Xbox and PlayStation accounts; the details of each achievement come from Steam. */
"use strict";

const hunt = { open: null, lists: {} };
const huntPins = () => Array.isArray(state.settings.hunting) ? state.settings.hunting : [];
function setPins(list) {
  state.settings.hunting = list;
  api?.set_pref("hunting", list);
}
/* 0–100, or null when no account tracks it */
function huntProgress(g) {
  const f = factsOf(g);
  if (f.achievements?.total) return { pct: Math.round(f.achievements.done / f.achievements.total * 100), text: `${f.achievements.done} / ${f.achievements.total}`, kind: "ach" };
  if (f.trophies && f.trophies.progress != null) return { pct: +f.trophies.progress || 0, text: `${f.trophies.progress}%${f.trophies.platinum ? " · Platinum" : ""}`, kind: "trophy", plat: !!f.trophies.platinum };
  return null;
}
function huntRowHTML(g, p) {
  const pinned = huntPins().includes(g.name), open = hunt.open === g.name;
  return `<li class="huntrow ${open ? "open" : ""}">
    <span class="hart"><span class="art" data-kind="game" data-id="${g.id}"></span></span>
    <div class="hmain"><button type="button" class="hname linkish" data-hunt="${esc(g.name)}" aria-expanded="${open}">${esc(g.name)}</button>
      <div class="hbar" role="progressbar" aria-valuenow="${p.pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${p.pct}%"></i></div></div>
    <span class="hnum">${esc(p.text)}</span>
    <button type="button" class="ghost small hpin" data-huntpin="${esc(g.name)}" aria-pressed="${pinned}" title="${pinned ? "Take it off your hunt list" : "Add it to your hunt list"}">${pinned ? "Hunting" : "Hunt"}</button>
    ${open ? `<div class="hlist" id="huntList">${huntListHTML(g)}</div>` : ""}
  </li>`;
}
function huntListHTML(g) {
  const d = hunt.lists[g.name];
  if (!d) return `<p class="news-loading"><span class="spinner"></span> Asking Steam…</p>`;
  if (d.error) return `<p class="fine">${esc(d.error)}</p>`;
  const locked = d.items.filter(a => !a.done), done = d.items.length - locked.length;
  if (!locked.length) return `<p class="pair-ok">✓ All ${d.items.length} unlocked.</p>`;
  return `<p class="fine">${locked.length} left of ${d.items.length}, easiest first (the share of Steam players who have each one).${done ? "" : " None unlocked yet."}</p>
    <ul class="achlist">${locked.map(a => `<li>${a.icon ? `<img src="${esc(a.icon)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<i class="achph"></i>`}
      <div><b>${esc(a.name)}</b><small>${a.hidden ? "Hidden until you unlock it" : esc(a.desc || "")}</small></div>
      <span class="rar">${a.rarity != null ? `${a.rarity}%` : ""}</span></li>`).join("")}</ul>`;
}
function huntHTML() {
  const G = state.games.filter(g => g.status !== "Wishlist");
  /* one row per game: two copies of the same game (say Steam and a second store) show once, the further one wins */
  const best = new Map();
  for (const g of G) {
    const p = huntProgress(g); if (!p) continue;
    const k = g.name.toLowerCase().replace(/[™®©]/g, "").replace(/\s+/g, " ").trim(), had = best.get(k);
    if (!had || p.pct > had[1].pct || (p.pct === had[1].pct && p.plat && !had[1].plat)) best.set(k, [g, p]);
  }
  const tracked = [...best.values()];
  if (!tracked.length) return `<div class="welcome"><h1>Achievement hunting</h1><p class="intro">Link Steam, Xbox or PlayStation in Settings → Accounts and your achievements and trophies show up here: what's closest to 100%, what's done, and what's still locked.</p>
    <div class="actions"><button class="primary" data-hunt-accounts>Link accounts</button></div></div>`;
  const pins = huntPins(), byName = new Map(tracked.map(x => [x[0].name, x]));
  const pinned = pins.map(n => byName.get(n)).filter(Boolean);
  const perfect = tracked.filter(([, p]) => p.pct >= 100 || p.plat);
  const close = tracked.filter(([g, p]) => p.pct < 100 && !p.plat && p.pct > 0 && !pins.includes(g.name)).sort((a, b) => b[1].pct - a[1].pct).slice(0, 40);
  const unlocked = tracked.reduce((s, [g]) => s + (factsOf(g).achievements?.done || 0), 0);
  const avg = Math.round(tracked.reduce((s, [, p]) => s + p.pct, 0) / tracked.length);
  const plats = tracked.filter(([, p]) => p.plat).length;
  const list = (title, rows, empty) => `<section class="huntsec"><h3>${title}${rows.length ? ` <span class="count">${rows.length}</span>` : ""}</h3>${rows.length ? `<ul class="huntrows">${rows.map(([g, p]) => huntRowHTML(g, p)).join("")}</ul>` : `<p class="fine">${empty}</p>`}</section>`;
  return `<div class="hunt">
    <dl class="huntstats"><div><dt>games with achievements</dt><dd>${tracked.length}</dd></div><div><dt>achievements unlocked</dt><dd>${unlocked.toLocaleString()}</dd></div><div><dt>average completion</dt><dd>${avg}%</dd></div><div><dt>at 100%${plats ? `, ${plats} platinum${plats > 1 ? "s" : ""}` : ""}</dt><dd>${perfect.length}</dd></div></dl>
    ${list("Your hunt list", pinned, "Press Hunt on any game below to keep it here.")}
    ${list("Closest to 100%", close, "Nothing started yet.")}
    ${perfect.length ? `<details class="huntsec"><summary><h3>Finished off <span class="count">${perfect.length}</span></h3></summary><ul class="huntrows">${perfect.map(([g, p]) => huntRowHTML(g, p)).join("")}</ul></details>` : ""}
  </div>`;
}
async function openHunt(name) {
  hunt.open = hunt.open === name ? null : name;
  render();
  if (!hunt.open || hunt.lists[name]) return;
  const d = await Promise.resolve(api?.achievement_list(name)).catch(e => ({ error: String(e) }));
  hunt.lists[name] = d || { error: "No answer." };
  if (state.view === "hunt" && hunt.open === name) { const box = $("#huntList"); if (box) box.innerHTML = huntListHTML(findByName(name) || { name }); }
}
const findByName = n => state.games.find(g => g.name === n);
document.addEventListener("click", e => {
  const h = e.target.closest("[data-hunt]");
  if (h) return openHunt(h.dataset.hunt);
  const p = e.target.closest("[data-huntpin]");
  if (p) {
    const n = p.dataset.huntpin, pins = huntPins();
    setPins(pins.includes(n) ? pins.filter(x => x !== n) : [...pins, n]);
    toast(pins.includes(n) ? `${n} is off your hunt list.` : `${n} is on your hunt list.`, "ok");
    return render();
  }
  if (e.target.closest("[data-hunt-accounts]")) openSettings(false, "accounts");
});
