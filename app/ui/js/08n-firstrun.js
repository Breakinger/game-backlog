/* Masterlog front end, part 8n: Masterlog 2.2 first run.
   A new library starts with three equal ways in: add games by hand (a quick form right here), link accounts
   (optional, any time later in Settings), or bring the library from another device. It also offers Simple mode. */
"use strict";

const firstRun = { active: false, added: [] };
const QUICK_STATUS = [["Library", "Backlog"], ["Playing", "Playing"], ["Completed", "Completed"], ["Wishlist", "Wishlist"]];
const welcomeBase = welcomeHTML;
welcomeHTML = () => {
  if (state.error || (state.settings.sheet_url && !firstRun.active) || !api) return welcomeBase();
  return firstRunHTML();
};
function firstRunHTML() {
  const plats = opts("games", "platform"), last = uiGet("quick_platform", "Steam");
  return `<div class="welcome firstrun">
    <h1>Welcome to Masterlog</h1>
    <p class="intro">Keep track of what you play, what you finished and what you want next. Pick any way to start; the others are there whenever you like.</p>
    <div class="frchoices">
      <section class="frcard frmain">
        <h2>Add games by hand</h2>
        <p class="fine">Type a name and press Enter. Nothing to link, nothing to sign in to.</p>
        <form class="quickadd" id="quickAdd" autocomplete="off">
          <input name="name" type="text" required placeholder="Game name" aria-label="Game name">
          <div class="chiprow" role="radiogroup" aria-label="Status">${QUICK_STATUS.map(([v, l], i) => `<label class="mchip" style="--c:${STATUS_COLOR[v]}"><input type="radio" name="status" value="${v}" ${i ? "" : "checked"}><span>${l}</span></label>`).join("")}</div>
          <label class="qplat">Platform<select name="platform">${plats.map(p => `<option value="${esc(p)}" ${p === last ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></label>
          <button class="primary" type="submit">Add</button>
        </form>
        <ul class="qadded" id="quickAdded">${firstRun.added.map(n => `<li>✓ ${esc(n)}</li>`).join("")}</ul>
        ${firstRun.added.length ? `<button type="button" class="primary" id="frDone">Done, show my games</button>` : ""}
      </section>
      <section class="frcard">
        <h2>Link your accounts</h2>
        <p class="fine">Optional. Steam, PlayStation, Xbox, GOG, Epic and itch.io can fill your library for you, with hours and achievements. You can link them later in Settings → Accounts, or never.</p>
        <button type="button" class="ghost" id="frLink">Link accounts…</button>
      </section>
      <section class="frcard">
        <h2>Already use Masterlog?</h2>
        <p class="fine">Bring your library from your other PC or Deck.</p>
        <form class="welcome-link" id="wLinkForm"><input id="wLink" type="url" required placeholder="Your Masterlog link (script.google.com/…)" aria-label="Your Masterlog link"><button class="ghost" type="submit">Connect</button></form>
        <button type="button" class="ghost small" id="wPair">Copy over Wi-Fi instead</button>
      </section>
    </div>
    <label class="frsimple check"><input type="checkbox" id="frSimple" ${simpleOn() ? "checked" : ""}> <span><b>Simple mode</b>: just Backlog, Completed and Wishlist, like a plain list. Everything else stays out of sight. Change it any time in Settings → Sound &amp; look.</span></label>
  </div>`;
}
async function quickAdd(form) {
  const name = form.elements.name.value.trim();
  if (!name) return;
  const status = form.querySelector("input[name=status]:checked")?.value || "Library", platform = form.elements.platform.value;
  const values = { name, status, platform };
  if (!CONSOLES.has(platform)) values.play_on = "PC";
  const btn = form.querySelector("button[type=submit]"); btn.disabled = true;
  const res = await Promise.resolve(api?.add("games", values)).catch(e => ({ error: String(e) }));
  btn.disabled = false;
  if (!res || res.error) return toast(`Couldn't add: ${res?.error || "no connection"}`, "err");
  firstRun.active = true;
  firstRun.added.push(name);
  uiSet("quick_platform", platform);
  try { FX.play.save(); } catch {}
  await sync(true);
  const keep = form.querySelector("input[name=status]:checked")?.value;
  render();
  const f = $("#quickAdd");
  if (f) { if (keep) f.querySelector(`input[name=status][value="${keep}"]`).checked = true; f.elements.name.focus(); }
}
function finishFirstRun() {
  firstRun.active = false;
  api?.set_pref("first_run_done", true);
  state.view = simpleOn() ? "backlog" : "home";
  render();
}
const firstRunBind = bindWelcome;
bindWelcome = () => {
  firstRunBind();
  $("#quickAdd")?.addEventListener("submit", e => { e.preventDefault(); quickAdd(e.target); });
  $("#frDone")?.addEventListener("click", finishFirstRun);
  $("#frLink")?.addEventListener("click", () => openSettings(false, "accounts"));
  $("#frSimple")?.addEventListener("change", e => { state.settings.simple_mode = e.target.checked; api?.set_pref("simple_mode", e.target.checked); applySimple(); });
};
// while you're adding your first games, stay on this screen until you press Done
const firstRunRender = renderView;
renderView = () => {
  if (firstRun.active && state.catalog === "games") { renderTabs(); $("#view").innerHTML = welcomeHTML(); bindWelcome(); return; }
  firstRunRender();
};
