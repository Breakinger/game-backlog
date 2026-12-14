/* Masterlog front end, part 8 of 9: deals, source status, events, what's new, coming soon, news.
   The parts load in order as plain scripts and share one global scope (see index.html). */
"use strict";

/* ---------- Deals, prices and countdowns ---------- */
const dealState = { data: null, loading: false, t: 0 };
const PS_CUR = { "en-us": "USD", "en-gb": "GBP", "en-tr": "TRY", "tr-tr": "TRY", "en-ua": "UAH", "uk-ua": "UAH", "en-pl": "PLN", "pl-pl": "PLN",
  "de-de": "EUR", "en-ie": "EUR", "en-cy": "EUR", "en-gr": "EUR", "en-in": "INR", "en-ca": "CAD", "en-au": "AUD", "ru-ru": "RUB", "en-ae": "USD" };
function num(str) {
  const t = String(str || "").replace(/[^\d.,]/g, "");
  if (!t) return null;
  const lastC = t.lastIndexOf(","), lastD = t.lastIndexOf(".");
  const dec = lastC > lastD && t.length - lastC <= 3 ? "," : ".";
  const v = parseFloat(dec === "," ? t.replace(/\./g, "").replace(",", ".") : t.replace(/,/g, ""));
  return isNaN(v) ? null : v;
}
function money(amount, cur) {
  if (amount == null) return "";
  const rates = dealState.data?.rates?.rates || {};
  if (state.settings.money === "GEL" && rates[cur]) return `₾${(amount * rates[cur]).toFixed(2)}`;
  if (amount === 0) return "Free";
  try { return new Intl.NumberFormat("en-US", { style: "currency", currency: cur || "USD", maximumFractionDigits: 2 }).format(amount); }
  catch { return `${amount.toFixed(2)} ${cur || ""}`; }
}
function inGEL(amount, cur) { const r = dealState.data?.rates?.rates || {}; return amount == null ? null : r[cur] ? amount * r[cur] : cur === "USD" ? amount * 2.6 : null; }
function countdown(ts) {
  const sec = ts - Date.now() / 1000;
  if (sec <= 0) return "now";
  const d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}
