/* Masterlog front end, part 8e: Masterlog 2.0 friends: your Steam and PlayStation friends (read-only), who's online and
   playing what, which of your games they have, and your Steam Family by owner (who owns what). */
"use strict";

const friendState = { data: null, at: 0, poll: null };
const SRC_NAME = { steam: "Steam", psn: "PlayStation" };
async function loadFriends(force) {
  if (!api?.friends) return;
  if (!force && friendState.data && Date.now() - friendState.at < 60e3) return;
  const d = await Promise.resolve(api.friends(!!force)).catch(() => null);
  if (!d) return;
  const before = JSON.stringify(friendState.data?.list?.map(p => p.id + p.state + p.game) || []);
  friendState.data = d; friendState.at = Date.now();
  const changed = before !== JSON.stringify(d.list.map(p => p.id + p.state + p.game));
  if (state.view === "friends" && (changed || force)) bgRender();
  else if (state.view === "home") paintFriendChip();
  clearTimeout(friendState.poll);
  if (d.busy) friendState.poll = setTimeout(() => { friendState.at = 0; loadFriends(); }, 4000);
}
const friendsOf = g => friendState.data?.owners?.[g.name] || [];
const onlineFriends = () => (friendState.data?.list || []).filter(p => p.state !== "offline");

function friendCard(p) {
  const mine = p.game && state.games.find(g => rankKey(g.name) === rankKey(p.game));
  const line = p.state === "playing" ? `Playing <b>${esc(p.game)}</b>` : p.state === "offline" ? "Offline" : p.state === "away" ? "Away" : p.state === "busy" ? "Busy" : "Online";
  return `<article class="fcard ${p.state}">
    ${p.avatar ? `<img src="${esc(p.avatar)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="fav">${esc(p.name.slice(0, 1).toUpperCase())}</span>`}
    <div>${p.url ? `<button type="button" class="linkish fname" data-url="${esc(p.url)}" title="Open ${esc(p.name)}'s profile">${esc(p.name)}</button>` : `<b class="fname">${esc(p.name)}</b>`}<small class="fsrc ${p.src}">${SRC_NAME[p.src]}${p.platform ? ` · ${esc(p.platform)}` : ""}</small>
      <span class="fline">${line}</span>
      ${mine ? `<button type="button" class="linkish" data-open="${mine.id}" data-kind="game">In your library</button>` : ""}
      ${p.games != null && p.games ? `<small class="fine">${p.games} ${p.src === "psn" ? "games with trophies" : "games"}</small>` : ""}</div>
  </article>`;
}
function familyByOwner() {
  const d = familyState.data;
  if (!d?.apps?.length) return [];
  const mineKeys = new Set(state.games.map(g => rankKey(g.name))), items = familyItems(), by = new Map();
  for (const a of d.apps) for (const o of a.owners || []) {
    if (!by.has(o)) by.set(o, { owner: o, items: [], also: 0 });
    const e = by.get(o);
    if (mineKeys.has(rankKey(a.name))) e.also++;
    else { const it = items.find(x => x.name === a.name); if (it) e.items.push(it); }
  }
  return [...by.values()].sort((a, b) => b.items.length + b.also - a.items.length - a.also);
}
function friendsHTML() {
  const d = friendState.data, list = d?.list || [], on = list.filter(p => p.state !== "offline"), off = list.filter(p => p.state === "offline");
  const src = d?.sources || {}, linked = d?.linked || {};
  const notes = ["steam", "psn"].map(s => !linked[s] ? `<p class="fine">Link ${SRC_NAME[s]} in Settings → Accounts to see your ${SRC_NAME[s]} friends here. <button type="button" class="linkish" data-open-accounts>Accounts</button></p>`
    : src[s]?.error ? `<p class="fine warn">${SRC_NAME[s]}: ${esc(src[s].error)}</p>` : "").join("");
  const fam = familyByOwner(), fd = familyState.data || {};
  const famBlock = !fd.linked ? `<p class="fine">Sign in to your Steam Family in Settings → Accounts to see who shares what. <button type="button" class="primary small" data-famlink>Sign in to Steam</button></p>`
    : fd.none ? `<p class="fine">You're not in a Steam Family.</p>`
    : !fam.length ? `<p class="fine">No shared games yet.</p>`
    : fam.map(f => `<section class="blane famlane" style="--c:#66C0F4"><header><h2>${esc(f.owner)}</h2><span class="count">${f.items.length}</span>
        <small>${f.items.length ? "shares these with you" : "shares nothing you don't have"}${f.also ? ` · ${f.also} more you own too` : ""}</small></header>
        ${f.items.length ? lazyCases(f.items, "grid", 18) : ""}</section>`).join("");
  return `<section class="friends">
    <header class="fhead"><h2>Friends</h2><span class="count">${on.length} online · ${list.length} in all</span>
      <button type="button" class="ghost small" data-frefresh ${d?.busy ? "disabled" : ""}>${d?.busy ? "Checking…" : "Check now"}</button></header>
    ${notes}
    ${!d ? `<p class="loading"><span class="spinner"></span>Looking up your friends…</p>` : !list.length ? (linked.steam || linked.psn ? `<p class="empty">${d.busy ? "Looking up your friends…" : "No friends found yet."}</p>` : "") : ""}
    ${on.length ? `<div class="fgrid">${on.map(friendCard).join("")}</div>` : list.length ? `<p class="fine">Nobody's online right now.</p>` : ""}
    ${off.length ? `<details class="foff"><summary>Offline (${off.length})</summary><div class="fgrid">${off.map(friendCard).join("")}</div></details>` : ""}
    <p class="fine">Read-only: Masterlog only looks. Steam shows a friend's games when their game details are public; PlayStation only shows the games they have trophies in.</p>
  </section>
  <section class="famsec"><header class="fhead"><h2>Steam Family</h2>${fd.family ? `<span class="count">${esc(fd.family)}</span>` : ""}</header>
    <p class="fine">Who owns what. Covers are games a member shares that aren't in your library; right-click one to add it.</p>${famBlock}</section>`;
}
// the game's page: which friends have it
function friendsOnGameHTML(g) {
  const who = friendsOf(g);
  if (!who.length) return "";
  const own = who.filter(w => w.how === "owns"), played = who.filter(w => w.how !== "owns");
  return `<div class="ovfriends"><b>Friends who have it</b>${own.length ? `<span>${own.map(w => esc(w.name)).join(", ")} <small>(Steam)</small></span>` : ""}${played.length ? `<span>${played.map(w => esc(w.name)).join(", ")} <small>(played on PlayStation)</small></span>` : ""}</div>`;
}
const gameOverviewBase = gameOverviewHTML;
gameOverviewHTML = g => gameOverviewBase(g).replace(`<div class="flags">`, friendsOnGameHTML(g) + `<div class="flags">`);
// Home: a chip for friends who are online
function friendChip() {
  const on = onlineFriends(), playing = on.filter(p => p.state === "playing");
  if (!on.length) return "";
  return `<button class="goalchip friendchip" data-view-go="friends" title="${esc(playing.map(p => `${p.name}: ${p.game}`).join("\n"))}"><i class="dot"></i>${on.length} ${on.length === 1 ? "friend" : "friends"} online${playing.length ? ` · ${playing.length} playing` : ""}</button>`;
}
function paintFriendChip() {
  const bar = $(".homebar");
  if (!bar) return;
  bar.querySelector(".friendchip")?.remove();
  const html = friendChip();
  if (html) bar.insertAdjacentHTML("beforeend", html);
}
document.addEventListener("click", e => {
  if (e.target.closest("[data-frefresh]")) { friendState.at = 0; loadFriends(true); const b = e.target.closest("[data-frefresh]"); b.disabled = true; b.textContent = "Checking…"; return; }
  const vg = e.target.closest("[data-view-go]"); if (vg) return go(vg.dataset.viewGo);
  if (e.target.closest("[data-open-accounts]")) return openSettings(false, "accounts");
});
