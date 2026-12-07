/* Masterlog front end, part 8s: Masterlog 2.2 holidays.
   Christmas from 1 December (and something over the top on Christmas Day: 25 December, or 7 January on the
   Orthodox calendar), New Year's Eve with a countdown and New Year's Day fireworks, Easter (Western or Orthodox
   date) and Halloween. The calendar follows your region, and Settings → Sound & look can change it or turn it off.
   All the decorations are drawn here (CSS and inline SVG); nothing is downloaded. */
"use strict";

/* Easter Sunday: the Gregorian computus for the Western date, the Julian one (+13 days, 1900–2099) for the Orthodox */
function easterWestern(y) {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31), day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(y, month - 1, day, 12);
}
function easterOrthodox(y) {
  const a = y % 4, b = y % 7, c = y % 19, d = (19 * c + 15) % 30, e = (2 * a + 4 * b - d + 34) % 7;
  const month = Math.floor((d + e + 114) / 31), day = ((d + e + 114) % 31) + 1;
  return new Date(y, month - 1, day + 13, 12);   // Julian to Gregorian
}
/* where Christmas is on 7 January, and where Easter follows the Orthodox date (by your time zone) */
const ORTHODOX_XMAS = ["Asia/Tbilisi", "Europe/Moscow", "Europe/Belgrade", "Europe/Minsk", "Europe/Skopje", "Europe/Podgorica", "Europe/Sarajevo", "Asia/Yekaterinburg", "Asia/Novosibirsk", "Europe/Volgograd", "Europe/Samara", "Asia/Almaty"];
const ORTHODOX_EASTER = [...ORTHODOX_XMAS, "Europe/Athens", "Asia/Nicosia", "Europe/Bucharest", "Europe/Sofia", "Europe/Kyiv", "Europe/Kiev", "Europe/Chisinau", "Asia/Yerevan"];
const HOLIDAY_CALS = [["auto", "From your region"], ["orthodox", "Orthodox (Christmas on 7 January)"], ["orthodox25", "Orthodox Easter, Christmas on 25 December"], ["western", "Western (Christmas on 25 December)"]];
function holidayPrefs() { const h = state.settings.holidays; return h && typeof h === "object" ? h : {}; }
function holidayCal() {
  const c = holidayPrefs().calendar;
  if (c && c !== "auto") return c;
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  return ORTHODOX_XMAS.includes(tz) ? "orthodox" : ORTHODOX_EASTER.includes(tz) ? "orthodox25" : "western";
}
const sameDay = (a, b) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
/* what's on today: {key, big, hello} */
function holidayOn(now = new Date()) {
  const cal = holidayCal(), y = now.getFullYear(), m = now.getMonth(), d = now.getDate();
  const xmas = cal === "orthodox" ? new Date(y, 0, 7, 12) : new Date(y, 11, 25, 12);
  if (m === 11 && d === 31) return { key: "nye", hello: `Last day of ${y}` };
  if (m === 0 && d === 1) return { key: "ny", big: true, hello: `Happy New Year ${y}` };
  if (sameDay(now, xmas) || (cal !== "orthodox" && m === 11 && d === 24 && now.getHours() >= 18)) return { key: "xmas", big: true, hello: "Merry Christmas" };
  if (m === 11 || (m === 0 && d <= (cal === "orthodox" ? 7 : 6))) return { key: "xmas" };
  const easter = cal === "western" ? easterWestern(y) : easterOrthodox(y);
  if (sameDay(now, easter)) return { key: "easter", big: true, hello: cal === "western" ? "Happy Easter" : "Christ is risen! Happy Easter" };
  if (now >= addDays(easter, -3) && now <= addDays(easter, 1)) return { key: "easter" };
  if (m === 9 && d === 31) return { key: "halloween", big: true, hello: "Happy Halloween" };
  if (m === 9 && d >= 24) return { key: "halloween" };
  return null;
}

