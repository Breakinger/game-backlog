/* Masterlog front end, part 8q: Masterlog 2.2 events and sales.
   Big store sales with the wishlist games they cover; which events and stores you follow (Settings → Events),
   your own events with a source Masterlog reads by itself, the big events of your favourite and top 10 games,
   reminders on Home on the day and a day or two before, and the summer showcase season, day by day. */
"use strict";

/* the stores whose sales show on Home: on when you own games there, or always / never if you say so */
const SALE_STORES = {
  steam: { label: "Steam", offer: ["Steam"], pc: true },
  epic: { label: "Epic Games Store", offer: ["Epic Games Store"], pc: true },
  fanatical: { label: "Fanatical", offer: ["Fanatical"], pc: true },
  humble: { label: "Humble Store", offer: ["Humble Store"], pc: true },
  gmg: { label: "Green Man Gaming", offer: ["Green Man Gaming"], pc: true },
  ps: { label: "PlayStation Store", offer: ["PlayStation Store"], plats: ["PS5", "PS4", "PS3", "PS2", "PS1"] },
  nintendo: { label: "Nintendo eShop", offer: ["Nintendo eShop"], plats: ["Switch 2", "Switch", "Wii U", "Wii", "GameCube"] },
  xbox: { label: "Xbox (Microsoft Store)", offer: ["Microsoft Store"], plats: ["Xbox Series", "Xbox One", "Xbox 360", "Xbox PC"] },
};
const ownsFor = key => { const s = SALE_STORES[key]; return !!s && state.games.some(g => g.status !== "Wishlist" && (s.pc ? !CONSOLES.has(g.platform) : s.plats.includes(g.platform))); };
const saleStorePref = key => { const p = state.settings.sale_stores; return p && typeof p === "object" ? p[key] : undefined; };
const storeOn = key => { const v = saleStorePref(key); return v === true || (v !== false && ownsFor(key)); };
const eventsOff = () => new Set(Array.isArray(state.settings.events_off) ? state.settings.events_off : []);
function visibleEvents(list) {
  const off = eventsOff();
  return list.filter(e => !off.has(e.series) && !(e.series.startsWith("g:") && off.has("games")) && !(e.sale && e.store && !storeOn(e.store)));
}
/* your favourites and your top 10: Masterlog watches the news for their own big events */
function followNames() {
  const top = (state.ranking || []).slice(0, 10).map(n => (typeof n === "string" ? n : n?.name)).filter(Boolean);
  return [...new Set([...favorites(), ...top])].slice(0, 30);
}

/* ---------- a sale's banner: the wishlist games it covers, biggest discount first ---------- */
function saleGames(e) {
  const s = SALE_STORES[e.store];
  if (!s || e.state !== "live") return [];
  if (!dealState.data) {   // prices load once, then the banner fills in
    if (!saleGames.asked) { saleGames.asked = true; Promise.resolve(loadDeals(false)).then(() => { if (dealState.data && $("#eventsHome")) fillEvents(); }); }
    return [];
  }
  const ids = new Set(e.appids || []), out = [];
  for (const g of state.games) {
    if (g.status !== "Wishlist") continue;
    const o = offersFor(g.name).find(o => s.offer.includes(o.store) && o.off > 0);
    if (!o) continue;
    if (e.series === "steam_spot" && ids.size && !ids.has(+dealState.data?.games?.[g.name]?.appid)) continue;
    out.push({ g, o });
  }
  return out.sort((a, b) => b.o.off - a.o.off);
}
function saleSide(e) {
  const list = saleGames(e);
  if (!list.length) return "";
  return `<div class="ev-noms ev-sale"><h5>${list.length === 1 ? "1 game" : `${list.length} games`} from your wishlist in this sale</h5><div class="ev-nomrow" style="--n:${Math.min(6, list.length)}">${list.slice(0, 6).map(({ g, o }) =>
    `<button type="button" class="ev-nom" data-open="${g.id}" data-kind="game" title="${esc(`${g.name}: ${money(o.price, o.cur)} at ${o.store}`)}"><div class="art" data-kind="game" data-id="${g.id}"></div><i class="ev-off">-${o.off}%</i><b>${esc(g.name)}</b><small>${esc(money(o.price, o.cur))}${o.was > o.price ? ` <s>${esc(money(o.was, o.cur))}</s>` : ""}</small></button>`).join("")}</div></div>`;
}

