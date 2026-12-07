/* Masterlog front end, part 8r: Masterlog 2.2 news outlets.
   News reads the gaming press by itself; here you turn outlets off, or add your own: paste a site's address and
   Masterlog finds its news feed. */
"use strict";

function outletPrefs() {
  const o = state.settings.news_outlets;
  return o && typeof o === "object" ? { off: Array.isArray(o.off) ? o.off : [], added: Array.isArray(o.added) ? o.added : [] } : { off: [], added: [] };
}
function saveOutlets(o) {
  state.settings.news_outlets = o;
  api?.set_pref("news_outlets", o);
}
function outletsHTML(note) {
  const o = outletPrefs(), off = new Set(o.off);
  const builtin = (newsState.data.breaking?.outlets || []).filter(x => x.builtin);
  const row = (name, extra) => `<li><label class="mswitch"><input type="checkbox" data-outlet="${esc(name)}" ${off.has(name) ? "" : "checked"}><i></i><span>${esc(name)}</span></label>${extra || ""}</li>`;
  return `<h2 id="subsTitle">News outlets</h2>
    <p class="muted">Masterlog reads these outlets' newest stories. Turn one off to hide it, or add any site that has a news feed: magazines, blogs, a studio's news page.</p>
    <ul class="sublist outlets">${builtin.map(x => row(x.name)).join("")}${o.added.map((a, i) => row(a.name, `<span class="fine">${esc(a.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 40))}</span><button type="button" class="ghost small" data-outdel="${i}">Remove</button>`)).join("")}</ul>
    <div class="row subadd"><input id="outAddQ" type="text" placeholder="Add an outlet, like www.gematsu.com" aria-label="Outlet address" autocomplete="off" spellcheck="false"><button type="button" class="primary small" id="outAdd">Add</button></div>
    <p class="fine" id="outNote" aria-live="polite">${esc(note || "")}</p>`;
}
function openOutlets(note) {
  $("#subsBody").innerHTML = outletsHTML(note);
  const d = $("#subsDialog");
  if (!d.open) d.showModal();
}
const reloadBreaking = () => loadNews("breaking", true);
async function addOutlet() {
  const q = $("#outAddQ"), btn = $("#outAdd"), text = q?.value.trim();
  if (!text) return;
  btn.disabled = true; $("#outNote").textContent = "Looking for its news feed…";
  const r = await Promise.resolve(api?.news_source_check(text)).catch(() => null) || { error: "Couldn't check that site." };
  btn.disabled = false;
  if (r.error) { $("#outNote").textContent = r.error; return; }
  const o = outletPrefs();
  if (o.added.some(a => a.url === r.url) || (newsState.data.breaking?.outlets || []).some(x => x.name.toLowerCase() === r.title.toLowerCase()))
    return openOutlets(`${r.title} is already on your list.`);
  let name = r.title;
  for (let n = 2; o.added.some(a => a.name === name); n++) name = `${r.title} ${n}`;
  saveOutlets({ ...o, added: [...o.added, { name, url: r.url }].slice(-30) });
  openOutlets(`Added ${name}. Latest: “${r.latest || ""}”`);
  reloadBreaking();
}
document.addEventListener("click", e => {
  if (e.target.closest("#outletsOpen")) return openOutlets();
  if (e.target.closest("#outAdd")) return addOutlet();
  const d = e.target.closest("[data-outdel]");
  if (d) {
    const o = outletPrefs(), added = o.added.slice(), gone = added.splice(+d.dataset.outdel, 1)[0];
    saveOutlets({ off: o.off.filter(n => n !== gone?.name), added });
    openOutlets(gone ? `Removed ${gone.name}.` : "");
    reloadBreaking();
  }
});
document.addEventListener("change", e => {
  const t = e.target;
  if (!t.matches?.("[data-outlet]")) return;
  const o = outletPrefs(), off = new Set(o.off);
  t.checked ? off.delete(t.dataset.outlet) : off.add(t.dataset.outlet);
  saveOutlets({ ...o, off: [...off] });
  reloadBreaking();
});
document.addEventListener("keydown", e => { if (e.target.id === "outAddQ" && e.key === "Enter") { e.preventDefault(); addOutlet(); } });