const FEST = { on: null, t: 0, preview: null };
const FEST_SVG = {
  sleigh: `<svg viewBox="0 0 220 70" aria-hidden="true"><g fill="none" stroke="#F2F5FA" stroke-width="2.2" stroke-linecap="round"><path d="M120 50c8 10 40 10 60 0"/><path d="M128 50l4-16h40l6 16z" fill="#C0392B" stroke="#F2F5FA"/><path d="M60 40l60 2M20 30l40 8"/></g><g fill="#B98A5E"><ellipse cx="52" cy="36" rx="12" ry="6"/><ellipse cx="14" cy="26" rx="11" ry="5.5"/></g><g stroke="#B98A5E" stroke-width="2" fill="none"><path d="M60 32l6-10m-4 10l8-6M22 22l6-10m-4 10l8-6"/></g><circle cx="150" cy="26" r="8" fill="#E8C9A0"/><path d="M142 24l8-14 8 14z" fill="#C0392B"/></svg>`,
  pumpkin: `<svg viewBox="0 0 40 36" aria-hidden="true"><path d="M20 8c-2-4 0-7 3-7" stroke="#4E7A2C" stroke-width="3" fill="none"/><ellipse cx="12" cy="22" rx="10" ry="12" fill="#E8741C"/><ellipse cx="28" cy="22" rx="10" ry="12" fill="#E8741C"/><ellipse cx="20" cy="22" rx="9" ry="13" fill="#F28C28"/><path d="M13 18l4 4h-6zM27 18l2 4h-6zM12 27q8 6 16 0l-3 2-2-2-3 3-3-3-2 2z" fill="#2B1200"/></svg>`,
  bat: `<svg viewBox="0 0 60 24" aria-hidden="true"><path d="M30 8c2-4 4-4 6 0 6-6 16-6 24 2-6 0-8 4-8 8-4-4-8-4-10 0-2-4-6-4-8 2-2-6-6-6-8-2-2-4-6-4-10 0 0-4-2-8-8-8 8-8 18-8 24-2 2-4 4-4 6 0z" fill="#10091A"/></svg>`,
  egg: c => `<svg viewBox="0 0 30 38" aria-hidden="true"><ellipse cx="15" cy="21" rx="13" ry="16" fill="${c}"/><path d="M3 18q6-4 12 0t12 0M3 26q6 4 12 0t12 0" stroke="#fff" stroke-width="2" fill="none" opacity=".75"/></svg>`,
};
function festFxHTML(h) {
  const n = (k, m) => Array.from({ length: k }, (_, i) => m(i)).join("");
  if (h.key === "xmas") return n(h.big ? 70 : 34, i => `<i class="flake" style="--x:${(i * 37) % 100}%;--d:${6 + (i * 7) % 9}s;--w:${(i * 13) % 10 - 5}vw;--s:${(h.big ? 3 : 2) + (i * 5) % (h.big ? 7 : 5)}px;--del:${-(i * 1.3) % 14}s"></i>`)
    + (h.big ? `<div class="sleigh">${FEST_SVG.sleigh}</div>${n(24, i => `<i class="star" style="--x:${(i * 41) % 100}%;--y:${(i * 23) % 60}%;--del:${-(i * .7) % 4}s"></i>`)}` : "");
  if (h.key === "ny" || h.key === "nye") return h.key === "ny" || FEST.midnight ? n(9, i => `<span class="burst" style="--x:${10 + (i * 29) % 80}%;--y:${10 + (i * 17) % 45}%;--c:${["#FFD45E", "#7FE3FF", "#FFB8E6", "#9DFFB0", "#B4A4FF"][i % 5]};--del:${(i * .9) % 6}s">${n(12, k => `<b style="--a:${k * 30}deg"></b>`)}</span>`) : "";
  if (h.key === "easter") return n(h.big ? 18 : 8, i => `<i class="egg" style="--x:${(i * 53) % 96}%;--del:${-(i * 1.7) % 12}s;--r:${(i * 29) % 40 - 20}deg">${FEST_SVG.egg(["#FFB8E6", "#9FD0FF", "#FFE58A", "#B9F0C5", "#D7C6FF", "#E8453C"][i % 6])}</i>`);
  if (h.key === "halloween") return n(h.big ? 14 : 6, i => `<i class="bat" style="--y:${8 + (i * 19) % 50}%;--d:${9 + (i * 3) % 8}s;--del:${-(i * 2.3) % 16}s">${FEST_SVG.bat}</i>`)
    + `<div class="pumpkins">${n(h.big ? 5 : 2, () => `<i>${FEST_SVG.pumpkin}</i>`)}</div>` + (h.big ? `<div class="fog"></div>` : "");
  return "";
}
function nyCountdown() {
  const now = new Date(), mid = new Date(now.getFullYear() + 1, 0, 1), s = Math.max(0, Math.round((mid - now) / 1000));
  return `${String(Math.floor(s / 3600)).padStart(2, "0")}:${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
function applyHoliday() {
  const off = holidayPrefs().off;
  const h = off ? null : holidayOn(FEST.preview || new Date());
  const key = h ? `${h.key}${h.big ? "-day" : ""}${FEST.midnight ? "-mid" : ""}` : "";
  document.body.className = document.body.className.replace(/\bfest-\S+/g, "").trim();
  let fx = $("#festFx");
  if (!h) { fx?.remove(); $("#festHello")?.remove(); $("#festCount")?.remove(); FEST.on = null; return; }
  document.body.classList.add(`fest-${h.key}`);
  if (h.big) document.body.classList.add("fest-big");
  if (FEST.on !== key) {
    FEST.on = key;
    if (!fx) { fx = document.createElement("div"); fx.id = "festFx"; fx.setAttribute("aria-hidden", "true"); document.body.append(fx); }
    fx.className = `fest-fx fx-${h.key}${h.big ? " big" : ""}`;
    fx.innerHTML = festFxHTML(h);
  }
  // New Year's Eve: a countdown to midnight in the top bar
  let cd = $("#festCount");
  if (h.key === "nye") {
    if (!cd) { cd = document.createElement("span"); cd.id = "festCount"; cd.className = "festcount"; cd.title = "Until midnight"; const clock = $(".bar .clock"); clock ? clock.before(cd) : $(".bar")?.append(cd); }
    cd.textContent = `New Year in ${nyCountdown()}`;
  } else cd?.remove();
  // the big days get a greeting, once a day, that you can close
  const seenKey = `${(FEST.preview || new Date()).toDateString()}:${h.key}`;
  if (h.hello && h.big && uiGet("fest_hello") !== seenKey && !$("#festHello")) {
    const el = document.createElement("div");
    el.id = "festHello"; el.className = `festhello fh-${h.key}`; el.setAttribute("role", "status");
    el.innerHTML = `<b>${esc(h.hello)}</b><span>${h.key === "xmas" ? "From Masterlog, with love. Go play something cosy." : h.key === "ny" ? "A fresh year of backlog. Pick the first game well." : h.key === "easter" ? "Enjoy the day, and the eggs." : "Spooky games are on the house mood today."}</span><button type="button" class="ghost small" aria-label="Close">×</button>`;
    el.querySelector("button").addEventListener("click", () => { uiSet("fest_hello", seenKey); el.classList.add("bye"); setTimeout(() => el.remove(), 400); });
    document.body.append(el);
  }
}
/* the countdown ticks each second on New Year's Eve; midnight sets off the fireworks */
function holidayTick() {
  const now = FEST.preview || new Date();
  if (now.getMonth() === 11 && now.getDate() === 31) {
    const c = $("#festCount");
    if (c) c.textContent = `New Year in ${nyCountdown()}`;
    if (!FEST.midnight && now.getHours() === 23 && now.getMinutes() === 59 && now.getSeconds() >= 50) { FEST.midnight = true; FEST.on = null; }
  }
  if (Date.now() - FEST.t > 60e3) { FEST.t = Date.now(); applyHoliday(); }
}
setInterval(() => { if (!document.hidden) holidayTick(); }, 1000);
/* for previews and screenshots: festPreview("2026-12-25"), festPreview(null) to go back to today */
window.festPreview = iso => { FEST.preview = iso ? new Date(`${iso}T12:00:00`) : null; FEST.on = null; uiSet("fest_hello", ""); $("#festHello")?.remove(); applyHoliday(); };
document.addEventListener("change", e => {
  const t = e.target;
  if (t.id === "holidaysOn") { state.settings.holidays = { ...holidayPrefs(), off: !t.checked }; api?.set_pref("holidays", state.settings.holidays); FEST.on = null; applyHoliday(); }
  if (t.id === "holidayCal") { state.settings.holidays = { ...holidayPrefs(), calendar: t.value }; api?.set_pref("holidays", state.settings.holidays); FEST.on = null; applyHoliday(); }
});
function paintHolidayPrefs() {
  const box = $("#holidayBox");
  if (!box) return;
  const p = holidayPrefs();
  box.innerHTML = `<label class="mswitch"><input type="checkbox" id="holidaysOn" ${p.off ? "" : "checked"}><i></i><span>Holiday decorations<small>Christmas, New Year, Easter and Halloween</small></span></label>
    <label>Holiday calendar<select id="holidayCal">${HOLIDAY_CALS.map(([v, l]) => `<option value="${v}" ${(p.calendar || "auto") === v ? "selected" : ""}>${esc(v === "auto" ? `${l} (${HOLIDAY_CALS.find(c => c[0] === holidayCal())[1].split(" (")[0]}${holidayCal() === "orthodox25" ? " Easter" : ""})` : l)}</option>`).join("")}</select></label>`;
}
const holidaySettingsTab = showSettingsTab;
showSettingsTab = (name, ...rest) => { const r = holidaySettingsTab(name, ...rest); if (name === "sound") paintHolidayPrefs(); return r; };
