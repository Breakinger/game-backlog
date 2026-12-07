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
  /* a snowy fir with a gold star, garlands, baubles and lights that twinkle */
  tree: () => {
    const orn = [[100, 62, "#E8453C"], [84, 84, "#FFD45E"], [118, 82, "#4FA3FF"], [70, 122, "#F2F5FA"], [100, 112, "#E8453C"], [132, 128, "#FFD45E"], [60, 176, "#4FA3FF"], [88, 160, "#FFD45E"], [118, 168, "#E8453C"], [146, 186, "#F2F5FA"], [76, 200, "#E8453C"], [112, 206, "#4FA3FF"]];
    const lights = [[92, 76], [110, 72], [76, 104], [96, 98], [126, 108], [66, 142], [90, 138], [116, 146], [140, 150], [52, 194], [72, 184], [100, 186], [130, 196], [156, 204]];
    return `<svg viewBox="0 0 200 270" aria-hidden="true"><defs><linearGradient id="fTr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2E8B57"/><stop offset="1" stop-color="#0F4D33"/></linearGradient><radialGradient id="fOr" cx=".35" cy=".35" r=".7"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset=".35" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>
      <ellipse cx="100" cy="252" rx="86" ry="10" fill="#fff" opacity=".2"/><rect x="88" y="222" width="24" height="30" rx="3" fill="#6B4423"/>
      <path d="M100 34L144 96Q100 108 56 96Z" fill="url(#fTr)"/><path d="M100 72L164 156Q100 170 36 156Z" fill="url(#fTr)"/><path d="M100 120L184 222Q100 240 16 222Z" fill="url(#fTr)"/>
      <g fill="none" stroke="#fff" stroke-linecap="round" opacity=".92"><path d="M58 96Q100 108 142 96" stroke-width="5"/><path d="M38 156Q100 170 162 156" stroke-width="6"/><path d="M18 222Q100 240 182 222" stroke-width="7"/></g>
      <g fill="none" stroke="#FFD45E" stroke-width="2" stroke-dasharray="1 5" stroke-linecap="round"><path d="M74 88Q104 96 130 80"/><path d="M52 142Q100 156 150 132"/><path d="M34 206Q100 222 168 196"/></g>
      ${orn.map(([x, y, c], i) => `<g class="orn" style="--i:${i}"><circle cx="${x}" cy="${y}" r="${i % 3 ? 6 : 7.5}" fill="${c}"/><circle cx="${x}" cy="${y}" r="${i % 3 ? 6 : 7.5}" fill="url(#fOr)"/></g>`).join("")}
      ${lights.map(([x, y], i) => `<circle class="lt" style="--i:${i}" cx="${x}" cy="${y}" r="2.4" fill="${["#FFE58A", "#FF8A8A", "#9FD0FF", "#B9F0C5"][i % 4]}"/>`).join("")}
      <path class="tstar" d="M100 6l5.6 11.4 12.6 1.8-9.1 8.9 2.1 12.5L100 34.7l-11.2 5.9 2.1-12.5-9.1-8.9 12.6-1.8z" fill="#FFD45E" stroke="#FFF4C2" stroke-width="1.5"/></svg>`;
  },
  gifts: `<svg viewBox="0 0 150 70" aria-hidden="true"><rect x="4" y="26" width="46" height="40" rx="3" fill="#C0392B"/><rect x="23" y="26" width="8" height="40" fill="#FFD45E"/><rect x="4" y="40" width="46" height="7" fill="#FFD45E"/><path d="M27 26c-10-12-20-6-12 0M27 26c10-12 20-6 12 0" stroke="#FFD45E" stroke-width="4" fill="none"/>
      <rect x="54" y="38" width="38" height="28" rx="3" fill="#2E6FD8"/><rect x="69" y="38" width="7" height="28" fill="#F2F5FA"/><path d="M72 38c-8-10-16-4-9 0M72 38c8-10 16-4 9 0" stroke="#F2F5FA" stroke-width="3.5" fill="none"/>
      <rect x="96" y="18" width="50" height="48" rx="3" fill="#1E8B57"/><rect x="117" y="18" width="8" height="48" fill="#E8453C"/><rect x="96" y="36" width="50" height="7" fill="#E8453C"/><path d="M121 18c-11-13-22-6-13 0M121 18c11-13 22-6 13 0" stroke="#E8453C" stroke-width="4" fill="none"/></svg>`,
  bauble: c => `<svg viewBox="0 0 30 40" aria-hidden="true"><rect x="11" y="2" width="8" height="6" rx="1.5" fill="#D9B44A"/><circle cx="15" cy="23" r="13" fill="${c}"/><ellipse cx="10" cy="17" rx="4" ry="6" fill="#fff" opacity=".45" transform="rotate(30 10 17)"/><path d="M3 23q12 6 24 0" stroke="#fff" stroke-width="1.6" fill="none" opacity=".55"/></svg>`,
  train: `<svg viewBox="0 0 200 52" aria-hidden="true"><g><rect x="132" y="14" width="44" height="26" rx="4" fill="#C0392B"/><rect x="160" y="2" width="16" height="16" rx="2" fill="#2E2E3A"/><rect x="138" y="20" width="12" height="10" rx="2" fill="#9FD0FF"/><path d="M176 30h14l-4 10h-10z" fill="#FFD45E"/><rect x="124" y="34" width="10" height="4" fill="#555"/>
      <rect x="70" y="20" width="50" height="20" rx="3" fill="#1E8B57"/><rect x="76" y="8" width="16" height="13" rx="2" fill="#2E6FD8"/><rect x="96" y="10" width="18" height="11" rx="2" fill="#FFD45E"/><rect x="62" y="34" width="10" height="4" fill="#555"/>
      <rect x="8" y="20" width="52" height="20" rx="3" fill="#2E6FD8"/><rect x="14" y="6" width="14" height="15" rx="2" fill="#E8453C"/><rect x="32" y="9" width="20" height="12" rx="2" fill="#F2F5FA"/></g>
      <g fill="#20202A" stroke="#888" stroke-width="2">${[20, 48, 82, 108, 142, 166].map(x => `<circle class="wh" cx="${x}" cy="43" r="6"/>`).join("")}</g></svg>`,
  drift: `<svg viewBox="0 0 1440 130" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="fSn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#BFD6F2"/></linearGradient></defs><path d="M0 70Q120 30 260 62T540 58Q700 20 860 60T1160 54Q1300 26 1440 60V130H0Z" fill="url(#fSn)" opacity=".85"/><path d="M0 96Q200 64 420 92T860 88Q1080 60 1260 90T1440 86V130H0Z" fill="#fff"/></svg>`,
  pumpkin: `<svg viewBox="0 0 40 36" aria-hidden="true"><path d="M20 8c-2-4 0-7 3-7" stroke="#4E7A2C" stroke-width="3" fill="none"/><ellipse cx="12" cy="22" rx="10" ry="12" fill="#E8741C"/><ellipse cx="28" cy="22" rx="10" ry="12" fill="#E8741C"/><ellipse cx="20" cy="22" rx="9" ry="13" fill="#F28C28"/><path d="M13 18l4 4h-6zM27 18l2 4h-6zM12 27q8 6 16 0l-3 2-2-2-3 3-3-3-2 2z" fill="#FFE27A"/></svg>`,
  bat: `<svg viewBox="0 0 60 24" aria-hidden="true"><path d="M30 8c2-4 4-4 6 0 6-6 16-6 24 2-6 0-8 4-8 8-4-4-8-4-10 0-2-4-6-4-8 2-2-6-6-6-8-2-2-4-6-4-10 0 0-4-2-8-8-8 8-8 18-8 24-2 2-4 4-4 6 0z" fill="#10091A"/></svg>`,
  moon: `<svg viewBox="0 0 200 200" aria-hidden="true"><defs><radialGradient id="fMn" cx=".42" cy=".4" r=".62"><stop offset="0" stop-color="#FFF6D6"/><stop offset=".7" stop-color="#F5D98A"/><stop offset="1" stop-color="#D9A94A"/></radialGradient></defs><circle cx="100" cy="100" r="80" fill="url(#fMn)"/><g fill="#C9993F" opacity=".35"><circle cx="72" cy="78" r="12"/><circle cx="126" cy="118" r="17"/><circle cx="104" cy="66" r="6"/><circle cx="80" cy="132" r="8"/></g></svg>`,
  graves: `<svg viewBox="0 0 1440 200" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><g fill="#0B0614"><path d="M0 150Q240 118 480 140T960 136Q1200 112 1440 140V200H0Z"/>
      <path d="M90 150V60M90 96l-34-30M90 84l30-34M56 66l-14-4M120 50l12-14M90 70l-10-26" stroke="#0B0614" stroke-width="9" stroke-linecap="round" fill="none"/>
      <path d="M300 146v-40a20 20 0 0 1 40 0v40z"/><path d="M380 144v-28h-8v-10h8v-10h10v10h8v10h-8v28z"/><path d="M1040 140v-46a24 24 0 0 1 48 0v46z"/><path d="M1130 142v-30a14 14 0 0 1 28 0v30z"/>
      ${Array.from({ length: 22 }, (_, i) => `<path d="M${560 + i * 16} 140v-30l4-7 4 7v30z"/>`).join("")}<rect x="556" y="118" width="356" height="5"/><rect x="556" y="130" width="356" height="5"/>
      <path d="M1320 150V80M1320 108l26-24M1320 96l-24-20M1346 84l10-12" stroke="#0B0614" stroke-width="7" stroke-linecap="round" fill="none"/></g></svg>`,
  web: `<svg viewBox="0 0 120 120" aria-hidden="true"><g stroke="#E9E4F5" stroke-width="1" fill="none" opacity=".45"><path d="M0 0L120 40M0 0L100 100M0 0L40 120M0 0L120 0M0 0L0 120"/>${[22, 44, 66, 90].map(r => `<path d="M${r} 0Q${r * .86} ${r * .36} ${r * .92} ${r * .31}Q${r * .62} ${r * .62} ${r * .71} ${r * .71}Q${r * .3} ${r * .86} ${r * .31} ${r * .92}Q${r * .12} ${r} 0 ${r}"/>`).join("")}</g></svg>`,
  spider: `<svg viewBox="0 0 40 34" aria-hidden="true"><g stroke="#0B0614" stroke-width="2.2" fill="none" stroke-linecap="round"><path d="M14 16L2 8M14 19L1 19M14 22L3 30M26 16l12-8M26 19h13M26 22l11 8"/></g><ellipse cx="20" cy="20" rx="9" ry="10" fill="#0B0614"/><circle cx="17" cy="16" r="1.8" fill="#FF5A36"/><circle cx="23" cy="16" r="1.8" fill="#FF5A36"/></svg>`,
  ghost: `<svg viewBox="0 0 60 70" aria-hidden="true"><path d="M30 4C14 4 6 18 6 32v32l8-7 8 7 8-7 8 7 8-7 8 7V32C54 18 46 4 30 4z" fill="#F2F0FA" opacity=".9"/><ellipse cx="22" cy="30" rx="4" ry="6" fill="#1A1030"/><ellipse cx="38" cy="30" rx="4" ry="6" fill="#1A1030"/><ellipse cx="30" cy="44" rx="5" ry="4" fill="#1A1030"/></svg>`,
  egg: (c, d = "#fff") => `<svg viewBox="0 0 30 38" aria-hidden="true"><ellipse cx="15" cy="21" rx="13" ry="16" fill="${c}"/><path d="M3 18q6-4 12 0t12 0M3 26q6 4 12 0t12 0" stroke="${d}" stroke-width="2" fill="none" opacity=".8"/><ellipse cx="10" cy="14" rx="3" ry="5" fill="#fff" opacity=".35"/></svg>`,
  meadow: `<svg viewBox="0 0 1440 170" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><defs><linearGradient id="fGr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6FCB7A"/><stop offset="1" stop-color="#2E8B57"/></linearGradient></defs>
      <path d="M0 110Q260 60 560 100T1100 92Q1300 70 1440 96V170H0Z" fill="#3FA463" opacity=".7"/><path d="M0 132Q300 96 640 124T1240 118Q1360 106 1440 120V170H0Z" fill="url(#fGr)"/>
      ${[[140, "#FF7AB6"], [190, "#FFD45E"], [236, "#FF5A5A"], [980, "#B79CFF"], [1030, "#FF7AB6"], [1290, "#FFD45E"], [1340, "#FF5A5A"]].map(([x, c]) => `<path d="M${x} 136v-34" stroke="#2E7D46" stroke-width="3"/><path d="M${x - 9} 104q0-16 9-18q9 2 9 18q-9 6-18 0z" fill="${c}"/>`).join("")}</svg>`,
  bunny: `<svg viewBox="0 0 80 90" aria-hidden="true"><g class="ears"><ellipse cx="28" cy="24" rx="8" ry="22" fill="#F2EFEA"/><ellipse cx="28" cy="26" rx="4" ry="15" fill="#FFC2DA"/><ellipse cx="52" cy="24" rx="8" ry="22" fill="#F2EFEA"/><ellipse cx="52" cy="26" rx="4" ry="15" fill="#FFC2DA"/></g><circle cx="40" cy="62" r="24" fill="#F2EFEA"/><circle cx="31" cy="58" r="3.2" fill="#1A1A2A"/><circle cx="49" cy="58" r="3.2" fill="#1A1A2A"/><ellipse cx="40" cy="66" rx="3.5" ry="2.6" fill="#FF8FB8"/><circle cx="26" cy="68" r="4" fill="#FFC2DA" opacity=".6"/><circle cx="54" cy="68" r="4" fill="#FFC2DA" opacity=".6"/></svg>`,
  butterfly: c => `<svg viewBox="0 0 40 30" aria-hidden="true"><g class="wl"><path d="M20 15C12 0 0 2 4 12c-4 8 6 14 16 3z" fill="${c}"/></g><g class="wr"><path d="M20 15C28 0 40 2 36 12c4 8-6 14-16 3z" fill="${c}"/></g><rect x="19" y="8" width="2" height="16" rx="1" fill="#2A2238"/></svg>`,
};
/* the scenery behind the library (it never covers a game) and the bits that float in front */
function festBgHTML(h) {
  const n = (k, m) => Array.from({ length: k }, (_, i) => m(i)).join("");
  if (h.key === "xmas") return `<div class="baubles">${[["left:4px", 60], ["left:22px", 150], ["left:6px", 250], ["right:16px", 90], ["right:4px", 200], ["right:20px", 300]].map(([x, l], i) => `<i style="${x};--l:${l}px;--del:${-i * .8}s">${FEST_SVG.bauble(["#E8453C", "#FFD45E", "#4FA3FF", "#F2F5FA", "#1E8B57", "#E8453C"][i])}</i>`).join("")}</div><div class="drift">${FEST_SVG.drift}</div><div class="tree">${FEST_SVG.tree()}</div><div class="gifts">${FEST_SVG.gifts}</div>`
    + `<div class="tree far">${FEST_SVG.tree()}</div>` + (h.big ? `<div class="train">${FEST_SVG.train}</div>${n(24, i => `<i class="star" style="--x:${(i * 41) % 100}%;--y:${(i * 23) % 60}%;--del:${-(i * .7) % 4}s"></i>`)}` : "");
  if (h.key === "halloween") return `<div class="web">${FEST_SVG.web}</div><div class="spider">${FEST_SVG.spider}</div><div class="moon">${FEST_SVG.moon}</div><div class="graves">${FEST_SVG.graves}</div><div class="pumpkins">${n(h.big ? 5 : 3, () => `<i>${FEST_SVG.pumpkin}</i>`)}</div>` + (h.big ? `<div class="fog"></div>${n(3, i => `<i class="ghost" style="--x:${18 + i * 30}%;--del:${-i * 3}s">${FEST_SVG.ghost}</i>`)}` : "");
  if (h.key === "easter") {
    const red = holidayCal() !== "western";   // Orthodox Easter: red eggs first
    const cols = red ? ["#C8102E", "#E8453C", "#C8102E", "#FFD45E", "#C8102E", "#9FD0FF"] : ["#FFB8E6", "#9FD0FF", "#FFE58A", "#B9F0C5", "#D7C6FF", "#FFB8E6"];
    return `<div class="meadow">${FEST_SVG.meadow}</div><div class="bunny">${FEST_SVG.bunny}</div><div class="nest">${n(h.big ? 7 : 5, i => `<i style="--r:${(i * 29) % 40 - 20}deg">${FEST_SVG.egg(cols[i % 6], red && i % 2 === 0 ? "#FFD45E" : "#fff")}</i>`)}</div>`;
  }
  if (h.key === "ny" || h.key === "nye") return h.key === "ny" || FEST.midnight ? n(9, i => `<span class="burst" style="--x:${10 + (i * 29) % 80}%;--y:${10 + (i * 17) % 45}%;--c:${["#FFD45E", "#7FE3FF", "#FFB8E6", "#9DFFB0", "#B4A4FF"][i % 5]};--del:${(i * .9) % 6}s">${n(12, k => `<b style="--a:${k * 30}deg"></b>`)}</span>`) : n(30, i => `<i class="star" style="--x:${(i * 41) % 100}%;--y:${(i * 23) % 70}%;--del:${-(i * .7) % 4}s"></i>`);
  return "";
}
function festFxHTML(h) {
  const n = (k, m) => Array.from({ length: k }, (_, i) => m(i)).join("");
  if (h.key === "xmas") return n(h.big ? 90 : 55, i => `<i class="flake" style="--x:${(i * 37) % 100}%;--d:${7 + (i * 7) % 9}s;--w:${(i * 13) % 10 - 5}vw;--s:${(h.big ? 3 : 2) + (i * 5) % (h.big ? 7 : 6)}px;--del:${-(i * 1.3) % 15}s"></i>`)
    + (h.big ? `<div class="sleigh">${FEST_SVG.sleigh}</div>` : "");
  if (h.key === "ny" || h.key === "nye") return h.key === "ny" || FEST.midnight ? n(60, i => `<i class="confetti" style="--x:${(i * 37) % 100}%;--d:${5 + (i * 7) % 6}s;--del:${-(i * .9) % 10}s;--c:${["#FFD45E", "#F2F5FA", "#FFB8E6", "#7FE3FF", "#9DFFB0"][i % 5]};--r:${(i * 47) % 360}deg"></i>`) : "";
  if (h.key === "easter") return n(h.big ? 8 : 4, i => `<i class="fly" style="--y:${12 + (i * 19) % 50}%;--d:${16 + (i * 5) % 10}s;--del:${-(i * 4.1) % 20}s">${FEST_SVG.butterfly(["#FFB8E6", "#FFD45E", "#9FD0FF", "#B9F0C5"][i % 4])}</i>`)
    + `<div class="bunting">${n(40, i => `<i style="--c:${["#FFB8E6", "#9FD0FF", "#FFE58A", "#B9F0C5", "#D7C6FF"][i % 5]}"></i>`)}</div>`
    + (h.big ? n(30, i => `<i class="petal" style="--x:${(i * 37) % 100}%;--d:${8 + (i * 7) % 8}s;--w:${(i * 13) % 12 - 6}vw;--del:${-(i * 1.1) % 14}s"></i>`) : "");
  if (h.key === "halloween") return n(h.big ? 14 : 7, i => `<i class="bat" style="--y:${8 + (i * 19) % 50}%;--d:${9 + (i * 3) % 8}s;--del:${-(i * 2.3) % 16}s">${FEST_SVG.bat}</i>`);
  return "";
}
function nyCountdown() {
  const t = new Date(), p = FEST.preview;    // a preview keeps today's clock time on the previewed day
  const now = p ? new Date(p.getFullYear(), p.getMonth(), p.getDate(), t.getHours(), t.getMinutes(), t.getSeconds()) : t;
  const mid = new Date(now.getFullYear() + 1, 0, 1), s = Math.max(0, Math.round((mid - now) / 1000));
  return `${String(Math.floor(s / 3600)).padStart(2, "0")}:${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
function applyHoliday() {
  const off = holidayPrefs().off;
  const h = off ? null : holidayOn(FEST.preview || new Date());
  const key = h ? `${h.key}${h.big ? "-day" : ""}${FEST.midnight ? "-mid" : ""}` : "";
  document.body.className = document.body.className.replace(/\bfest-\S+/g, "").trim();
  let fx = $("#festFx");
  let bg = $("#festBg");
  if (!h) { fx?.remove(); bg?.remove(); $("#festHello")?.remove(); $("#festCount")?.remove(); FEST.on = null; return; }
  document.body.classList.add(`fest-${h.key}`);
  if (h.big) document.body.classList.add("fest-big");
  if (FEST.on !== key) {
    FEST.on = key;
    if (!fx) { fx = document.createElement("div"); fx.id = "festFx"; fx.setAttribute("aria-hidden", "true"); document.body.append(fx); }
    fx.className = `fest-fx fx-${h.key}${h.big ? " big" : ""}`;
    fx.innerHTML = festFxHTML(h);
    if (!bg) { bg = document.createElement("div"); bg.id = "festBg"; bg.setAttribute("aria-hidden", "true"); ($("#towers") || document.body.firstChild).after(bg); }
    bg.className = `fest-bg bg-${h.key}${h.big ? " big" : ""}`;
    bg.innerHTML = festBgHTML(h);
  }
  // the decorations hang from the bottom of the top bar, wherever that is in this layout
  const barH = Math.round($(".bar")?.getBoundingClientRect().bottom || 72);
  fx.style.setProperty("--barH", `${barH}px`); bg.style.setProperty("--barH", `${barH}px`);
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
addEventListener("resize", () => { if (FEST.on) { FEST.t = 0; } });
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
