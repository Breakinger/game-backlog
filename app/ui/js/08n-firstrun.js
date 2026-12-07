/* Masterlog front end, part 8n: Masterlog 2.2 first run.
   A new library starts with three equal ways in: add games by hand (a quick form right here), link accounts
   (optional, any time later in Settings), or bring the library from another device. It also offers Simple mode. */
"use strict";

const firstRun = { active: false, added: [], fresh: false };
const QUICK_STATUS = [["Library", "Backlog"], ["Playing", "Playing"], ["Completed", "Completed"], ["Wishlist", "Wishlist"]];
const welcomeBase = welcomeHTML;
welcomeHTML = () => {
  if (state.error || (state.settings.sheet_url && !firstRun.active) || !api) return welcomeBase();
  return firstRunHTML();
};
const FR_ICON = {
  link: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4.5 4.5 0 0 0 6.4 0l3.2-3.2a4.5 4.5 0 0 0-6.4-6.4L12 5.6"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3.2 3.2a4.5 4.5 0 0 0 6.4 6.4l1.2-1.2"/></svg>`,
  sync: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="5" width="11" height="8" rx="1.5"/><path d="M6 17h4"/><rect x="15.5" y="8" width="6" height="11" rx="1.5"/><path d="M18.5 16.5h0"/></svg>`,
};
/* the games you add stand on a little shelf, spine out, in their platform's colours */
function frSpine(it, i) {
  const p = plat(it.platform);
  return `<li class="frspine${i === firstRun.added.length - 1 && firstRun.fresh ? " fresh" : ""}" style="--sp:${p.chip};--st:${p.chipText || "#fff"}" title="${esc(`${it.name} · ${p.label} · ${it.status === "Library" ? "Backlog" : it.status}`)}">
    <span class="sptop">${esc(p.label.replace("PlayStation ", "PS").replace("Nintendo ", ""))}</span><span class="spname">${esc(it.name)}</span></li>`;
}
function firstRunHTML() {
  const plats = opts("games", "platform"), last = uiGet("quick_platform", "Steam"), n = firstRun.added.length;
  const blanks = Math.max(0, 7 - n);
  return `<div class="welcome firstrun">
    <header class="frhero"><img class="frdisc" src="${esc($(".intro-mark")?.getAttribute("src") || "logo.svg")}" alt=""><div><h1>Welcome to Masterlog</h1>
      <p class="intro">Keep track of what you play, what you finished and what you want next. Start any way you like; the others wait for you.</p></div></header>
    <div class="frchoices">
      <section class="frcard frmain">
        <h2>Add games by hand</h2>
        <p class="fine">Type a name and press Enter. Nothing to link, nothing to sign in to.</p>
        <form class="quickadd" id="quickAdd" autocomplete="off">
          <div class="qline"><input name="name" type="text" required placeholder="Game name" aria-label="Game name"><button class="primary" type="submit">Add</button></div>
          <div class="chiprow" role="radiogroup" aria-label="Status">${QUICK_STATUS.map(([v, l], i) => `<label class="mchip" style="--c:${STATUS_COLOR[v]}"><input type="radio" name="status" value="${v}" ${i ? "" : "checked"}><span>${l}</span></label>`).join("")}</div>
          <label class="qplat">Platform<select name="platform">${plats.map(p => `<option value="${esc(p)}" ${p === last ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></label>
        </form>
        <div class="frshelf"><ul class="qadded" id="quickAdded" aria-label="Games you added">${firstRun.added.map(frSpine).join("")}${"<li class=\"frspine blank\" aria-hidden=\"true\"></li>".repeat(blanks)}</ul>
          <p class="frshelfnote">${n ? `${n} ${n === 1 ? "game" : "games"} on your shelf` : "Your games land here"}</p></div>
        ${n ? `<button type="button" class="primary frgo" id="frDone">Done, show my games</button>` : ""}
      </section>
      <section class="frcard frside">
        <span class="fricon">${FR_ICON.link}</span>
        <h2>Link your accounts</h2>
        <p class="fine">Optional. Steam, PlayStation, Xbox, GOG, Epic and itch.io can fill your library for you, with hours and achievements. Link them later in Settings → Accounts, or never.</p>
        <button type="button" class="ghost" id="frLink">Link accounts…</button>
      </section>
      <section class="frcard frside">
        <span class="fricon">${FR_ICON.sync}</span>
        <h2>Already use Masterlog?</h2>
        <p class="fine">Bring your library over from your other PC or Deck.</p>
        <form class="welcome-link" id="wLinkForm"><input id="wLink" type="url" required placeholder="Your Masterlog link (script.google.com/…)" aria-label="Your Masterlog link"><button class="ghost" type="submit">Connect</button></form>
        <button type="button" class="ghost small" id="wPair">Copy over Wi-Fi instead</button>
      </section>
    </div>
    <label class="frsimple mswitch"><input type="checkbox" id="frSimple" ${simpleOn() ? "checked" : ""}><i></i>
      <span class="frsimpletext"><b>Simple mode</b><small>Just three lists, like a plain spreadsheet. Everything else stays out of sight. Change it any time in Settings → Sound &amp; look.</small></span>
      <span class="frmini" aria-hidden="true"><em>Backlog</em><em>Completed</em><em>Wishlist</em></span></label>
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
  firstRun.added.push({ name, platform, status });
  firstRun.fresh = true;
  uiSet("quick_platform", platform);
  try { FX.play.save(); } catch {}
  await sync(true);
  const keep = form.querySelector("input[name=status]:checked")?.value;
  render();
  firstRun.fresh = false;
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