/* every place you could buy it, cheapest first */
function offersFor(name) {
  const e = dealState.data?.games?.[name];
  if (!e) return [];
  const out = [];
  if (e.steam) out.push({ store: "Steam", price: e.steam.final, was: e.steam.initial, cur: e.steam.currency, off: e.steam.discount, ends: e.steam_ends,
    url: e.appid ? `https://store.steampowered.com/app/${e.appid}` : "", region: true });
  for (const d of e.stores?.deals || []) {
    if (d.store === "Steam" && e.steam) continue;  // your regional Steam price beats CheapShark's U.S. one
    out.push({ store: d.store, price: d.price, was: d.retail, cur: "USD", off: d.savings, url: d.url });
  }
  if (e.eshop && e.eshop.initial) out.push({ store: "Nintendo eShop", price: e.eshop.final, was: e.eshop.initial, cur: e.eshop.currency, off: e.eshop.discount, ends: e.eshop.ends, url: e.eshop_url || "" });
  if (e.ebay && e.ebay.price) out.push({ store: `eBay${e.ebay.condition ? ` (${e.ebay.condition.toLowerCase()})` : ""}`, price: e.ebay.price + (e.ebay.shipping || 0), cur: e.ebay.currency, off: 0, url: e.ebay.url, note: e.ebay.shipping ? "incl. shipping" : "" });
  if (e.ps && e.ps.final) {
    const cur = PS_CUR[state.settings.ps_locale || "en-us"] || "USD";
    const f = /free/i.test(e.ps.final) ? 0 : num(e.ps.final), b = num(e.ps.base);
    if (f != null) out.push({ store: "PlayStation Store", price: f, was: b, cur, off: e.ps.discount ? Math.abs(parseInt(e.ps.discount, 10)) || (b ? Math.round(100 - f / b * 100) : 0) : 0, ends: e.ps.ends, url: e.ps.url });
  }
  if (e.xbox && e.xbox.initial) out.push({ store: "Microsoft Store", price: e.xbox.final, was: e.xbox.initial, cur: e.xbox.currency, off: e.xbox.discount, ends: e.xbox.ends, url: e.xbox.url || "",
    note: e.xbox.title && e.xbox.title.toLowerCase() !== name.toLowerCase() ? e.xbox.title : "" });
  return out.sort((a, b) => (inGEL(a.price, a.cur) ?? 1e9) - (inGEL(b.price, b.cur) ?? 1e9));
}
/* Game Pass: whether a game is in it (console, PC) or leaving it soon */
const gamepassOf = name => dealState.data?.gamepass?.[name] || null;
function gpTag(name) {
  const gp = gamepassOf(name);
  if (!gp) return "";
  const where = [gp.console && "console", gp.pc && "PC"].filter(Boolean).join(" and ");
  return `<span class="gptag ${gp.leaving ? "leaving" : ""}" title="${esc(gp.title || "")}">${gp.leaving ? "Leaving Game Pass soon" : `On Game Pass${where ? ` (${where})` : ""}`}</span>`;
}
function priceTag(g) {
  const o = offersFor(g.name), e = dealState.data?.games?.[g.name];
  const rel = e?.release;
  if (rel?.coming && rel.ts && rel.ts > Date.now() / 1000) return `<span class="pricetag soon" title="Releases ${esc(rel.text || "")}">${countdown(rel.ts)}</span>`;
  if (!o.length) return "";
  const best = o[0], al = alertOf(g.name) ? (alertHit(g.name) ? `<i class="pbell hit" title="At your alert price">${BELL}</i>` : `<i class="pbell" title="Price alert set">${BELL}</i>`) : "";
  if (al) return (best.off > 0 ? `<span class="pricetag sale" title="${esc(best.store)}">${al}<b>-${best.off}%</b>${esc(money(best.price, best.cur))}</span>` : `<span class="pricetag" title="${esc(best.store)}">${al}${esc(money(best.price, best.cur))}</span>`);
  return best.off > 0 ? `<span class="pricetag sale" title="${esc(best.store)}"><b>-${best.off}%</b>${esc(money(best.price, best.cur))}</span>`
    : `<span class="pricetag" title="${esc(best.store)}">${esc(money(best.price, best.cur))}</span>`;
}
function dealSig() {
  const d = dealState.data;
  if (!d) return "";
  return JSON.stringify(Object.entries(d.games || {}).map(([n, e]) => [n, e?.steam?.final, e?.steam?.discount, e?.release?.ts, e?.ps?.final, e?.xbox?.final])) + (d.dlc || []).length + (d.bundles || []).length + Object.keys(d.gamepass || {}).length;
}
async function loadDeals(force) {
  if (!api || dealState.loading) return;
  if (!force && dealState.data && Date.now() - dealState.t < 60 * 1000 && !dealState.data.running) return;
  dealState.loading = true;
  const before = dealSig();
  try { dealState.data = await api.deals(!!force); dealState.t = Date.now(); } catch {}
  dealState.loading = false;
  checkAlerts();
  maybeSaleEvent();
  // redraw only when prices or dates actually changed, and never Home (its prices catch up on the next visit)
  if (dealSig() !== before && state.catalog === "games" && (state.view === "deals" || state.view === "wishlist")) {
    if (state.view === "deals") { const v = $("#view"), y = v.scrollTop; v.innerHTML = dealsHTML(); activateArt(v); v.scrollTop = y; }
    else bgRender();
  }
  if (dealState.data?.running) setTimeout(() => loadDeals(false), 15000);
}
function saleBanner() {
  const s = dealState.data?.sale;
  if (!s) return "";
  return s.live
    ? `<div class="salebanner live"><div><b>${esc(s.name)} is on</b><span>Ends in ${countdown(s.end)} · ${new Date(s.end * 1000).toLocaleDateString(undefined, { month: "long", day: "numeric" })}</span></div><button class="ghost small" id="replaySale">Replay the intro</button></div>`
    : `<div class="salebanner"><div><b>Next big sale: ${esc(s.name)}</b><span>Starts in ${countdown(s.start)} · ${new Date(s.start * 1000).toLocaleDateString(undefined, { month: "long", day: "numeric" })}, until ${new Date(s.end * 1000).toLocaleDateString(undefined, { month: "long", day: "numeric" })}</span></div></div>`;
}
/* ---------- price alerts: tell me when it drops to my price (alerts.py checks after every price check) ---------- */
const BELL = `<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22m7-6V11a7 7 0 0 0-5.5-6.84V3a1.5 1.5 0 0 0-3 0v1.16A7 7 0 0 0 5 11v5l-2 2v1h18v-1z"/></svg>`;
const alertOf = name => (state.settings.price_alerts || {})[name] || null;
const alertHit = name => (dealState.alerts || []).find(h => h.name === name) || null;
function alertHTML(g) {
  const a = alertOf(g.name), hit = alertHit(g.name);
  if (!a) return `<button class="linkish palert-set" data-palert="${esc(g.name)}">${BELL} Alert me at a price…</button>`;
  return `<div class="palert ${hit ? "hit" : ""}" data-palert="${esc(g.name)}" role="button" tabindex="0" title="Change or remove the alert">${BELL}
    ${hit ? `<b>At your price:</b> ${esc(money(hit.price, hit.cur))} at ${esc(hit.store)}` : `Alert at <b>${esc(money(a.price, a.cur))}</b>`}</div>`;
}
function openAlert(name) {
  const a = alertOf(name), best = offersFor(name)[0];
  const curs = [...new Set([a?.cur, best?.cur, "USD", "EUR", "GEL"].filter(Boolean))];
  const guess = a?.price ?? (best ? Math.max(0, Math.floor(best.price * (best.off > 0 ? 0.85 : 0.6))) : "");
  const d = sheetDialog("alertDialog");
  d.innerHTML = `<form method="dialog" class="xbody"><h2>Price alert</h2><p class="muted">${esc(name)}${best ? ` is ${esc(money(best.price, best.cur))} at ${esc(best.store)} right now` : ""}. Masterlog tells you when any store it checks for Deals goes to this price or lower${state.settings.close_to_tray ? ", even from the tray" : ""}.</p>
    <div class="row"><label>Alert me at <input type="number" name="price" min="0" step="0.01" value="${esc(guess)}" required></label>
      <label>Currency <select name="cur">${curs.map(c => `<option ${c === (a?.cur || best?.cur || "USD") ? "selected" : ""}>${c}</option>`).join("")}</select></label></div>
    <div class="row">${a ? `<button value="remove" class="ghost">Remove alert</button>` : ""}<span class="spacer"></span><button value="cancel" class="ghost">Cancel</button><button value="save" class="primary">Save</button></div></form>`;
  d.querySelector("form").addEventListener("submit", async e => {
    const v = e.submitter?.value;
    if (v !== "save" && v !== "remove") return;
    const f = e.target.elements, price = v === "remove" ? null : +f.price.value, cur = f.cur.value;
    const all = { ...(state.settings.price_alerts || {}) };
    if (price == null) delete all[name]; else all[name] = { price, cur };
    state.settings.price_alerts = all;
    const r = await Promise.resolve(api?.set_price_alert(name, price, cur)).catch(() => null);
    if (r?.hits) dealState.alerts = r.hits;
    toast(price == null ? "Alert removed." : alertHit(name) ? `${name} is already at your price.` : `You'll hear when ${name} drops to ${money(price, cur)}.`, "ok");
    bgRender();
  });
  d.showModal(); d.querySelector("input")?.select();
}
async function checkAlerts() {
  const hits = await Promise.resolve(api?.price_alerts?.()).catch(() => null);
  if (!Array.isArray(hits)) return;
  const before = JSON.stringify(dealState.alerts || []);
  dealState.alerts = hits;
  const seen = uiGet("alerts_seen", {}), fresh = hits.filter(h => seen[h.name] !== `${h.price}${h.cur}`);
  if (fresh.length) {
    const h = fresh[0];
    toast(`Price alert: ${h.name} is ${money(h.price, h.cur)} at ${h.store}${fresh.length > 1 ? ` (and ${fresh.length - 1} more)` : ""}.`, "party", { label: "See deals", run: () => { switchCatalog?.("games"); go("deals"); } });
    uiSet("alerts_seen", { ...seen, ...Object.fromEntries(fresh.map(x => [x.name, `${x.price}${x.cur}`])) });
  }
  if (before !== JSON.stringify(hits) && ["deals", "wishlist"].includes(state.view)) bgRender();
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-palert]");
  if (!b || !b.closest("#view, #panel")) return;
  e.stopPropagation(); openAlert(b.dataset.palert);
}, true);
function dealCard(g) {
  const o = offersFor(g.name), best = o[0], e = dealState.data?.games?.[g.name] || {};
  const low = e.stores?.low;
  const alts = o.slice(1, 6).map(x => `<li data-url="${esc(x.url)}"><span>${esc(x.store)}${x.note ? ` <small>${esc(x.note)}</small>` : ""}</span><span>${x.off > 0 ? `<i>-${x.off}%</i> ` : ""}${esc(money(x.price, x.cur))}</span></li>`).join("");
  const ends = best?.ends ? `<span class="ends">Sale ends in ${countdown(best.ends)}</span>` : "";
  const rel = e.release?.coming ? `<span class="ends">${e.release.ts ? `Out in ${countdown(e.release.ts)}` : esc(e.release.text || "Coming soon")}</span>` : "";
  return `<article class="dealcard">
    ${caseHTML(g, { noLabel: true })}
    <div class="dbody"><h3>${esc(g.name)}</h3><p class="muted">${esc(plat(g.platform).label)}${g.format === "Physical" ? " · physical" : ""}</p>
      ${best ? `<div class="best" data-url="${esc(best.url)}"><span class="store">${esc(best.store)}${best.region ? " · your region" : ""}</span>
        <span class="now">${best.off > 0 ? `<b>-${best.off}%</b>` : ""}${esc(money(best.price, best.cur))}</span>${best.off > 0 && best.was ? `<s>${esc(money(best.was, best.cur))}</s>` : ""}</div>` : `<p class="muted">No store price yet.</p>`}
      ${alertHTML(g)}${ends}${rel}${gpTag(g.name)}${low != null ? `<span class="low">All-time low ${esc(money(low, "USD"))}</span>` : ""}
      ${alts ? `<ul class="alts">${alts}</ul>` : ""}
      ${(dealState.data?.links?.[g.name] || []).map(l => `<button class="linkish" data-url="${esc(l.url)}">Search ${esc(l.store)}</button>`).join(" ")}
    </div></article>`;
}
function dealsHTML() {
  const d = dealState.data;
  const wish = state.games.filter(g => g.status === "Wishlist");
  const toggle = `<div class="seg" role="group" aria-label="Currency"><button data-money="native" aria-pressed="${state.settings.money !== "GEL"}">Store prices</button><button data-money="GEL" aria-pressed="${state.settings.money === "GEL"}">₾ GEL</button></div>`;
  const head = `<header class="deals-head"><div><h1>Deals</h1><p class="muted">Your wishlist across Steam (your region), GOG, Humble, Fanatical, Epic and more, the PlayStation Store, the Microsoft Store, Game Pass, and the deal subreddits. ${d?.rates?.date ? `GEL at the ${esc(d.rates.source)} rate of ${new Date(d.rates.date).toLocaleDateString()}.` : ""}</p></div>
    <div class="deals-actions">${toggle}<button class="ghost small" id="dealsRefresh">${d?.running ? `<span class="spinner"></span> Checking prices…` : "Check prices now"}</button></div></header>`;
  if (!d) return `${wishTabs()}<section class="deals">${head}<div class="news-loading"><span class="spinner"></span> Checking prices for your wishlist…</div></section>`;
  const hitNames = new Set((dealState.alerts || []).map(h => h.name));
  const atPrice = wish.filter(g => hitNames.has(g.name));
  const onSale = wish.filter(g => !hitNames.has(g.name) && offersFor(g.name).some(o => o.off > 0));
  const soon = wish.filter(g => d.games[g.name]?.release?.coming).sort((a, b) => (d.games[a.name].release.ts || 9e12) - (d.games[b.name].release.ts || 9e12));
  const waiting = wish.filter(g => !onSale.includes(g) && !soon.includes(g) && !hitNames.has(g.name) && offersFor(g.name).length);
  const onGP = wish.filter(g => gamepassOf(g.name));
  const renames = Object.entries(d.renames || {}).map(([old, h]) => `<li>${esc(old)} → <b>${esc(h.name)}</b> <small>(${h.suggest ? `spotted in ${esc(h.source)}, not on a store yet` : esc(h.source)})</small> <button class="ghost small" data-rename="${esc(old)}">Rename</button></li>`).join("");
  const subs = (d.subs || []).slice(0, 30).map(p => `<article class="nitem" data-url="${esc(p.url)}" tabindex="0">${p.thumb ? `<div class="nthumb"><img alt="" loading="lazy" referrerpolicy="no-referrer" src="${esc(p.thumb)}" onerror="this.parentNode.classList.add('none')"></div>` : ""}
      <div class="ntext"><div class="ntags"><span class="ngame">${esc(p.game)}</span>${p.owned ? `<span>You own it</span>` : ""}${p.flair ? `<span class="nflair">${esc(p.flair)}</span>` : ""}</div><h3>${esc(p.title)}</h3>
      <div class="nmeta"><span class="nsrc">${esc(p.source)}</span><span>${esc(ago(p.date))}</span>${p.domain ? `<span>${esc(p.domain)}</span>` : ""}</div>${p.link ? `<button class="linkish" data-url="${esc(p.link)}">Go to the deal</button>` : ""}</div></article>`).join("");
  const dlc = (d.dlc || []).map(x => `<li data-url="${esc(x.url)}">${x.art ? `<img alt="" loading="lazy" src="${esc(x.art)}">` : ""}<div><b>${esc(x.name)}</b><small>${esc(x.game || "")}${x.wishlisted ? " · on your Steam wishlist" : ""}</small>${x.alt ? `<small class="altstore" data-url="${esc(x.alt.url)}">Cheaper at ${esc(x.alt.store)}: ${esc(money(x.alt.price, "USD"))}</small>` : ""}</div><span><i>-${x.price.discount}%</i> ${esc(money(x.price.final, x.price.currency))}</span></li>`).join("");
  const bundles = (d.bundles || []).map(b => `<li data-url="${esc(b.url)}"><div><b>${esc(b.name)}</b><small>${esc(b.store)} · has ${esc(b.game)}${b.owned ? " (you own it)" : ""}${b.count ? ` · ${b.count} items` : ""}${b.ends ? ` · ends in ${countdown(b.ends)}` : ""}</small></div><span class="ghost small">Open</span></li>`).join("");
  const sec = (title, sub, list) => list.length ? `<section class="dsec"><h2>${title}</h2>${sub ? `<p class="muted">${sub}</p>` : ""}<div class="dgrid">${list.map(dealCard).join("")}</div></section>` : "";
  return `${wishTabs()}<section class="deals">${head}${saleBanner()}
    ${renames ? `<section class="dsec"><h2>Official titles found</h2><ul class="renames">${renames}</ul></section>` : ""}
    ${sec("At your price", "Price alerts you set that came true. Click the bell to change or remove one.", atPrice)}
    ${sec("On sale now", "Cheapest place first. Prices from PC stores other than Steam are in U.S. dollars.", onSale)}
    ${sec("Coming out", "Counting down to release.", soon)}
    ${sec("On Game Pass", "Wishlist games you can play with a Game Pass subscription right now, no purchase needed.", onGP)}
    ${dlc ? `<section class="dsec"><h2>DLC on sale</h2><p class="muted">For your Steam games and DLC on your Steam wishlist, minus DLC you've marked as owned.</p><ul class="dlcsale">${dlc}</ul></section>` : ""}
    ${bundles ? `<section class="dsec"><h2>In a bundle right now</h2><p class="muted">Humble Bundle bundles that include a game on your wishlist (or DLC territory for games you own).</p><ul class="dlcsale bundles">${bundles}</ul></section>` : ""}
    ${subs ? `<section class="dsec"><h2>Spotted on the deal subreddits</h2><p class="muted">r/GameDeals, r/PS5Deals, r/PS4Deals, r/NintendoSwitchDeals and r/FreeGameFindings: wishlist games, and DLC or editions for games you own. Amazon and eBay deals usually show up here.</p><div class="news-grid">${subs}</div></section>` : ""}
    ${sec("Waiting for a sale", d.sale && !d.sale.live ? `Full price for now. The ${esc(d.sale.name)} starts in ${countdown(d.sale.start)}.` : "Full price for now.", waiting)}
    ${!onSale.length && !soon.length && !waiting.length && !d.running ? `<p class="muted">No prices yet. Wishlist games need a Steam, PlayStation Store, Microsoft Store or PC store listing to be priced.</p>` : ""}
  </section>`;
}
/* the big seasonal Steam sale: a one-time celebration when it starts */
function maybeSaleEvent(force) {
  const s = dealState.data?.sale;
  if (!s || !s.live) return;
  if (!force && uiGet("sale_seen") === s.id) return;
  uiSet("sale_seen", s.id);
  const el = document.createElement("div");
  el.className = "saleevent"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", s.name);
  const tags = Array.from({ length: 34 }, (_, i) => `<i style="--x:${Math.random() * 100}%;--d:${(Math.random() * 2.4).toFixed(2)}s;--r:${Math.round(Math.random() * 60 - 30)}deg;--s:${(0.7 + Math.random() * 0.8).toFixed(2)}">-${[10, 20, 25, 33, 40, 50, 60, 67, 75, 80, 90][i % 11]}%</i>`).join("");
  el.innerHTML = `<div class="rain">${tags}</div><div class="sale-card"><small>It's here</small><h1>${esc(s.name)}</h1>
    <p>Until ${new Date(s.end * 1000).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })} · ends in ${countdown(s.end)}</p>
    <button class="primary" id="saleGo">See what's on sale</button><button class="ghost" id="saleClose">Later</button></div>`;
  document.body.append(el);
  try { FX.play.notify(); setTimeout(() => FX.play.save(), 420); } catch {}
  requestAnimationFrame(() => el.classList.add("in"));
  const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 600); };
  el.querySelector("#saleClose").addEventListener("click", close);
  el.querySelector("#saleGo").addEventListener("click", () => { close(); if (state.catalog !== "games") switchCatalog("games"); go("deals"); });
  el.addEventListener("keydown", e => { if (e.key === "Escape") close(); });
  el.querySelector("#saleGo").focus();
}
async function pollRenames() {
  if (!api) return;
  let list = [];
  try { list = await api.renamed(); } catch {}
  for (const r of list || []) {
    toast(`Official title: "${r.old}" is now "${r.new}" (from ${r.source}).`, "ok", { label: "Undo", run: async () => {
      const res = await api.undo_rename(r.old, r.new, r.row);
      toast(res?.error ? res.error : `Back to "${r.old}".`, res?.error ? "err" : "ok"); sync(true);
    } });
    sync(true);
  }
}