/* ---------- reminders: what's on today, tomorrow or the day after, at the top of Home ---------- */
const REMIND_BIG = new Set(["tga", "sop", "direct", "xbox", "xbox_dd", "pcgs", "sgf", "fgs", "onl", "tennocon"]);
const remindPrefs = () => (state.settings.event_reminders && typeof state.settings.event_reminders === "object" ? state.settings.event_reminders : {});
const watched = e => !!remindPrefs().watch?.[e.id];
function setWatch(id, on) {
  const p = remindPrefs(), w = { ...(p.watch || {}) };
  if (on) w[id] = 1; else delete w[id];
  const keep = Object.fromEntries(Object.entries(w).slice(-60));
  state.settings.event_reminders = { ...p, watch: keep };
  api?.set_pref("event_reminders", state.settings.event_reminders);
}
function remindBtn(e) {
  if (e.state !== "soon") return "";
  return `<button type="button" class="ghost ev-btn ev-bell ${watched(e) ? "on" : ""}" data-evwatch="${esc(e.id)}" aria-pressed="${watched(e)}">${watched(e) ? "Reminder set" : "Remind me 30 min before"}</button>`;
}
function dayWord(ts) {
  const d = new Date(ts * 1000), t = new Date(); t.setHours(0, 0, 0, 0);
  const n = Math.round((new Date(d).setHours(0, 0, 0, 0) - t) / 864e5);
  return n <= 0 ? (d.getHours() >= 18 ? "Tonight" : "Today") : n === 1 ? "Tomorrow" : d.toLocaleDateString(undefined, { weekday: "long" });
}
function remindList() {
  const now = Date.now() / 1000, hidden = uiGet("remind_hidden", {});
  const big = e => REMIND_BIG.has(e.series) || e.custom || e.series.startsWith("g:") || watched(e);
  return (eventState.data?.events || []).filter(e => !hidden[e.id] && !eventState.opened.has(e.id) && (
    (e.state === "live" && (e.sale ? now - e.start < 86400 : big(e))) ||
    (e.state === "soon" && e.start - now < 2.6 * 86400 && (e.sale || big(e)))));
}
/* what the strip shows: live and next events, three at most (none with reminders off); the Events section has the rest */
function remindShown() { return remindPrefs().off ? [] : remindList().slice(0, 3); }
function fillRemind() {
  const box = $("#evRemind");
  if (!box) return;
  const list = remindShown(), all = eventState.data?.events || [];
  api?.remind_plan?.(all.map(e => e.id));
  if (!list.length) { box.hidden = true; box.innerHTML = ""; box.dataset.sig = ""; return; }
  box.hidden = false;
  const html = list.map(e => {
    const live = e.state === "live", time = e.timed ? new Date(e.start * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "";
    const when = live ? (e.sale ? `On now, ends in ${countdown(e.end)}` : "Live now") : `${dayWord(e.start)}${time ? ` at ${time}` : ""} · in ${countdown(e.start)}`;
    const watch = (e.watch || [])[0];
    return `<div class="evr ev-${esc(e.theme)} ${live ? "live" : ""} ${e.sale ? "sale" : ""}" data-evr="${esc(e.id)}">
      <span class="evr-dot" aria-hidden="true"></span>
      <div class="evr-text"><b>${esc(e.title)}</b><span>${esc(when)}</span></div>
      ${live && watch ? `<button type="button" class="primary small" data-url="${esc(watch[1])}">Watch on ${esc(watch[0])}</button>` : ""}
      ${!live && !e.sale ? `<button type="button" class="ghost small ev-bell ${watched(e) ? "on" : ""}" data-evwatch="${esc(e.id)}" aria-pressed="${watched(e)}" title="A tray reminder 30 minutes before">${watched(e) ? "Reminder set" : "Remind me"}</button>` : ""}
      <button type="button" class="ghost small" data-evshow="${esc(e.id)}">Details</button>
      <button type="button" class="evr-x" data-evhide="${esc(e.id)}" aria-label="Hide this reminder">×</button></div>`;
  }).join("");
  if (box.dataset.sig !== html) { box.dataset.sig = html; box.innerHTML = html; }    // unchanged: leave it, and your focus, alone
}

/* ---------- the summer showcase season: from Summer Game Fest until TennoCon, every show, day by day ---------- */
function fillSeason() {
  const box = $("#seasonHome"), s = eventState.data?.season;
  if (!box) return;
  if (!s || eventsOff().has("season") || simpleOn()) { box.hidden = true; box.innerHTML = ""; return; }
  const now = Date.now() / 1000, days = new Map();
  for (const sh of s.shows) {
    const k = isoDay(new Date(sh.start * 1000));
    days.set(k, [...(days.get(k) || []), sh]);
  }
  const today = isoDay(new Date()), keys = [...days.keys()].sort();
  const first = keys.find(k => k >= today) || keys[keys.length - 1];
  const left = Math.max(0, Math.ceil((s.end - now) / 86400));
  box.hidden = false;
  box.innerHTML = `<div class="season-head"><h2>Summer showcase season</h2><span class="muted">${now < s.start ? `Starts in ${countdown(s.start)}` : `${left} ${left === 1 ? "day" : "days"} left${s.tennocon ? ", until TennoCon" : ""}`}</span></div>
    <div class="season-days">${keys.map(k => {
      const d = parseDate(k), list = days.get(k), past = k < today;
      return `<section class="sday ${k === today ? "today" : ""} ${past ? "past" : ""}" ${k === first ? 'data-sfirst=""' : ""}><h3>${k === today ? "Today" : esc(d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" }))}</h3>
        ${list.map(sh => {
          const end = sh.start + (sh.hours || 1.5) * 3600, live = now >= sh.start && now < end, done = now >= end;
          const watch = (sh.watch || [])[0];
          return `<button type="button" class="sshow ${live ? "live" : ""} ${done ? "done" : ""}" data-url="${esc(watch && live ? watch[1] : sh.url || "")}" title="${esc(sh.note || sh.title)}">
            ${sh.art ? `<img alt="" loading="lazy" referrerpolicy="no-referrer" src="${esc(sh.art)}" onerror="this.remove()">` : ""}
            <span class="sinfo"><b>${esc(sh.title)}</b><small>${live ? "Live now" : esc(new Date(sh.start * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }))}${sh.kind ? ` · ${esc(sh.kind)}` : ""}</small></span></button>`;
        }).join("")}</section>`;
    }).join("")}</div>`;
  const f = box.querySelector("[data-sfirst]");
  if (f) box.querySelector(".season-days").scrollLeft = f.offsetLeft - 8;
}

document.addEventListener("click", e => {
  const w = e.target.closest("[data-evwatch]");
  if (w) {
    const on = !w.classList.contains("on");
    setWatch(w.dataset.evwatch, on);
    document.querySelectorAll(`[data-evwatch="${CSS.escape(w.dataset.evwatch)}"]`).forEach(b => { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); b.textContent = on ? "Reminder set" : b.closest(".evr") ? "Remind me" : "Remind me 30 min before"; });
    if (on) toast("Masterlog will remind you 30 minutes before, from the tray.");
    return;
  }
  const h = e.target.closest("[data-evhide]");
  if (h) { uiSet("remind_hidden", Object.fromEntries(Object.entries({ ...uiGet("remind_hidden", {}), [h.dataset.evhide]: 1 }).slice(-80))); return fillRemind(); }
  const s = e.target.closest("[data-evshow]");
  if (s) {
    // Details moves the event from the strip into the Events section as a full card (until Masterlog restarts)
    const id = s.dataset.evshow;
    eventState.opened.add(id);
    fillEventsNow();
    const i = homeEvents().findIndex(x => x.id === id);
    if (i >= 0) {
      eventGo(i);
      $("#eventsHome")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
      $(`#eventsHome .ev[data-ev="${CSS.escape(id)}"] button`)?.focus({ preventScroll: true });
    }
  }
});

/* ---------- Settings → Events: what Masterlog follows, stores for sales, and your own events ---------- */
const evCatalog = { list: null };
async function paintEventsPane(note) {
  const box = $("#eventsBox");
  if (!box) return;
  if (!evCatalog.list) evCatalog.list = await Promise.resolve(api?.events_catalog?.()).catch(() => null) || [];
  const off = eventsOff(), custom = Array.isArray(state.settings.events_custom) ? state.settings.events_custom : [];
  const shows = evCatalog.list.filter(x => !x.sale);
  const sw = (key, label, sub) => `<label class="mswitch evsw"><input type="checkbox" data-evoff="${esc(key)}" ${off.has(key) ? "" : "checked"}><i></i><span>${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span></label>`;
  const stores = Object.entries(SALE_STORES).map(([k, s]) => {
    const v = saleStorePref(k), auto = ownsFor(k);
    return `<label class="evstore"><span>${esc(s.label)}</span><select data-evstore="${k}">
      <option value="" ${v === undefined ? "selected" : ""}>${auto ? "Auto (on)" : "Auto (off)"}</option>
      <option value="on" ${v === true ? "selected" : ""}>Always on</option><option value="off" ${v === false ? "selected" : ""}>Always off</option></select></label>`;
  }).join("");
  const follow = followNames();
  box.innerHTML = `
    <h3>Shows and showcases</h3>
    <div class="mswitches">${shows.map(x => sw(x.key, x.name, x.kind)).join("")}${sw("season", "Summer showcase season", "Every show, day by day, until TennoCon")}</div>
    <h3>Your games' own events</h3>
    ${sw("games", "Big events for your favourites and your top 10", follow.length ? `Following ${follow.slice(0, 5).join(", ")}${follow.length > 5 ? ` and ${follow.length - 5} more` : ""}` : "Favourite a game, or rank one in your top 10, to follow it")}
    <h3>Sales</h3>
    <p class="fine">A store's sales show on Home with the wishlist games they cover. Auto turns a store on when you own games there (a PlayStation store sale only if you have PlayStation games, and so on).</p>
    <div class="evstores">${stores}</div>
    <h3>Reminders</h3>
    <label class="mswitch evsw"><input type="checkbox" id="evRemindOn" ${remindPrefs().off ? "" : "checked"}><i></i><span>Remind me on the day and 1–2 days before<small>On Home, and from the tray when Masterlog is in the background</small></span></label>
    <h3>Your own events</h3>
    <p class="fine">Add any event. Give it a source (a news site, a feed or the event's own page) and Masterlog reads it for the date by itself, or type the date yourself.</p>
    <ul class="evcustom">${custom.map((c, i) => `<li><b>${esc(c.name)}</b><span class="fine">${c.start ? esc(new Date(c.start * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })) : c.source ? `Watching ${esc(c.source_title || c.source)}` : "Watching the news"}</span><button type="button" class="ghost small" data-evdel="${i}">Remove</button></li>`).join("") || `<li class="fine">None yet.</li>`}</ul>
    <div class="evadd" id="evAdd" role="group" aria-label="Add your own event">
      <label>Name<input form="evNoForm" name="ev_name" type="text" maxlength="80" placeholder="Ubisoft Forward"></label>
      <label>Words to look for <small>(optional, commas between)</small><input form="evNoForm" name="ev_words" type="text" maxlength="160" placeholder="Ubisoft Forward, Ubi Forward"></label>
      <label>Source <small>(optional: a news site, feed or the event's page)</small><input form="evNoForm" name="ev_source" type="text" maxlength="500" placeholder="news.ubisoft.com"></label>
      <div class="evadd-row"><label>Date and time <small>(optional)</small><input form="evNoForm" name="ev_when" type="datetime-local"></label>
        <label>Lasts <small>(hours)</small><input form="evNoForm" name="ev_hours" type="number" min="0.25" max="336" step="0.25" value="2"></label></div>
      <label>Watch link <small>(optional)</small><input form="evNoForm" name="ev_link" type="text" maxlength="500" placeholder="https://www.youtube.com/@Ubisoft"></label>
      <button class="primary" type="button" id="evAddBtn">Add event</button></div>
    <p class="fine" id="evNote" aria-live="polite">${esc(note || "")}</p>`;
}
function saveEvPref(key, value) {
  state.settings[key] = value;
  api?.set_pref(key, value);
  loadEvents(true);
}
/* the Settings dialog is a form itself, so this is a group of fields tied to no form (form="evNoForm"): they
   never hold up Save or Close, and Enter here adds the event */
async function addCustomEvent(box) {
  const f = Object.fromEntries([...box.querySelectorAll("input[name]")].map(i => [i.name.slice(3), i])), name = f.name.value.trim(), note = $("#evNote");
  if (!name) { note.textContent = "Give the event a name."; f.name.focus(); return; }
  const btn = $("#evAddBtn");
  const item = { id: Date.now().toString(36), name, words: f.words.value.trim(), hours: +f.hours.value || 2 };
  const link = f.link.value.trim();
  if (link) { if (!/^https?:\/\//i.test(link)) { note.textContent = "The watch link needs to start with https://"; return; } item.link = link; }
  if (f.when.value) item.start = Math.floor(new Date(f.when.value).getTime() / 1000);
  const src = f.source.value.trim();
  if (src) {
    btn.disabled = true; note.textContent = "Reading that source…";
    const r = await Promise.resolve(api?.event_source_check(src, item.words || name)).catch(() => null) || { error: "Couldn't read that source." };
    btn.disabled = false;
    if (r.error) { note.textContent = r.error; return; }
    item.source = r.url; item.source_title = r.title;
    note.textContent = r.kind === "feed" ? `Found ${r.title}'s feed (${r.count} stories).` : `${r.title} has no feed, so Masterlog reads the page itself.`;
    if (r.hits?.length) note.textContent += ` It mentions: “${r.hits[0]}”`;
  }
  const list = [...(Array.isArray(state.settings.events_custom) ? state.settings.events_custom : []), item].slice(-30);
  saveEvPref("events_custom", list);
  paintEventsPane(`${$("#evNote")?.textContent || ""} Added ${name}.`.trim());
}
document.addEventListener("change", e => {
  const t = e.target;
  if (t.matches?.("[data-evoff]")) {
    const off = eventsOff();
    t.checked ? off.delete(t.dataset.evoff) : off.add(t.dataset.evoff);
    return saveEvPref("events_off", [...off]);
  }
  if (t.matches?.("[data-evstore]")) {
    const p = { ...(state.settings.sale_stores || {}) };
    if (t.value === "on") p[t.dataset.evstore] = true; else if (t.value === "off") p[t.dataset.evstore] = false; else delete p[t.dataset.evstore];
    return saveEvPref("sale_stores", p);
  }
  if (t.id === "evRemindOn") { state.settings.event_reminders = { ...remindPrefs(), off: !t.checked }; api?.set_pref("event_reminders", state.settings.event_reminders); fillRemind(); }
});
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.closest?.("#evAdd")) { e.preventDefault(); addCustomEvent($("#evAdd")); } });
document.addEventListener("click", e => {
  if (e.target.closest("#evAddBtn")) return addCustomEvent($("#evAdd"));
  const d = e.target.closest("[data-evdel]");
  if (!d) return;
  const list = (state.settings.events_custom || []).slice(), gone = list.splice(+d.dataset.evdel, 1)[0];
  saveEvPref("events_custom", list);
  paintEventsPane(gone ? `Removed ${gone.name}.` : "");
});
const evSettingsTab = showSettingsTab;
showSettingsTab = (name, ...rest) => { const r = evSettingsTab(name, ...rest); if (name === "events") paintEventsPane(); return r; };
