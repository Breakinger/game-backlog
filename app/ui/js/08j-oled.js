/* Masterlog front end, part 8j: OLED care, against burn-in. On unless you turn it off in Settings → Sound & look.
   - After a few minutes without input the screen dims, and five minutes later it goes to a dark idle screen whose
     only light (the mark and the clock) drifts slowly. The first touch, key or button after that only wakes it up.
   - The top bar never stays on the same pixels: it shifts by a pixel or two every few minutes, too little to notice.
   Videos playing (a trailer in the game panel) keep it awake. Loaded after part 8i; same global scope. */
"use strict";

const OLED = { t: Date.now(), stage: 0, step: 0 };
const oledOn = () => state.settings.oled_care !== false;
const oledMinutes = () => Math.max(1, +state.settings.oled_dim || 5);
// a small loop around where the bar belongs, one step every three minutes
const OLED_ORBIT = [[0, 0], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];

function oledVeil() {
  let v = $("#oledVeil");
  if (!v) {
    v = document.createElement("div");
    v.id = "oledVeil"; v.setAttribute("aria-hidden", "true");
    v.innerHTML = `<div class="oled-drift"><img src="${$(".wordmark img")?.getAttribute("src") || "mark.svg"}" alt=""><b></b></div>`;
    document.body.append(v);
  }
  return v;
}
function oledSet(stage) {
  if (stage === OLED.stage) return;
  OLED.stage = stage;
  if (stage) oledVeil();
  document.body.classList.toggle("oled-dim", stage >= 1);
  document.body.classList.toggle("oled-idle", stage === 2);
  if (stage === 2) oledDrift();
}
function oledPoke() {
  OLED.t = Date.now();
  if (OLED.stage) { oledSet(0); return true; }
  return false;
}
function oledBusy() {
  return document.hidden || !!document.querySelector("#panel.open iframe") || [...document.querySelectorAll("video")].some(v => !v.paused && !v.ended);
}
/* the idle screen's mark and clock move to a new spot now and then, so they never sit on the same pixels either */
function oledDrift() {
  const d = $("#oledVeil .oled-drift");
  if (!d || OLED.stage !== 2) return;
  d.querySelector("b").textContent = new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  d.style.left = `${8 + Math.random() * 70}%`;
  d.style.top = `${10 + Math.random() * 72}%`;
}
function oledShift() {
  const on = oledOn();
  document.body.classList.toggle("oled-on", on);
  const [x, y] = on ? OLED_ORBIT[OLED.step++ % OLED_ORBIT.length] : [0, 0];
  document.body.style.setProperty("--oled-x", `${x * 2}px`);
  document.body.style.setProperty("--oled-y", `${y}px`);
}
function oledTick() {
  if (!oledOn()) return oledSet(0);
  if (oledBusy()) { OLED.t = Date.now(); return; }
  const idle = (Date.now() - OLED.t) / 60000, n = oledMinutes();
  oledSet(idle >= n + 5 ? 2 : idle >= n ? 1 : 0);
}
setInterval(oledTick, 5000);
setInterval(oledShift, 3 * 60000);
setInterval(oledDrift, 20000);
setTimeout(oledShift, 0);
for (const ev of ["mousemove", "pointerdown", "wheel", "touchstart"]) addEventListener(ev, () => oledPoke(), { passive: true, capture: true });
// the key that wakes the screen doesn't also press something you can't see
addEventListener("keydown", e => { if (oledPoke()) { e.preventDefault(); e.stopPropagation(); } }, true);
addEventListener("click", e => { if (e.target.closest?.("#oledVeil")) { e.preventDefault(); e.stopPropagation(); } }, true);
document.addEventListener("change", e => {
  if (e.target.name === "oled_care") { state.settings.oled_care = e.target.checked; oledShift(); oledPoke(); }
  if (e.target.name === "oled_dim") { state.settings.oled_dim = +e.target.value; oledPoke(); }
});