/* ---------- Settings → Source status: which outside sites answered lately ---------- */
function agoShort(ts) {
  if (!ts) return "never";
  const s = Date.now() / 1000 - ts, n = (v, u) => `${v} ${u}${v === 1 ? "" : "s"}`;
  return s < 90 ? "just now" : s < 3600 ? `${n(Math.round(s / 60), "minute")} ago` : s < 86400 ? `${n(Math.round(s / 3600), "hour")} ago` : `${n(Math.round(s / 86400), "day")} ago`;
}
function forShort(ts) { return agoShort(ts).replace(/ ago$/, "").replace(/^just now$/, "a moment"); }
async function paintHealth() {
  const r = await Promise.resolve(api?.sources_health?.()).catch(() => null);
  const list = r?.sources || [];
  const bad = list.filter(x => x.status === "failing"), hmm = list.filter(x => x.status === "trouble");
  $("#healthSum").innerHTML = !list.length ? `<span class="hs ok">Nothing checked yet. Use the app for a bit and come back.</span>`
    : bad.length ? `<span class="hs bad">${bad.length} not working for over a day</span>${hmm.length ? `<span class="hs warn">${hmm.length} had trouble recently</span>` : ""}`
    : hmm.length ? `<span class="hs warn">${hmm.length} had trouble recently; usually that sorts itself out</span>` : `<span class="hs ok">Everything answered the last time it was asked</span>`;
  $("#healthList").innerHTML = list.map(x => `<li class="h-${x.status}"><i class="hdot" aria-hidden="true"></i><div><b>${esc(x.name)}</b>${x.what ? `<small>${esc(x.what)}</small>` : ""}</div>
    <div class="hstate">${x.status === "ok" ? `Worked ${esc(agoShort(x.ok_t))}` : x.status === "stale" ? `<span>Failed ${esc(agoShort(x.fail_t))}, not tried since</span><small>${esc(x.err || "")}</small>` : `<span>${x.status === "failing" ? "Not working" : "Trouble"} for ${esc(forShort(x.since))}</span><small>${esc(x.err || "")}</small>${x.ok_t ? `<small>Last worked ${esc(agoShort(x.ok_t))}</small>` : ""}`}</div></li>`).join("");
  $("#settingsBtn")?.classList.toggle("alert", !!r?.alert);
}
async function checkHealthDot() {
  const r = await Promise.resolve(api?.sources_health?.()).catch(() => null);
  const b = $("#settingsBtn");
  if (b) { b.classList.toggle("alert", !!r?.alert); b.title = r?.alert ? "Settings · a source has stopped working (see Source status)" : "Settings"; }
}

/* ---------- Events on Home, like Steam's big banner: showcases, The Game Awards and sales, live or starting soon ---------- */
const eventState = { data: null, t: 0, i: 0, opened: new Set() };   // opened: events you took from the strip into the section with Details
const PARTICLES = { winter: 18, autumn: 14, spring: 14, halloween: 10, tga: 16, summer: 8 };
async function loadEvents(force) {
  if (!api?.events) return;
  if (!force && eventState.data && Date.now() - eventState.t < 10 * 60 * 1000) return fillEvents();
  const d = await Promise.resolve(api.events(followNames())).catch(() => null);
  if (!d) return;
  d.events = visibleEvents(d.events || []);
  eventState.data = d; eventState.t = Date.now();
  fillEvents();
  if ((!d.checked || d.reading) && !loadEvents.retry) { loadEvents.retry = true; setTimeout(() => loadEvents(true), 25000); }   // a fresh look is still running
}
function eventWhen(e) {
  const local = new Date(e.start * 1000);
  const opts = e.timed ? { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" } : { weekday: "long", day: "numeric", month: "long" };
  const when = local.toLocaleString(undefined, opts);
  if (e.state === "live") return e.sale ? `On now · ends in ${countdown(e.end)}` : `Live now · started ${new Date(e.start * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
  if (e.state === "ended") return "Just ended · watch the replay";
  return `${when}${e.timed ? " your time" : ""} · in ${countdown(e.start)}`;
}
function eventSide(e) {
  if (e.series === "tga") {
    const y = (gotyState.data?.years || []).find(y => y.year === new Date(e.start * 1000).getUTCFullYear() || y.year === new Date(e.start * 1000).getUTCFullYear() - 0);
    const noms = y?.tga?.nominees || [];
    if (!noms.length) return "";
    return `<div class="ev-noms"><h5>Game of the Year nominees</h5><div class="ev-nomrow">${noms.map(n => {
      const m = rankMatch(n), g = m && m.via !== "collection" ? m.g : null;
      return `<button type="button" class="ev-nom" ${g ? `data-open="${g.id}" data-kind="game"` : `data-url="https://store.steampowered.com/search/?term=${encodeURIComponent(n)}"`} title="${esc(n)}${g ? "" : " · find it on Steam"}">
        <div class="art ${g ? "" : "virtual"}" ${g ? `data-kind="game" data-id="${g.id}"` : `data-vname="${esc(n)}"`}>${g ? "" : `<span>${esc(n)}</span>`}</div><b>${esc(n)}</b></button>`;
    }).join("")}</div></div>`;
  }
  if (e.sale) {
    const row = saleSide(e);
    if (row) return row;
    const on = Object.values(dealState.data?.games || {}).filter(x => x?.steam?.discount > 0).length;
    const spots = [[4, 18, -8], [30, 2, 6], [56, 26, -4], [16, 58, 9], [44, 62, -10], [72, 54, 5]];
    return `<div class="ev-tags" aria-hidden="true">${["-90%", "-75%", "-50%", "-33%", "-60%", "-20%"].map((t, i) => `<i style="left:${spots[i][0]}%;top:${spots[i][1]}%;transform:rotate(${spots[i][2]}deg)">${t}</i>`).join("")}</div>${on ? `<p class="ev-onsale"><b>${on}</b> of your wishlist games are discounted right now</p>` : ""}`;
  }
  return `<div class="ev-glyph" aria-hidden="true"></div>`;
}
function eventCard(e, i) {
  const btns = [
    ...(e.watch || []).map(([l, u]) => `<button type="button" class="${e.state === "live" ? "primary" : "ghost"} ev-btn" data-url="${esc(u)}">${e.state === "ended" ? "Replay on" : "Watch on"} ${esc(l)}</button>`),
    ...(e.links || []).map(([l, u]) => `<button type="button" class="ghost ev-btn" data-url="${esc(u)}">${esc(l)}</button>`),
    e.sale ? `<button type="button" class="ghost ev-btn" data-evdeals>Your wishlist deals</button>` : remindBtn(e),
    e.url ? `<button type="button" class="linkish ev-src" data-url="${esc(e.url)}" title="${esc(e.headline || "")}">Announced on ${esc(e.source || "the news")}</button>` : "",
  ].join("");
  const n = PARTICLES[e.theme] || 0;
  return `<article class="ev ev-${esc(e.theme)} st-${e.state} ${e.art ? "has-art" : ""}" data-ev="${esc(e.id)}" aria-roledescription="slide">
    ${e.art ? `<div class="ev-art" aria-hidden="true"><img alt="" decoding="async" referrerpolicy="no-referrer" src="${esc(e.art)}"></div>` : ""}
    ${n ? `<div class="ev-fx" aria-hidden="true">${Array.from({ length: n }, (_, k) => `<i style="--k:${k};--x:${(k * 53) % 100}%;--d:${(k * 0.7) % 6}s"></i>`).join("")}</div>` : ""}
    <div class="ev-main">
      <div class="ev-kicker">${e.state === "live" ? `<span class="ev-live"><i></i>LIVE</span>` : e.state === "ended" ? `<span class="ev-ended">Ended</span>` : `<span class="ev-soon">Coming up</span>`}<span>${esc(e.kind)}</span></div>
      <h2 class="ev-title">${esc(e.title)}</h2>
      <p class="ev-when" data-evwhen="${i}">${esc(eventWhen(e))}</p>
      ${e.note ? `<p class="ev-note">${esc(e.note)}</p>` : ""}
      <div class="ev-actions">${btns}</div>
    </div>
    <div class="ev-side">${eventSide(e)}</div>
  </article>`;
}
/* a section that redraws itself (events, what's new, Game of the Year) keeps keyboard and controller focus where it was */
function keepFocus(box, redraw) {
  const a = document.activeElement, inside = box && a && box.contains(a);
  const idx = inside ? [...box.querySelectorAll(NAV_SEL)].indexOf(a) : -1;
  redraw();
  if (inside && !box.contains(document.activeElement)) {
    const items = [...box.querySelectorAll(NAV_SEL)];
    (items[idx] || items[0])?.focus({ preventScroll: true });
  }
}
function fillEvents() { keepFocus($("#eventsHome"), fillEventsNow); }
/* the Events section shows every event except the ones the strip at the top already shows, so each is on Home once */
function homeEvents() {
  const strip = new Set(remindShown().map(e => e.id));
  return (eventState.data?.events || []).filter(e => !strip.has(e.id));
}
function fillEventsNow() {
  const box = $("#eventsHome");
  if (!box) return;
  const list = homeEvents();
  fillRemind(); fillSeason();
  if (!list.length) { box.hidden = true; box.innerHTML = ""; return; }
  box.hidden = false;
  eventState.i = Math.min(eventState.i, list.length - 1);
  box.innerHTML = `<div class="ev-head"><h2>Events</h2><span class="ev-count">${list.filter(e => e.state === "live").length ? `${list.filter(e => e.state === "live").length} live now` : `${list.length} coming up`}</span></div>
    <div class="ev-car">
      ${list.length > 1 ? `<button type="button" class="wn-arrow prev ev-arrow" data-evstep="-1" aria-label="Previous event"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></button>` : ""}
      <div class="ev-track" style="--i:${eventState.i}">${list.map(eventCard).join("")}</div>
      ${list.length > 1 ? `<button type="button" class="wn-arrow next ev-arrow" data-evstep="1" aria-label="Next event"><svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg></button>` : ""}
    </div>
    ${list.length > 1 ? `<div class="ev-dots">${list.map((e, i) => `<button type="button" class="${i === eventState.i ? "on" : ""}" data-evgo="${i}" aria-label="${esc(e.title)}"></button>`).join("")}</div>` : ""}`;
  box.querySelectorAll(".ev").forEach(el => fxObserver.observe(el));
  // official art that doesn't load leaves the event's own colours
  box.querySelectorAll(".ev-art img").forEach(img => img.addEventListener("error", () => { img.closest(".ev")?.classList.remove("has-art"); img.parentElement.remove(); }, { once: true }));
  activateArt(box); loadVirtualArt(box);
  eventsTick();
}
function eventGo(i) {
  const list = homeEvents(), box = $("#eventsHome");
  if (!box || !list.length) return;
  eventState.i = (i + list.length) % list.length;
  box.querySelector(".ev-track")?.style.setProperty("--i", eventState.i);
  box.querySelectorAll(".ev-dots button").forEach((b, k) => b.classList.toggle("on", k === eventState.i));
}
/* countdowns stay current while Home is open; the banner turns to the next event every 12 seconds unless you're on it */
function eventsTick() {
  clearInterval(eventsTick.t);
  eventsTick.t = setInterval(() => {
    const box = $("#eventsHome");
    if (!box || box.hidden || document.hidden) { if (!box) clearInterval(eventsTick.t); return; }
    const list = homeEvents(), all = eventState.data?.events || [];
    box.querySelectorAll("[data-evwhen]").forEach(p => { const e = list[+p.dataset.evwhen]; if (e) p.textContent = eventWhen(e); });
    const now = Date.now() / 1000;
    if (all.some(e => (e.state === "soon" && now >= e.start) || (e.state === "live" && now >= e.end))) loadEvents(true);
    eventsTick.n = (eventsTick.n || 0) + 1;
    if (list.length > 1 && eventsTick.n % 4 === 0 && !box.matches(":hover, :focus-within")) eventGo(eventState.i + 1);
  }, 3000);
}

/* ---------- What's New on Home, like Steam's: updates and events for the games you have ---------- */
async function fillWhatsNew() {
  let box = $("#whatsNew");
  if (!box || !api) return;
  let d = newsState.data.yours;
  if (!d || Date.now() - d.t > 10 * 60 * 1000) {
    try { d = { ...(await api.news_section("yours")), t: Date.now() }; newsState.data.yours = d; } catch { return; }
  }
  box = $("#whatsNew");   // home may have been redrawn while the news loaded
  if (!box) return;
  const cutoff = Date.now() / 1000 - 21 * 86400;
  const rank = { major: 0, release: 0, update: 1, minor: 2, news: 3 };
  for (const i of d.items || []) if (i.major) i.kind = "major";      // Steam's MAJOR UPDATE and expansions lead the row
  const seen = new Set();
  const items = (d.items || []).filter(i => (i.date >= cutoff || i.upcoming) && (i.kind !== "news" || i.thumb) && i.status !== "Wishlist")
    .sort((a, b) => (rank[a.kind] ?? 3) - (rank[b.kind] ?? 3) || b.date - a.date)
    .filter(i => { if (seen.has(i.game + i.kind)) return false; seen.add(i.game + i.kind); return true; }).slice(0, 16)
    .sort((a, b) => (b.upcoming ? b.start : b.date) - (a.upcoming ? a.start : a.date));
  if (!items.length) { box.hidden = true; return; }
  box.hidden = false;
  // newest on the left; the arrows page through to older ones, three or four at a time
  box.innerHTML = `<div class="wn-head"><h2>What's new</h2><span class="wn-count">${items.length} updates in the last three weeks</span><button class="ghost small" data-catalog-go="news">All updates</button></div>
    <div class="wn-car">
      <button type="button" class="wn-arrow prev" data-wn="-1" aria-label="Newer updates" title="Newer" disabled><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></button>
      <div class="wn-row">${items.map(i => `<article class="wn" data-url="${esc(i.url || "")}" tabindex="0">
        <div class="wn-art">${i.thumb ? `<img alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(i.thumb)}">` : `<span>${esc(i.game)}</span>`}<span class="wn-kind k-${i.major ? "big" : esc(i.kind || "news")}">${esc(kindLabel(i))}</span></div>
        <div class="wn-text"><h3>${esc(i.title)}</h3>
        <small><b>${esc(i.game)}</b><span>${esc(i.upcoming && i.start ? `starts ${fmtDateTime(i.start)}` : ago(i.date))}</span></small></div></article>`).join("")}</div>
      <button type="button" class="wn-arrow next" data-wn="1" aria-label="Older updates" title="Older"><svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg></button>
    </div>`;
  const row = box.querySelector(".wn-row");
  const paint = () => {
    const max = row.scrollWidth - row.clientWidth - 2;
    box.querySelector(".wn-arrow.prev").disabled = row.scrollLeft <= 2;
    box.querySelector(".wn-arrow.next").disabled = row.scrollLeft >= max;
  };
  row.addEventListener("scroll", () => { cancelAnimationFrame(paint.f); paint.f = requestAnimationFrame(paint); }, { passive: true });
  box.querySelectorAll(".wn-arrow").forEach(b => b.addEventListener("click", () => {
    row.scrollBy({ left: +b.dataset.wn * row.clientWidth, behavior: "smooth" });
    try { FX.play.move(); } catch {}
  }));
  requestAnimationFrame(paint);
}

/* ---------- Coming soon: release dates for your wishlist ---------- */
function soonShellHTML() {
  return `${wishTabs()}<section class="news soon"><header class="news-head"><h1>Coming soon</h1><p class="muted">Release dates for the games on your wishlist, soonest first, with a countdown. Dates come from Steam, or IGDB for console games.</p></header>
    <div id="soonBody"><p class="news-loading"><span class="spinner"></span> Checking release dates…</p></div></section>`;
}
async function fillSoon() {
  if (!api) return;
  if (!dealState.data || Date.now() - dealState.t > 5 * 60 * 1000) { try { dealState.data = await api.deals(false); dealState.t = Date.now(); } catch {} }
  const box = $("#soonBody");
  if (!box || state.view !== "soon") return;
  const d = dealState.data || { games: {} }, now = Date.now() / 1000;
  const wish = collapse(state.games.filter(g => g.status === "Wishlist"));
  const rows = wish.map(g => ({ g, r: d.games?.[g.name]?.release })).filter(x => x.r && (x.r.coming || (x.r.ts && now - x.r.ts < 30 * 86400)));
  const out = rows.filter(x => x.r.ts && x.r.ts <= now).sort((a, b) => b.r.ts - a.r.ts);
  const dated = rows.filter(x => x.r.ts && x.r.ts > now).sort((a, b) => a.r.ts - b.r.ts);
  const vague = rows.filter(x => !x.r.ts).sort((a, b) => (a.r.text || "~").localeCompare(b.r.text || "~"));
  const groups = new Map();
  for (const x of dated) {
    const days = (x.r.ts - now) / 86400, dt = new Date(x.r.ts * 1000);
    const key = days < 7 ? "This week" : days < 31 ? "This month" : dt.toLocaleDateString(undefined, { month: "long", year: "numeric" });
    (groups.get(key) || groups.set(key, []).get(key)).push(x);
  }
  const card = ({ g, r }) => {
    const days = r.ts ? Math.ceil((r.ts - now) / 86400) : null;
    const when = r.ts ? new Date(r.ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : (r.text || "To be announced");
    const pill = r.ts ? (r.ts <= now ? `<span class="spill out">Out now</span>` : days <= 1 ? `<span class="spill hot">${countdown(r.ts)}</span>` : `<span class="spill">${days} days</span>`) : `<span class="spill vague">${esc(r.text || "TBA")}</span>`;
    return `<button class="sitem" data-open="${g.id}" data-kind="game"><div class="sart"><div class="art" data-kind="game" data-id="${g.id}"></div></div>
      <div class="stext"><b>${esc(g.name)}</b><small>${esc(plat(g.platform).label)}${g.priority ? ` · ${esc(g.priority)}` : ""}</small><span class="swhen">${esc(when)}</span></div>${pill}</button>`;
  };
  const sec = (title, list) => list.length ? `<section class="sgroup"><h2>${esc(title)}</h2><div class="slist">${list.map(card).join("")}</div></section>` : "";
  box.innerHTML = rows.length ? [sec("Just out", out), ...[...groups].map(([k, l]) => sec(k, l)), sec("Dates still to come", vague)].join("")
    : `<p class="muted">${d.running ? "Still checking release dates; this fills in over the next minute." : "Nothing on your wishlist has a release date coming up."}</p>`;
  activateArt(box);
  if (d.running) setTimeout(() => { if (state.view === "soon") { dealState.t = 0; fillSoon(); } }, 15000);
}

/* ---------- News ---------- */
const NEWS_INFO = {
  breaking: "The gaming press, newest first. Outlets picks which ones, or adds your own.",
  yours: "Patches, major updates and news for the games you're playing, own and want.",
  leaks: "Posts from the subreddits you follow, newest first. Comments stay on Reddit.",
};
const KIND_LABEL = { major: "Update", update: "Update", minor: "Patch", release: "Release", dlc: "DLC", news: "News" };
// "Major update" / "Major expansion" only where Steam itself says so (and never for supporter or cosmetic packs: info.major_label)
const kindLabel = i => i.major || KIND_LABEL[i.kind] || i.kind || "News";
const newsState = { data: {}, source: {}, loading: {}, seen: {}, kind: "all" };
/* small things to remember between runs (what you've seen), kept in Masterlog's settings */
function uiGet(k, d) { return (state.settings.ui_state || {})[k] ?? d; }
function uiSet(k, v) {
  state.settings.ui_state = { ...(state.settings.ui_state || {}), [k]: v };
  clearTimeout(uiSet.t); uiSet.t = setTimeout(() => api?.set_pref("ui_state", state.settings.ui_state), 500);
}
function newsShellHTML(sec) {
  return `<section class="news" data-sec="${sec}"><header class="news-head"><div><h1>${esc(TABS.news.find(t => t[0] === sec)?.[1] || "News")}</h1><p class="muted">${esc(NEWS_INFO[sec] || "")}</p></div>
    <div class="news-acts">${sec === "breaking" ? `<button class="ghost small" id="outletsOpen">Outlets</button>` : ""}${sec === "leaks" ? `<button class="ghost small" id="subsOpen">Subreddits</button><button class="ghost small" id="redditOpen" title="Your subreddits in a Reddit window, like a browser. Sign in there once if Reddit keeps saying no.">Open Reddit</button>` : ""}<button class="ghost small" id="newsRefresh">Refresh</button></div></header>
    <div class="news-filter" id="newsFilter"></div><div id="newsBody"><div class="news-loading"><span class="spinner"></span> Loading the latest…</div></div></section>`;
}
async function loadNews(sec, force) {
  const have = newsState.data[sec];
  if (have) paintNews(sec);
  if (!api || newsState.loading[sec] || (!force && have && Date.now() - have.t < 5 * 60 * 1000)) return;
  newsState.loading[sec] = true;
  try {
    const r = await api.news_section(sec);
    newsState.data[sec] = { ...r, t: Date.now() };
  } catch (e) { newsState.data[sec] = { items: have?.items || [], errors: [String(e)], t: Date.now() }; }
  newsState.loading[sec] = false;
  if (state.catalog === "news" && state.view === sec) paintNews(sec);
  if (sec === "yours" && newsState.data.yours?.pending) setTimeout(() => { if (state.catalog === "news" && state.view === "yours") loadNews("yours", true); }, 20000);
}
// the Reddit window (Open Reddit) read posts: show them
window.leaksFromWindow = () => { if (newsState.data.leaks) newsState.data.leaks.t = 0; loadNews("leaks", true); };
/* each subreddit keeps its own color: the order you follow them in, so the first few never clash */
const SUB_COLORS = ["#2EC4B6", "#B388FF", "#FF9F43", "#5BD38A", "#FF6FB5", "#4FC3F7", "#E0C341", "#9CCC65", "#F78C6B", "#7986CB"];
function subColor(source) {
  const name = (source || "").replace(/^r\//, "").toLowerCase();
  const i = leakSubs().findIndex(s => s.sub.toLowerCase() === name);
  if (i >= 0) return SUB_COLORS[i % SUB_COLORS.length];
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return SUB_COLORS[h % SUB_COLORS.length];
}
/* Leaks and rumors: one compact row per post, no pictures (they open with the post) */
function leakRowHTML(it, seenBefore) {
  const fresh = seenBefore && it.date > seenBefore;
  const spoil = it.spoiler && state.settings.leaks_blur !== false ? " spoiler" : "";
  const flair = it.flair ? `<span class="nflair f-${esc(it.kind || "other")}">${esc(it.flair)}</span>` : "";
  return `<article class="nitem nrow${spoil}${fresh ? " fresh" : ""}" data-read="${esc(it.url || "")}" tabindex="0" style="--sub:${subColor(it.source)}">
    <span class="nsub">${esc(it.source || "")}</span>
    <div class="nrmain"><div class="ntags">${fresh ? `<span class="nnew">New</span>` : ""}${flair}${spoil ? `<span class="nflair sp">Spoiler · click to reveal</span>` : ""}</div><h3>${esc(it.title)}</h3></div>
    <div class="nrmeta"><span>${esc(ago(it.date))}</span>${it.domain ? `<span>${esc(it.domain)}</span>` : ""}${it.link ? `<button class="linkish" data-url="${esc(it.link)}">Open the source</button>` : ""}</div></article>`;
}
function newsItemHTML(it, lead, sec, seenBefore) {
  const fresh = seenBefore && it.date > seenBefore;
  const kind = sec !== "leaks" && (it.major || it.kind && it.kind !== "news") ? `<span class="nk k-${it.major ? "big" : esc(it.kind)}">${esc(kindLabel(it))}</span>` : "";
  const flair = it.flair ? `<span class="nflair${sec === "leaks" ? " f-" + esc(it.kind || "other") : ""}">${esc(it.flair)}</span>` : "";
  const game = it.game ? `<span class="ngame">${esc(it.game)}</span>` : "";
  const when = it.upcoming && it.start ? `Starts ${fmtDateTime(it.start)}` : ago(it.date);
  const spoil = it.spoiler && !(sec === "leaks" && state.settings.leaks_blur === false) ? " spoiler" : "";
  const leaks = sec === "leaks";
  const meta = `<div class="nmeta"><span class="nsrc">${esc(it.source)}</span><span>${esc(when)}</span>${it.comments != null && !leaks ? `<span>${it.comments} comments</span>` : ""}${it.domain ? `<span>${esc(it.domain)}</span>` : ""}</div>`;
  const thumb = it.thumb ? `<div class="nthumb"><img alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(it.thumb)}" onerror="this.parentNode.classList.add('none')"></div>` : `<div class="nthumb none"><span>${esc((it.source || "").replace(/^r\//, ""))}</span></div>`;
  const open = leaks ? `data-read="${esc(it.url || "")}"` : `data-url="${esc(it.url || "")}"`;
  return `<article class="nitem${lead ? " lead" : ""}${spoil}${fresh ? " fresh" : ""}" ${open} tabindex="0">
    ${thumb}<div class="ntext"><div class="ntags">${fresh ? `<span class="nnew">New</span>` : ""}${game}${kind}${flair}${spoil ? `<span class="nflair sp">Spoiler · click to reveal</span>` : ""}</div>
    <h3>${esc(it.title)}</h3>${it.summary && (lead || !leaks) ? `<p>${esc(it.summary)}</p>` : ""}${meta}
    ${it.link ? `<button class="linkish" data-url="${esc(it.link)}">Open the source</button>` : ""}</div></article>`;
}
function paintNews(sec) {
  const d = newsState.data[sec], body = $("#newsBody"), filt = $("#newsFilter");
  if (!d || !body) return;
  const leaks = sec === "leaks";
  const pool = leaks ? leakItems(d) : d.items;
  const srcs = [...new Set(pool.map(i => sec === "yours" ? i.game : i.source))].filter(Boolean);
  const pick = newsState.source[sec] || "All";
  const chips = srcs.length > 1 ? ["All", ...srcs.slice(0, sec === "yours" ? 18 : 12)].map(x => `<button class="chip ${x === pick ? "on" : ""}${leaks && x !== "All" ? " subchip" : ""}" data-nsrc="${esc(x)}"${leaks && x !== "All" ? ` style="--sub:${subColor(x)}"` : ""}>${esc(x === "All" && leaks ? "All subreddits" : x)}</button>`).join("") : "";
  const kpick = newsState.kind;
  if (filt) filt.innerHTML = leaks ? `<div class="kchips">${LEAK_KINDS.map(([k, l]) => `<button class="chip k-${k} ${k === kpick ? "on" : ""}" data-nkind="${k}">${l}</button>`).join("")}</div>${chips ? `<span class="fsep"></span>${chips}` : ""}` : chips;
  const items = pool.filter(i => (pick === "All" || (sec === "yours" ? i.game : i.source) === pick) && (!leaks || kpick === "all" || i.kind === kpick));
  const seenBefore = newsState.seen[sec] || 0;
  const blocked = (d.errors || []).filter(e => / blocked$/.test(e)).map(e => e.split(":")[0]);
  const other = (d.errors || []).filter(e => !/ blocked$/.test(e)).map(e => e.split(":")[0]);
  const again = d.retry ? `at ${new Date(d.retry * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : "in a few minutes";
  const errs = (blocked.length ? `<p class="fine nerr">Reddit isn't letting Masterlog read ${esc(blocked.join(", "))} right now. It tries again ${again}.${d.why ? `<br><span class="muted">What Reddit said: ${esc(d.why)}</span>` : ""}</p>`
    + `<p class="fine nerr"><button class="primary small" id="redditOpen2">Open Reddit in Masterlog</button> Your subreddits open in a Reddit window, and their posts appear here as soon as they show there. Signing in to Reddit in that window once usually stops the blocks for good.</p>` : "")
    + (other.length ? `<p class="fine nerr">Couldn't reach ${esc(other.join(", "))} just now. Showing the rest.</p>` : "");
  const hidden = leaks ? d.items.length - pool.length : 0;
  const hid = hidden ? `<p class="fine nhid">${hidden} ${hidden === 1 ? "post" : "posts"} with flairs you've turned off (discussion and the like) are hidden. <button class="linkish" id="subsOpen2">Choose flairs</button></p>` : "";
  if (!items.length) {
    body.innerHTML = errs + `<p class="muted news-empty">${sec === "yours" && d.pending ? "Fetching news for your games. This fills in over the next minute." : leaks && !(d.subs || []).length ? "You're not following any subreddits. Press Subreddits to add some." : "Nothing here yet."}</p>` + hid;
    return;
  }
  if (leaks) {
    body.innerHTML = errs + `<div class="news-rows">${items.slice(0, 150).map(i => leakRowHTML(i, seenBefore)).join("")}</div>` + hid;
    newsState.seen[sec] = Math.max(seenBefore, ...items.map(i => i.date || 0));
    uiSet("news_seen", newsState.seen);
    return;
  }
  const lead = items.find(i => i.thumb) || items[0];
  const rest = items.filter(i => i !== lead);
  body.innerHTML = errs + `<div class="news-grid">${newsItemHTML(lead, true, sec, seenBefore)}${rest.slice(0, 90).map(i => newsItemHTML(i, false, sec, seenBefore)).join("")}</div>` + hid;
  newsState.seen[sec] = Math.max(seenBefore, ...items.map(i => i.date || 0));
  uiSet("news_seen", newsState.seen);
}
function fmtDateTime(ts) {
  return new Date(ts * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
async function checkNewsDot() {
  if (!api || state.catalog === "news") return;
  let dot = false;
  for (const sec of ["yours", "leaks"]) {
    try {
      const r = await api.news_section(sec);
      newsState.data[sec] = { ...r, t: Date.now() };
      const newest = Math.max(0, ...(sec === "leaks" ? leakItems(r) : r.items || []).map(i => i.date || 0));
      dot = dot || !!(newsState.seen[sec] && newest > newsState.seen[sec]);
    } catch {}
  }
  $("#newsDot").hidden = !dot;
}

/* ---------- Leaks and rumors: your subreddits, posts only ---------- */
const LEAK_KINDS = [["all", "All"], ["leak", "Leaks"], ["rumor", "Rumors"], ["news", "News"]];
function leakSubs() { return state.settings.reddit_subs || newsState.data.leaks?.subs || []; }
function flairOn(item) {
  const s = leakSubs().find(x => "r/" + x.sub.toLowerCase() === (item.source || "").toLowerCase());
  const v = s?.flairs?.[item.flair];
  return v ?? item.kind !== "talk";
}
function leakItems(d) { return (d?.items || []).filter(flairOn); }
function saveSubs(list) {
  state.settings.reddit_subs = list;
  api?.set_pref("reddit_subs", list);
}
/* Reddit's formatting, the small part posts use: links, bold, italics, quotes, lists, headings, spoiler tags */
function redditText(md) {
  const inline = t => esc(t)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, (_, l, u) => `<a role="link" tabindex="0" data-url="${u}">${l}</a>`)
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_, p, u) => `${p}<a role="link" tabindex="0" data-url="${u}">${u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60)}</a>`)
    .replace(/&gt;!(.+?)!&lt;/g, `<span class="rspoil" tabindex="0">$1</span>`)
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/(^|\W)\*(?!\s)(.+?)\*(?=\W|$)/g, "$1<i>$2</i>").replace(/~~(.+?)~~/g, "<s>$1</s>");
  return (md || "").replace(/\r/g, "").split(/\n{2,}/).map(b => b.trim()).filter(b => b && !/^(&amp;#x200B;|&#x200B;|\u200b)$/.test(b)).map(b => {
    if (/^(-{3,}|\*{3,})$/.test(b)) return "<hr>";
    if (/^#{1,6}\s/.test(b)) return `<h4>${inline(b.replace(/^#+\s*/, ""))}</h4>`;
    if (/^>(?!!)/.test(b)) return `<blockquote>${inline(b.replace(/^>\s?/gm, "")).replace(/\n/g, "<br>")}</blockquote>`;
    if (b.split("\n").every(l => /^\s*([-*+]|\d+\.)\s/.test(l))) return `<ul>${b.split("\n").map(l => `<li>${inline(l.replace(/^\s*([-*+]|\d+\.)\s/, ""))}</li>`).join("")}</ul>`;
    return `<p>${inline(b).replace(/\n/g, "<br>")}</p>`;
  }).join("");
}
function openLeak(url) {
  const it = (newsState.data.leaks?.items || []).find(i => i.url === url);
  if (!it) return;
  const dlg = $("#leakDialog"), pics = it.images?.length ? it.images : it.thumb ? [it.thumb] : [];
  const tag = it.flair ? `<span class="nflair f-${esc(it.kind || "other")}">${esc(it.flair)}</span>` : "";
  $("#leakBody").innerHTML = `<div class="lmeta">${tag}<span class="nsrc">${esc(it.source)}</span><span>${esc(ago(it.date))}</span>${it.domain ? `<span>${esc(it.domain)}</span>` : ""}</div>
    <h2 id="leakTitle">${esc(it.title)}</h2>
    ${pics.length ? `<div class="lpics${pics.length > 1 ? " many" : ""}">${pics.map(u => `<img alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(u)}" onerror="this.remove()">`).join("")}</div>` : ""}
    <div class="ltext">${redditText(it.text) || (it.link ? `<p class="muted">This post is a link. Open the source to read it.</p>` : `<p class="muted">This post has no text.</p>`)}</div>`;
  $("#leakActs").innerHTML = `${it.link ? `<button type="button" class="primary" data-url="${esc(it.link)}">Open the source</button>` : ""}<button type="button" class="ghost small" data-url="${esc(it.url)}">View on Reddit</button>`;
  if (!dlg.open) dlg.showModal();
  dlg.scrollTop = 0;
  $("#leakBody").scrollTop = 0;
}
/* the Subreddits dialog: follow, unfollow, and pick which flairs show */
function subsHTML(note) {
  const subs = leakSubs(), items = newsState.data.leaks?.items || [];
  const rows = subs.map((s, i) => {
    const seen = new Map();
    items.filter(x => (x.source || "").toLowerCase() === "r/" + s.sub.toLowerCase() && x.flair).forEach(x => seen.set(x.flair, x.kind));
    Object.keys(s.flairs || {}).forEach(f => seen.has(f) || seen.set(f, null));
    const chips = [...seen].sort((a, b) => a[0].localeCompare(b[0])).map(([f, k]) => {
      const on = s.flairs?.[f] ?? (k !== "talk");
      return `<button type="button" class="chip fl ${on ? "on" : ""}" data-flair="${i}" data-f="${esc(f)}" data-k="${esc(k || "")}" aria-pressed="${on}">${esc(f)}</button>`;
    }).join("");
    return `<li><div class="subrow"><b>r/${esc(s.sub)}</b><span class="spacer"></span><button type="button" class="ghost small" data-unsub="${i}">Unfollow</button></div>
      <div class="flairs">${chips || `<span class="fine">Its flairs appear here once its posts have loaded.</span>`}</div></li>`;
  }).join("");
  return `<h2 id="subsTitle">Subreddits</h2>
    <p class="muted">Masterlog reads these subreddits' newest posts, the way anyone can without an account. Turn a flair off to hide its posts. Discussion, memes and the like start off.</p>
    <ul class="sublist">${rows || `<li class="fine">None yet.</li>`}</ul>
    <div class="row subadd"><input id="subAddQ" type="text" placeholder="Add a subreddit, like r/GamingLeaksAndRumours" aria-label="Subreddit to follow" autocomplete="off" spellcheck="false"><button type="button" class="primary small" id="subAdd">Follow</button></div>
    <p class="fine" id="subNote" aria-live="polite">${esc(note || "")}</p>
    <label class="check"><input type="checkbox" id="subBlur" ${state.settings.leaks_blur === false ? "" : "checked"}> Blur posts marked as spoilers until you click them</label>`;
}
function openSubs(note) {
  $("#subsBody").innerHTML = subsHTML(note);
  const d = $("#subsDialog");
  if (!d.open) d.showModal();
}
async function addSub() {
  const q = $("#subAddQ"), btn = $("#subAdd"), text = q?.value.trim();
  if (!text) return;
  btn.disabled = true; $("#subNote").textContent = "Checking…";
  const r = await api?.reddit_sub_check(text).catch(() => null) || { error: "Couldn't check that subreddit." };
  btn.disabled = false;
  if (r.error) { $("#subNote").textContent = r.error; return; }
  const list = leakSubs().slice();
  if (list.some(s => s.sub.toLowerCase() === r.sub.toLowerCase())) return openSubs(`You already follow r/${r.sub}.`);
  list.push({ sub: r.sub, flairs: {} });
  saveSubs(list);
  await loadNews("leaks", true);
  openSubs(r.note || `Following r/${r.sub}.`);
}
function subsClick(e) {
  const fl = e.target.closest("[data-flair]");
  if (fl) {
    const list = leakSubs().map(s => ({ ...s, flairs: { ...(s.flairs || {}) } })), s = list[+fl.dataset.flair];
    const on = !fl.classList.contains("on"), f = fl.dataset.f;
    if (on === (fl.dataset.k !== "talk")) delete s.flairs[f]; else s.flairs[f] = on;
    saveSubs(list);
    fl.classList.toggle("on", on); fl.setAttribute("aria-pressed", on);
    if (state.view === "leaks") paintNews("leaks");
    return;
  }
  const un = e.target.closest("[data-unsub]");
  if (un) {
    const list = leakSubs().slice(), gone = list.splice(+un.dataset.unsub, 1)[0];
    saveSubs(list);
    if (newsState.data.leaks) newsState.data.leaks = { ...newsState.data.leaks, subs: list, items: newsState.data.leaks.items.filter(i => (i.source || "").toLowerCase() !== "r/" + gone.sub.toLowerCase()) };
    if (newsState.source.leaks === "r/" + gone.sub) newsState.source.leaks = "All";
    if (state.view === "leaks") paintNews("leaks");
    return openSubs(`Unfollowed r/${gone.sub}.`);
  }
  if (e.target.closest("#subAdd")) return addSub();
  if (e.target.id === "subBlur") { state.settings.leaks_blur = e.target.checked; api?.set_pref("leaks_blur", e.target.checked); if (state.view === "leaks") paintNews("leaks"); }
}

/* covers are always cropped to the 2:3 frame (see style.css); nothing to measure here any more */

/* animations rest when Masterlog isn't the window you're using */
addEventListener("blur", () => document.body.classList.add("away"));
addEventListener("focus", () => document.body.classList.remove("away"));
