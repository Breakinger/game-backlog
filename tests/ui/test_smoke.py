"""Opens the real app (dev/preview.html, on the stand-in library) in Chromium and walks through it: every view,
the game panel and its tabs, Modify, every settings tab, controller navigation, multi-select, the Game of the
Year chooser, the events banner. Fails on any script error, or when a part that should appear doesn't."""
import json
import os
import pathlib

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = (ROOT / "dev" / "preview.html").as_uri()
PAD = """
window.__pad = { connected: true, id: 'test', index: 0, mapping: 'standard', axes: [0,0,0,0], buttons: Array.from({length:17}, () => ({pressed:false, value:0})) };
navigator.getGamepads = () => [window.__pad];
// hold each press for a few frames: a slow headless machine can draw fewer than 10 frames a second,
// and a press that starts and ends between two frames is never seen
const frames = n => new Promise(r => { const f = () => --n ? requestAnimationFrame(f) : r(); requestAnimationFrame(f); });
window.tap = async (i) => { __pad.buttons[i].pressed = true; await frames(3); __pad.buttons[i].pressed = false; await frames(3); };
"""


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.add_init_script(PAD)
        pg.goto(URL)
        pg.wait_for_timeout(2500)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_home(page):
    assert page.locator(".hero, .shelf").count()
    assert page.evaluate("!!document.querySelector('#eventsHome')")
    ok(page)


@pytest.mark.parametrize("view", ["backlog", "played", "library", "wishlist", "deals", "soon", "ranking", "stats", "home"])
def test_every_view(page, view):
    page.evaluate(f"go('{view}'); 1")
    page.wait_for_timeout(700)
    assert page.locator("#view").inner_html().strip()
    ok(page)


def test_list_mode(page):
    page.evaluate("state.mode = 'list'; go('library'); 1")
    page.wait_for_timeout(600)
    assert page.locator("table.sheet").count()
    page.evaluate("state.mode = 'covers'; go('home'); 1")
    ok(page)


def test_panel_and_tabs(page):
    gid = page.evaluate("state.games.find(g => g.name === 'Elden Ring').id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(900)
    for tab in ["overview", "ratings", "dlc", "watch", "wiki", "news", "edit"]:
        page.evaluate(f"showPanelTab('{tab}'); 1")
        page.wait_for_timeout(500)
    assert page.locator("#panel [name=status]").count()
    page.evaluate("closePanel(); 1")
    ok(page)


def test_settings_tabs(page):
    tabs = page.evaluate("[...document.querySelectorAll('#settings [data-stab]')].map(b => b.dataset.stab)")
    for t in tabs:
        page.evaluate(f"openSettings(false, '{t}'); 1")
        page.wait_for_timeout(300)
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_controller(page):
    page.evaluate("go('home'); dispatchEvent(new Event('gamepadconnected')); 1")
    page.wait_for_timeout(300)
    page.evaluate("tap(15)"); page.wait_for_timeout(300)
    assert page.evaluate("document.activeElement !== document.body")
    page.evaluate("go('library'); 1"); page.wait_for_timeout(600)
    page.evaluate("tap(15)"); page.wait_for_timeout(300)
    assert page.evaluate("document.activeElement.classList.contains('case')")
    page.evaluate("tap(2)"); page.wait_for_timeout(300)
    assert page.evaluate("!!document.getElementById('ctx')")
    page.evaluate("tap(1)"); page.wait_for_timeout(300)
    page.evaluate("tap(0)"); page.wait_for_timeout(700)
    assert page.evaluate("$('#panel').classList.contains('open')")
    page.evaluate("tap(1)"); page.wait_for_timeout(500)
    ok(page)


def test_multi_select(page):
    page.evaluate("go('library'); 1")
    page.wait_for_timeout(800)
    cases = page.locator("#view .grid .case")
    cases.nth(0).click(modifiers=["Shift"])
    cases.nth(2).click(modifiers=["Shift"])
    assert page.locator("#view .case.sel").count() >= 2
    page.keyboard.press("Escape")
    ok(page)


def test_game_of_the_year(page):
    page.evaluate("go('stats'); 1")
    page.wait_for_timeout(1200)
    assert page.locator("#gotyHistory .gyear").count()
    page.evaluate("openGotyPick(2022); 1")
    page.wait_for_timeout(900)
    assert page.locator("#gotyDialog[open]").count()
    page.evaluate("$('#gotyDialog').close(); 1")
    ok(page)


def test_books(page):
    page.evaluate("switchCatalog('books'); 1")
    page.wait_for_timeout(800)
    page.evaluate("switchCatalog('games'); 1")
    ok(page)


def test_card_idling(page):
    page.keyboard.press("Escape")
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    page.click("#cardsBtn")
    page.wait_for_selector("#cardsDialog[open] .crow")
    assert page.locator("#cardsDialog .crow").count() >= 2
    assert page.locator("#cardsBar [data-cards]").count() >= 1
    page.check("#cardsDialog [data-cskip]") if page.locator("#cardsDialog [data-cskip]:not(:checked)").count() else None
    page.evaluate("document.querySelector('#cardsDialog').close()")
    ok(page)


def test_diagnostics(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    page.click("#settingsBtn")
    page.click("[data-stab=health]")
    page.click("[data-diag=show]")
    page.wait_for_function("document.querySelector('#diagText').value.length > 20")
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    ok(page)


def test_reruns(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('backlog'); 1")
    page.wait_for_timeout(900)
    assert page.locator("#view .case .ngplus").count() >= 1
    page.evaluate("openPanel('game', document.querySelector('#view .case:has(.ngplus)').dataset.id); 1")
    page.wait_for_selector("#runSec")
    page.evaluate("document.querySelector('[data-runnew]').click()")
    page.wait_for_selector("#runFormEl")
    page.click("#runFormEl .rk:has(input[value=Expansion]) span")
    assert page.locator("#runFormEl .rfor:not([hidden])").count() == 1
    page.evaluate("openRunForm('log'); 1")
    page.wait_for_selector("#runFormEl input[name=finished_on]")
    page.check("#runFormEl input[name=date_unknown]")
    assert page.locator("#runFormEl input[name=finished_on]").is_disabled()
    page.evaluate("closePanel(); go('home'); 1")
    page.wait_for_timeout(600)
    ok(page)


def test_import_select_all(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); state.candidates = [{id:'steam:1',name:'Hollow Knight',platform:'Steam',source:'steam'},{id:'steam:2',name:'Celeste',platform:'Steam',source:'steam'}]; openImport(null); 1")
    page.wait_for_selector("#importDialog[open] .itile")
    page.check("[data-impall=all]")
    assert page.locator(".itile[aria-checked=true]").count() == page.locator(".itile").count()
    assert not page.locator("#impAdd").is_disabled()
    page.uncheck("[data-impall=all]")
    assert page.locator(".itile[aria-checked=true]").count() == 0
    page.evaluate("$('#importDialog').close(); 1")
    ok(page)


def test_wishlist_lanes_and_store_search(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('wishlist'); 1")
    page.wait_for_timeout(800)
    assert page.locator("#view .blane").count() >= 1
    page.fill("#wfindQ", "Hollow Knight")
    page.wait_for_selector("#wfindRes .wfcard")
    page.evaluate("go('home'); 1")
    ok(page)


def test_franchise_links(page):
    gid = page.evaluate("state.games.find(g => g.status !== 'Wishlist').id")
    page.evaluate(f"go('library'); openPanel('game', {gid}); 1")
    page.wait_for_selector("#ovFamily .relchip")
    page.click("#ovFamily [data-rel=franchise]")
    page.wait_for_selector("[data-unpin=related]")
    page.evaluate("state.filter.related = null; go('home'); 1")
    ok(page)


def test_background_refresh_keeps_an_open_form(page):
    """The rerun form (and its dropdowns) must survive a background sync: it used to vanish mid-choice."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    gid = page.evaluate("state.games.find(g => g.status === 'Completed').id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_selector("#runSec")
    page.evaluate("openRunForm('plan'); 1")
    page.wait_for_selector("#runFormEl")
    page.focus("#runFormEl select[name=priority]")
    page.evaluate("state.games[0].notes = 'changed in the sheet'; bgRender(true); 1")
    page.wait_for_timeout(400)
    assert page.locator("#runFormEl").count() == 1                 # still there, nothing redrew under it
    page.evaluate("setBackground(true); setBackground(false); closePanel(); go('home'); 1")
    ok(page)


def test_picking_a_run_type_keeps_the_panel_in_place(page):
    """Clicking Vanilla / Modded / Expansion used to scroll the panel's frame and slide everything out of view."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    gid = page.evaluate("state.games.find(g => g.status === 'Completed').id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_selector("[data-runnew]", state="visible")
    page.wait_for_timeout(900)          # the panel slides in
    page.click("[data-runnew]")
    page.wait_for_selector("#runFormEl")
    for kind in ("Modded", "Expansion", "Vanilla"):
        page.click(f"#runFormEl .rk:has(input[value={kind}]) span")
        assert page.evaluate("[document.querySelector('#panel').scrollTop, document.querySelector('.cv-info').scrollTop]") == [0, 0]
        assert page.evaluate("document.querySelector('#runFormEl').getBoundingClientRect().top") > 0
    page.evaluate("closePanel(); go('home'); 1")
    ok(page)


def test_reopening_right_after_closing_keeps_the_panel(page):
    """Closing and opening a game within a quarter of a second used to leave the panel hidden."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); go('library'); 1")
    gid = page.evaluate("state.games[0].id")
    page.evaluate(f"openPanel('game', {gid}); closePanel(); openPanel('game', {gid}); 1")
    page.wait_for_timeout(500)
    assert "open" in page.evaluate("document.querySelector('#panel').className").split()
    page.evaluate("closePanel(); go('home'); 1")
    ok(page)


def test_xbox(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    page.wait_for_timeout(800)
    assert "XBOX SERIES X|S" in page.locator("#view").inner_text().upper()
    assert page.evaluate("PLAT_LEAVES.filter(l => state.games.some(l.match)).map(l => l.key)").count("xbox") == 1
    gid = page.evaluate("state.games.find(g => g.platform === 'Xbox Series').id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(900)
    page.evaluate("showPanelTab('ratings'); 1")
    page.wait_for_timeout(400)
    assert page.locator("#panel .bigdisc.disc-xbox").count()
    page.evaluate("closePanel(); go('deals'); 1")
    page.wait_for_selector("#view .gptag")
    assert "On Game Pass" in page.locator("#view").inner_text()
    # linking: a code to type at microsoft.com/link, then Masterlog picks the sign-in up on its own
    page.evaluate("go('home'); openSettings(false, 'accounts'); 1")
    page.wait_for_selector("[data-linkopen=xbox]")
    page.click("[data-linkopen=xbox]")
    page.click("[data-link=xbox]")
    page.wait_for_selector("[data-linkform=xbox] .xbcode .code")
    assert page.locator("[data-linkform=xbox] .xbcode .code").inner_text() == "ABCD1234"
    page.wait_for_function("!document.querySelector('[data-linkform=xbox] .xbcode') || document.querySelector('[data-linkform=xbox] .xbcode').hidden", timeout=9000)
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_older_platforms(page):
    """PS1, PS3 and GameCube games get their own cases, discs, filters and shelves; Wii and Wii U stay out of the
    filters until you have a game on them, but you can still pick them in Modify."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    # big grids fill in while the page is idle; the platform's name on a case band gives way to cover art, so check cases
    page.wait_for_function("['GameCube', 'PS3', 'PS1'].every(p => document.querySelector('#view .case.p-' + p))", timeout=8000)
    leaves = page.evaluate("[...document.querySelectorAll('#view [data-pleaf]')].map(b => b.dataset.pleaf)")
    assert {"ps1", "ps3", "gcn"} <= set(leaves) and not {"wii", "wiiu"} & set(leaves)
    for plat, disc in (("PS1", "ps1"), ("PS3", "ps3"), ("GameCube", "gcn")):
        assert page.locator(f"#view .case.p-{plat} .media.disc.{disc}").count()
        gid = page.evaluate(f"state.games.find(g => g.platform === '{plat}').id")
        page.evaluate(f"openPanel('game', {gid}); 1")
        page.wait_for_timeout(700)
        assert page.locator(f"#panel .bigdisc.disc-{disc}").count()
        page.evaluate("closePanel(); 1")
        page.wait_for_timeout(350)
    # filtering by PS1 keeps only the PS1 game
    page.click("#view [data-pleaf=ps1]")
    page.wait_for_timeout(500)
    plats = page.evaluate("filtered().map(g => g.platform)")
    assert plats and set(plats) == {"PS1"}
    page.evaluate("state.filter.plats.clear(); go('library'); 1")
    # shelves in Walk the shelves: PS1 discs sit with the PS2 games
    titles = page.evaluate("walkSections().map(s => s.title)")
    assert "PS2 & PS1" in titles and "GameCube" in titles and "PS3" in titles
    # Modify offers every platform, even ones the sheet doesn't list yet
    assert {"PS1", "PS3", "Wii", "Wii U", "GameCube"} <= set(page.evaluate("opts('games', 'platform')"))
    assert page.evaluate("CONSOLES.has('Wii U') && PLAT_RANK.indexOf('PS1') === PLAT_RANK.indexOf('PS2') + 1")
    page.evaluate("go('stats'); 1")
    page.wait_for_timeout(600)
    side = page.locator("#view .side section", has_text="Where you'll play the rest").inner_text().split("PS4 discs")[0]
    assert "PlayStation 3" in side and "GameCube" in side and "Wii U" not in side
    page.evaluate("go('home'); 1")


def test_leaks_blocked_says_what_reddit_said(page):
    """When Reddit turns every way in away, the tab says what it answered and the time it tries again."""
    page.evaluate("switchCatalog('news'); go('leaks'); 1")
    page.wait_for_selector("#newsBody .nitem", timeout=5000)
    page.evaluate("""newsState.data.leaks = { subs: newsState.data.leaks.subs, items: [], errors: ['r/DCULeaks: blocked'],
                     why: 'json: HTTP 403; rss: HTTP 429', retry: Math.floor(new Date(2026, 11, 2, 21, 40).getTime() / 1000) };
                     paintNews('leaks'); 1""")
    msg = page.locator("#newsBody .nerr").first.inner_text()
    assert "r/DCULeaks" in msg and "What Reddit said: json: HTTP 403; rss: HTTP 429" in msg
    assert "tries again at" in msg and "40" in msg and "few minutes" not in msg
    # the way out: your subreddits in a Reddit window inside Masterlog
    page.click("#redditOpen2")
    assert page.evaluate("window.__ml_reddit_window") == 1
    page.click("#redditOpen")
    assert page.evaluate("window.__ml_reddit_window") == 2
    page.evaluate("newsState.data.leaks = null; go('home'); 1")


def test_leaks_and_rumors(page):
    """Your subreddits: posts only, discussion hidden, flair chips filter, the reader opens inside Masterlog."""
    page.evaluate("switchCatalog('news'); go('leaks'); 1")
    page.wait_for_selector("#newsBody .nitem", timeout=5000)
    assert page.locator(".news-head h1").inner_text() == "Leaks and rumors"
    titles = page.locator("#newsBody .nitem h3").all_inner_texts()
    assert titles and not any("What do you all think" in t for t in titles)   # Discussion flair starts off
    assert "hidden" in page.locator(".nhid").inner_text()
    # compact rows: no pictures, and each subreddit has its own color, the same on its row and its filter chip
    assert page.locator("#newsBody .nrow").count() and not page.locator("#newsBody img, #newsBody .nthumb").count()
    colors = page.evaluate("[...document.querySelectorAll('#newsBody .nrow')].map(r => [r.querySelector('.nsub').textContent, r.style.getPropertyValue('--sub')])")
    by_sub = {}
    for sub, c in colors:
        assert by_sub.setdefault(sub, c) == c and c
    assert len(set(by_sub.values())) == len(by_sub) == 4
    chip = page.evaluate("[...document.querySelectorAll('.subchip')].map(c => [c.dataset.nsrc, c.style.getPropertyValue('--sub')])")
    assert all(by_sub[s] == c for s, c in chip if s in by_sub)
    assert not page.locator("#newsBody .nmeta").filter(has_text="comments").count()
    page.click("[data-nkind=rumor]")
    kinds = page.evaluate("[...document.querySelectorAll('#newsBody .nflair:not(.sp)')].map(e => e.className)")
    assert kinds and all("f-rumor" in k for k in kinds)
    page.click("[data-nkind=all]")
    # open a post (not a spoiler one): the reader shows its text, no comments, and links out
    page.locator("#newsBody .nitem:not(.spoiler)").filter(has_text="feudal Japan").first.click()
    page.wait_for_selector("#leakDialog[open]")
    body = page.locator("#leakBody")
    assert body.locator("b").filter(has_text="spring showcase").count() and body.locator("blockquote").count() and body.locator("li").count() == 2
    assert body.locator(".rspoil").count()
    assert page.locator("#leakActs [data-url]").filter(has_text="View on Reddit").count()
    page.click("#leakDialog button[value=cancel]")
    # a spoiler post: the first click only reveals it
    sp = page.locator("#newsBody .nitem.spoiler").first
    sp.click()
    page.wait_for_timeout(100)
    assert not page.evaluate("document.querySelector('#leakDialog').open")
    # Subreddits: turn Discussion on, follow one, unfollow one
    page.click("#subsOpen")
    page.wait_for_selector("#subsDialog[open]")
    assert page.locator(".sublist > li").count() == 4
    page.locator(".sublist > li").first.locator("[data-f=Discussion]").click()
    assert page.locator("#newsBody .nitem h3").filter(has_text="What do you all think").count()
    page.fill("#subAddQ", "r/GamesLeaks")
    page.click("#subAdd")
    page.wait_for_function("document.querySelectorAll('.sublist > li').length === 5")
    assert "Following r/GamesLeaks" in page.locator("#subNote").inner_text()
    page.locator(".sublist > li").filter(has_text="r/GamesLeaks").locator("[data-unsub]").click()
    page.wait_for_function("document.querySelectorAll('.sublist > li').length === 4")
    page.click("#subsDialog button[value=cancel]")
    page.evaluate("switchCatalog('games'); 1")
    ok(page)


def test_filters_show_owned_platforms_only(page):
    """The platform filters list only platforms you own a game on: a wishlist game doesn't count, Xbox isn't always
    shown, and a group or launcher with nothing owned disappears. A platform you're filtering by stays."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); 1")
    saved = page.evaluate("JSON.stringify(state.games.map(g => [g.status, g.platform, g.play_on]))")
    leaves = lambda: set(page.evaluate("[...document.querySelectorAll('#view [data-pleaf]')].map(b => b.dataset.pleaf)"))
    groups = lambda: page.evaluate("[...document.querySelectorAll('#view .phead, #view .psubhead')].map(b => b.textContent)")
    try:
        # nothing owned on Xbox Series / One or Xbox PC (wishlist only), nothing at all on Epic or GOG
        page.evaluate("""state.games.forEach(g => {
            if (['Xbox Series', 'Xbox One', 'Xbox PC'].includes(g.platform)) g.status = 'Wishlist';
            if (['Epic Games', 'GOG'].includes(g.platform)) { g.platform = 'Steam'; }
            if (['Switch', 'Switch 2'].includes(g.platform)) g.status = 'Wishlist';
            if (g.play_on === 'Steam Deck') g.play_on = 'PC';
        }); state.filter.plats.clear(); go('library'); 1""")
        page.wait_for_timeout(600)
        got = leaves()
        assert page.evaluate("state.games.some(g => g.platform === 'Xbox Series')"), "mock should have a wishlisted Xbox game"
        assert not {"xbox", "xboxpc", "epic", "gog", "switch", "deck"} & got, got
        assert {"steam", "ps2"} <= got, got
        assert "Heroic" not in groups() and "Handhelds" not in groups(), groups()
        # the backlog's filters follow the same rule
        page.evaluate("go('backlog'); 1")
        page.wait_for_timeout(500)
        assert not {"xbox", "xboxpc", "switch"} & leaves()
        # owning one Xbox game brings Xbox back
        page.evaluate("state.games.find(g => g.platform === 'Xbox Series').status = 'Library'; go('library'); 1")
        page.wait_for_timeout(500)
        assert "xbox" in leaves() and "xboxpc" not in leaves()
        # a platform you're filtering by stays, so you can turn it off
        page.evaluate("state.filter.plats.add('xboxpc'); go('library'); 1")
        page.wait_for_timeout(500)
        assert "xboxpc" in leaves()
    finally:
        page.evaluate(f"""const s = JSON.parse({saved!r}); state.games.forEach((g, i) => {{ [g.status, g.platform, g.play_on] = s[i]; }});
            state.filter.plats.clear(); go('library'); 1""")
    ok(page)


def test_script_update_refused_is_quiet(page):
    """A refused connection script update: no pop-up on sync, a quiet line in Settings → Sheet, and Try again works."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); $('#toast').hidden = true; 1")
    page.evaluate("""scriptNotice({ script_note: { error: "UrlFetchApp.fetch: script.external_request", version: 10 }, script_version: 9, script_bundled: 10,
        script_status: { current: 9, bundled: 10, problem: "Google hasn't allowed the script to update itself yet." } }); 1""")
    assert page.evaluate("$('#toast').hidden")
    page.evaluate("openSettings(false, 'sheet'); 1"); page.wait_for_timeout(500)
    assert page.evaluate("!$('#scriptBox').hidden && $('#scriptState').textContent.includes('version 9')")
    page.click("#scriptState button"); page.wait_for_timeout(700)
    assert page.evaluate("$('#scriptFix').open && $('#scriptState').textContent.includes(\"hasn't allowed\")")
    page.evaluate("window.SCRIPT_RETRY = { ok: true, version: 10 }; 1")
    page.click("#scriptState button"); page.wait_for_timeout(700)
    assert page.evaluate("$('#scriptState').textContent.includes('now version 10')")
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_classic_background_blur(page):
    page.evaluate("state.settings.classic = state.games[0].name; go('ranking'); 1")
    page.wait_for_timeout(700)
    f = page.evaluate("getComputedStyle(document.querySelector('#classicBg')).filter")
    assert "blur(9px)" in f, f
    page.evaluate("state.settings.classic = ''; go('home'); 1")
    ok(page)


def test_change_the_day_you_finished_a_game(page):
    """Modify shows Finished on for a Completed game; a day you pick is saved over the sheet's own stamp."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    page.evaluate("window.__edits = []; api.edit = async (...a) => { __edits.push(a); return { ok: true, skipped: [] }; }; 1")
    gid = page.evaluate("state.games.find(g => g.status === 'Completed' && g.completed).id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(900)          # the panel slides in
    page.click("#panel .modbtn")
    page.wait_for_selector("#editForm [data-field=completed]", state="visible")
    assert page.locator("#editForm [data-field=dropped]").is_hidden()
    was = page.evaluate(f"findItem('game', {gid}).completed")
    assert page.input_value("#editForm input[name=completed]") == was
    page.fill("#editForm input[name=completed]", "2014-03-09")
    assert page.locator("#editForm.dirty [data-field=completed].changed").count() == 1
    page.click("#editForm .msave button[type=submit]")
    page.wait_for_function("__edits.length === 1")
    tab, row, name, changes, force = page.evaluate("__edits[0]")
    assert tab == "games" and changes == {"completed": "2014-03-09"} and force == ["completed"]
    assert page.evaluate(f"findItem('game', {gid}).completed") == "2014-03-09"

    # don't know the day: the date box turns off and the sheet gets "unknown date"
    page.evaluate(f"showPanelTab('edit'); 1")
    page.wait_for_selector("#editForm [data-field=completed]", state="visible")
    page.check("#editForm input[name=completed_unknown]")
    assert page.locator("#editForm input[name=completed]").is_disabled()
    page.click("#editForm .msave button[type=submit]")
    page.wait_for_function("__edits.length === 2")
    assert page.evaluate("__edits[1][3]") == {"completed": "unknown date"}
    assert page.evaluate(f"findItem('game', {gid}).completed") is None
    page.evaluate("closePanel(); 1")
    page.wait_for_timeout(400)

    # a game you're playing: picking Completed brings up Finished on, filled with today
    gid = page.evaluate("state.games.find(g => g.status === 'Playing' && !g.virtual).id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(900)
    page.click("#panel .modbtn")
    page.wait_for_selector("#editForm [data-field=status]")
    assert page.locator("#editForm [data-field=completed]").is_hidden()
    page.click("#editForm [data-field=status] .mchip:has(input[value=Completed]) span")
    page.wait_for_selector("#editForm [data-field=completed]", state="visible")
    today = page.evaluate("localToday()")
    assert page.input_value("#editForm input[name=completed]") == today
    page.fill("#editForm input[name=completed]", "2026-11-20")
    page.click("#editForm .msave button[type=submit]")
    page.wait_for_function("__edits.length === 3")
    assert page.evaluate("__edits[2][3]") == {"status": "Completed", "completed": "2026-11-20"}
    assert page.evaluate("__edits[2][4]") == ["completed"]
    page.evaluate("closePanel(); go('home'); 1")
    page.wait_for_timeout(400)
    ok(page)


def test_import_platform_filter(page):
    """Games on your accounts: platform pills narrow the list, and Select all / Select everything pick only what's shown."""
    page.evaluate("""document.querySelectorAll('dialog[open]').forEach(d => d.close()); state.steamWish = [];
      state.candidates = [{id:'steam:1',name:'Hollow Knight',platform:'Steam',source:'steam'},{id:'xbox:1',name:'Halo Infinite',platform:'Xbox Series',source:'xbox'},
        {id:'xbox:2',name:'Forza Horizon 5',platform:'Xbox PC',source:'xbox'},{id:'heroic:epic:1',name:'Alan Wake 2',platform:'Epic Games',source:'heroic'},
        {id:'psn:1',name:'Astro Bot',platform:'PS5',source:'psn'}]; openImport(null); 1""")
    page.wait_for_selector("#importDialog[open] #impPlats .pleaf")
    labels = page.locator("#impPlats .pleaf").all_inner_texts()
    assert set(labels) == {"Steam", "Epic", "Xbox PC", "PlayStation 5", "Xbox Series X|S"}   # only platforms these games are on
    assert page.locator("#impPlats .pleaf[data-ipleaf=gog]").count() == 0
    page.click("#impPlats [data-ipleaf=xbox]")
    assert page.locator(".itile:not([hidden])").count() == 1
    assert page.locator(".ihead .icount").inner_text() == "1 of 5"
    page.click("#impPlats [data-ipleaf=xboxpc]")
    assert page.locator(".itile:not([hidden])").count() == 2
    page.check("[data-impall=own]")
    picked = page.evaluate("[...$('#importForm')._picked].map(i => $('#importForm')._list[i].name).sort()")
    assert picked == ["Forza Horizon 5", "Halo Infinite"]
    assert page.locator("#impCount").inner_text() == "2 picked"
    # group pill: every console at once
    page.click("#impPlats .phead:has-text('Consoles')")
    assert page.locator(".itile:not([hidden])").count() == 3
    page.check("[data-impall=all]")
    assert page.locator("#impCount").inner_text() == "3 picked"
    page.uncheck("[data-impall=all]")
    assert page.locator("#impCount").inner_text() == "Nothing picked"
    page.evaluate("$('#importDialog').close(); 1")
    ok(page)


def test_settings_close_and_save_at_the_top(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); openSettings(false, 'about'); 1")
    page.wait_for_selector("#settings[open] .shead #saveSettings", state="visible")
    page.evaluate("$('#settingsForm').scrollTop = 99999; 1")
    page.wait_for_timeout(200)
    box, dlg = page.evaluate("[$('#saveSettings').getBoundingClientRect().top, $('#settings').getBoundingClientRect().top]")
    assert box - dlg < 60                      # still at the top after scrolling down
    assert page.locator("#settingsForm button[value=save]").count() == 1
    page.click("#settings .shead button[value=cancel]")
    assert page.locator("#settings[open]").count() == 0
    ok(page)


def test_panel_header_buttons_dont_overlap(page):
    """A long title used to push Modify under the refresh ↻ and close ✕ buttons."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    page.wait_for_timeout(400)
    gid = page.evaluate("const g = state.games.find(g => g.status === 'Library'); g.name = 'The Elder Scrolls V: Skyrim Special Edition Anniversary'; g.id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(1300)          # the panel slides in
    hits = page.evaluate("""(() => { const R = s => document.querySelector(s).getBoundingClientRect();
      const hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      const x = R('#panel .close'), f = R('#panel .refreshinfo');
      return ['#panel .modbtn', '#panel .cv-head h2'].filter(s => hit(R(s), x) || hit(R(s), f)); })()""")
    assert hits == []
    assert page.evaluate("document.querySelector('#panel .refreshinfo').getBoundingClientRect().right") <= page.evaluate("document.querySelector('#panel .close').getBoundingClientRect().left")
    page.evaluate("closePanel(); go('home'); 1")
    page.wait_for_timeout(400)
    ok(page)


# ---------- Masterlog 2.0 ----------
def test_friends_tab_and_family_by_owner(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('friends'); 1")
    page.wait_for_selector(".fcard.playing", timeout=5000)
    assert "Playing" in page.inner_text(".fcard.playing")
    page.wait_for_selector(".famlane", timeout=6000)
    assert "Nika" in page.inner_text(".famsec")
    ok(page)


def test_play_button_starts_an_installed_game(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); loadInstalled(true); go('library'); 1")
    page.wait_for_selector(".case .playtag", timeout=5000)
    page.locator(".case .playtag").first.click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__played && window.__played[0]")
    assert page.locator("#panel.open").count() == 0          # ▶ starts the game instead of opening its page
    ok(page)


def test_what_to_play_next_favours_installed_games_and_plays_them(page):
    """2.4.3: the picks called helpers that had been renamed, so installed games got no boost and no Play button."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('home'); 1")
    gid, name = page.evaluate("""(() => { const g = nextPicks()[0].g;
        installState.games[g.name] = [{ store: 'steam', platform: 'Steam', id: '1', via: 'steam' }]; return [g.id, g.name]; })()""")
    assert page.evaluate(f"nextPicks().find(p => p.g.id === {gid}).why.includes('installed on this PC')")
    page.evaluate("window.__played = null; openNext(); 1")
    page.locator(f"#nextDialog .nppick:has([data-open='{gid}']) .playbtn.mini").click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__played && window.__played[0]") == name
    page.evaluate(f"delete installState.games[{name!r}]; $('#nextDialog').close(); 1")
    ok(page)


def test_modded_means_one_thing_in_modify(page):
    """Modify used to say "Modded" twice: the Category (a modpack entry) and an Extras switch. The category now reads
    Modpack, the switch is gone, and a game shows as Modded on its page when it has a Modded run."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('home'); 1")
    gid = page.evaluate("(() => { const g = state.games.find(g => runsOfGame(g).some(r => r.kind === 'Modded')); g.modded = false; return g.id; })()")
    page.evaluate(f"openPanel('game', {gid}, 'overview'); 1")
    page.wait_for_selector(".flags .flag", timeout=5000)
    assert page.locator(".flags .flag.on", has_text="Modded").count() == 1      # from its Modded run, not a switch
    page.evaluate(f"openPanel('game', {gid}, 'edit'); 1")
    page.wait_for_selector("#editForm .mextras", timeout=5000)
    assert page.locator("#editForm [data-field=modded]").count() == 0
    chips = page.locator("#editForm [data-field=type] .mchip span").all_inner_texts()
    assert "Modpack" in chips and "Modded" not in chips
    labels = page.evaluate("[...document.querySelectorAll('#editForm label, #editForm legend, #editForm .mchip span')].map(e => e.textContent.trim())")
    assert sum(1 for t in labels if t.startswith("Modded")) == 0
    # the save bar at the bottom used to be see-through with nothing to save, so the Format choices showed through it
    bar = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('#msave')); return [s.opacity, s.backgroundColor]; })()")
    assert bar == ["1", "rgb(14, 26, 66)"], bar
    page.evaluate("closePanel(); 1")
    ok(page)


def test_upgrade_is_one_choice_in_modify(page):
    """2.5: Upgrade used to be a choice plus a separate "Upgrade owned" switch. Now it's one row: No upgrade, Free,
    Paid not bought, Paid bought; the sheet still gets its two columns."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('home'); 1")
    gid = page.evaluate("(() => { const g = state.games.find(g => g.platform === 'PS4' && !g.family) || state.games[0]; Object.assign(g, { upgrade: 'Paid upgrade', upgrade_owned: false }); return g.id; })()")
    page.evaluate(f"openPanel('game', {gid}, 'edit'); 1")
    page.wait_for_selector("#editForm [data-field=upgrade] .mchip", timeout=5000)
    assert page.locator("#editForm [data-field=upgrade] .mchip span").all_inner_texts() == ["No upgrade", "Free", "Paid, not bought", "Paid, bought"]
    assert page.locator("#editForm [data-field=upgrade_owned]").count() == 0
    assert page.evaluate("document.querySelector('#editForm input[name=upgrade]:checked').value") == "paid"
    page.click("#editForm [data-field=upgrade] .mchip:has-text('Paid, bought')")
    page.wait_for_timeout(200)
    assert page.evaluate(f"JSON.stringify(readForm($('#editForm'), 'games', findItem('game', {gid})))") == '{"upgrade_owned":true}'
    assert page.inner_text("#mcount") == "1 change not saved yet"
    page.click("#editForm [data-field=upgrade] .mchip:has-text('No upgrade')")
    page.wait_for_timeout(200)
    assert page.evaluate(f"JSON.stringify(readForm($('#editForm'), 'games', findItem('game', {gid})))") == '{"upgrade":""}'
    page.click("#editForm [data-discard]")
    page.evaluate("closePanel(); 1")
    ok(page)


def test_dlc_owned_comes_from_the_dlc_tab(page):
    """2.5: for a game with a DLC list, "DLC owned" follows what you mark on its DLC tab (both ways), "DLC done" is a
    button there, and Modify's two switches give way to a link to the tab."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('home'); 1")
    gid = page.evaluate("(() => { const g = state.games.find(g => !g.family && !g.rerun && g.status === 'Completed'); Object.assign(g, { dlc_owned: false, dlc_done: false }); state.dlcMarks = {}; return g.id; })()")
    page.evaluate(f"openPanel('game', {gid}, 'dlc'); 1")
    page.wait_for_selector("#pbody [data-dlcown]", timeout=5000)
    page.locator("#pbody [data-dlcown]").first.click()
    page.wait_for_selector("#pbody [data-dlcdone]", timeout=5000)
    assert page.evaluate(f"findItem('game', {gid}).dlc_owned") is True
    page.click("#pbody [data-dlcdone]")
    page.wait_for_selector("#pbody [data-dlcdone][aria-pressed=true]", timeout=5000)
    assert page.evaluate(f"findItem('game', {gid}).dlc_done") is True
    # Modify: the switches are tucked away for this game, with a way to the DLC tab
    page.evaluate(f"openPanel('game', {gid}, 'edit'); 1")
    page.wait_for_selector("#editForm .mdlcgo", timeout=5000)
    assert page.evaluate("[...document.querySelectorAll('#editForm [data-field=dlc_owned], #editForm [data-field=dlc_done]')].every(e => e.hidden)")
    page.click("#editForm .mdlcgo")
    page.wait_for_selector("#pbody [data-dlcown]", timeout=5000)
    # unmarking the last one takes DLC owned (and done) back off
    page.locator("#pbody [data-dlcown][aria-pressed=true]").first.click()
    page.wait_for_timeout(400)
    assert page.evaluate(f"[findItem('game', {gid}).dlc_owned, findItem('game', {gid}).dlc_done]") == [False, False]
    page.evaluate("closePanel(); 1")
    ok(page)


def test_playing_slots(page):
    """2.5: Main quest, Side quest and Daily quest at the top of Home, each picked by hand (right-click, the game's
    page, or ⋯ on a card); a slot nobody picked isn't shown, and with none picked there's nothing at all."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); closeCtx(); state.settings.play_slots = {}; go('home'); 1")
    page.wait_for_timeout(500)
    assert page.evaluate("!document.querySelector('#quests')")
    big, live = page.evaluate("""(() => { const G = state.games.filter(g => !g.family && !g.rerun && g.status !== 'Wishlist');
        const live = G.find(g => g.type === 'Live service'), big = G.find(g => g !== live && g.type !== 'Live service');
        return [big.name, live.name]; })()""")
    pick = lambda name, slot: page.evaluate(f"""ctxMenu(state.games.find(g => g.name === {json.dumps(name)}), 400, 300);
        document.querySelector("#ctx [data-act='slot:{slot}']").click(); 1""")
    # right-click a game → Playing slot → Main quest
    page.evaluate(f"ctxMenu(state.games.find(g => g.name === {json.dumps(big)}), 400, 300); 1")
    assert page.locator("#ctx .slotsub [data-act]").count() == 4
    page.evaluate("closeCtx(); 1")
    pick(big, "main")
    page.wait_for_timeout(400)
    assert page.evaluate("state.settings.play_slots.main.name") == big
    assert page.locator("#quests .quest").count() == 1
    assert page.locator("#quests .quest.main h2").inner_text() == big
    assert "MAIN QUEST" in page.locator("#quests .quest.main .quest-kicker").inner_text().upper()
    # the game's page has the same choice: the live-service game goes in Daily quest
    lid = page.evaluate(f"state.games.find(g => g.name === {json.dumps(live)}).id")
    page.evaluate(f"openPanel('game', {lid}); 1")
    page.wait_for_timeout(800)
    page.click("#panel [data-slotpick='live']")
    page.wait_for_timeout(300)
    assert page.locator("#panel [data-slotpick].on").count() == 1
    assert page.locator("#panel [data-slotpick='live'].on").count() == 1
    page.evaluate("closePanel(); 1")
    page.wait_for_timeout(500)
    assert page.locator("#quests.n2.has-main .quest.live h3").inner_text() == live
    assert "played" in page.locator("#quests .quest.live .quest-sub").inner_text()
    # Daily quest's second line is the game's latest update, once there is one
    page.evaluate(f"state.updated[{json.dumps(live)}] = {{ title: 'Season 9 is live', major: 'Major update' }}; render()")
    page.wait_for_timeout(300)
    assert "Season 9 is live" in page.locator("#quests .quest.live .quest-note").inner_text()
    # ⋯ on a card opens that game's menu; moving the big game to Side quest leaves Main quest empty, so it isn't shown
    page.click("#quests .quest.main [data-slotmenu]")
    page.wait_for_timeout(200)
    assert page.locator("#ctx .slotsub").count() == 1
    page.evaluate("document.querySelector(\"#ctx [data-act='slot:side']\").click(); 1")
    page.wait_for_timeout(400)
    assert page.locator("#quests .quest.main").count() == 0
    assert page.locator("#quests .quest.side h3").inner_text() == big
    # a game sits in one slot at a time: putting the big game where the live one is swaps them
    pick(big, "live")
    page.wait_for_timeout(400)
    assert page.evaluate("[state.settings.play_slots.live.name, state.settings.play_slots.side.name]") == [big, live]
    # Not in a slot empties it; with nothing picked, nothing shows
    pick(big, "")
    pick(live, "")
    page.wait_for_timeout(400)
    assert page.evaluate("!document.querySelector('#quests') && !Object.keys(state.settings.play_slots).length")
    ok(page)


def test_errors_say_where_they_came_from(page):
    """2.5: an error in the window is reported with the script and line it came from, so a pasted diagnostics report
    says which screen broke (Luka's 2026-12-14 report had only 'Cannot set properties of null')."""
    where = page.evaluate("(() => { try { caseHTML(null); } catch (e) { return errorPlace(e); } return 'no error'; })()")
    assert where.startswith(" (at 02-cases.js:"), where
    assert page.evaluate("errorPlace('just text')") == ""
    ok(page)


def test_drm_free_badge_and_modify_switch(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    page.wait_for_timeout(300)
    assert page.locator(".case .drmtag").count() > 0           # GOG copies on their own
    gid = page.evaluate("state.games.find(g => g.platform === 'Steam' && g.status !== 'Wishlist').id")
    page.evaluate(f"openPanel('game', {gid}, 'edit'); 1")
    page.wait_for_selector("[data-drmset=yes]", timeout=5000)
    page.click("[data-drmset=yes]")
    assert page.evaluate(f"!!drmFree(findItem('game', {gid}))")
    page.click("[data-drmset=auto]")
    page.evaluate("closePanel(); 1")
    ok(page)


def test_sidebar_view(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); go('library'); 1")
    page.wait_for_timeout(300)
    page.click("[data-mode] [data-v=side]")
    page.wait_for_selector(".sidev .srow", timeout=5000)
    rows = page.locator(".srow")
    rows.nth(2).click()
    name = page.inner_text(".srow.on .sname")
    assert page.inner_text("#sideDetail h2") == name
    # 2.2.3: the synopsis, pictures and DLC sit right in the pane, no page to open
    page.wait_for_selector("#sdAbout h3", timeout=5000)
    assert "drops you into a world" in page.inner_text("#sdAbout")
    page.wait_for_selector("#sdShots img", timeout=5000)
    assert page.locator("#sdShots img").count() == 4
    assert page.locator("#sdShots img").first.get_attribute("src").startswith("data:")
    page.wait_for_selector("#sdDlc:not([hidden]) .sddlcs li", timeout=5000)
    assert page.locator("#panel.open").count() == 0
    page.keyboard.press("ArrowDown")
    assert page.inner_text("#sideDetail h2") != name
    page.select_option("#sideGroup", "platform")
    page.wait_for_selector(".sgrp", timeout=3000)
    page.click("[data-mode] [data-v=covers]")
    ok(page)


def test_backgrounds(page):
    page.evaluate("state.settings.backdrop = 'dream'; towers(true); 1")
    assert page.locator("#towers.dream b").count() == 12
    page.evaluate("state.settings.backdrop = 'towers'; towers(true); 1")
    assert page.locator("#towers.towers i").count() > 10
    page.evaluate("state.settings.backdrop = 'dream'; towers(true); 1")
    ok(page)


def test_assistant_confirms_before_changing(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); window.__asstOn = true; loadAssistant(); 1")
    page.wait_for_timeout(200)
    page.click("#claudeBtn")
    page.wait_for_selector("#asstDialog[open]", timeout=3000)
    before = page.evaluate("findGame('Hades')?.status")
    page.fill("#asstText", "mark Hades as completed")
    page.click("#asstSend")
    page.wait_for_selector("[data-aconfirm]", timeout=3000)
    assert page.evaluate("findGame('Hades')?.status") == before      # nothing changes before Confirm
    page.click("[data-acancel]")
    page.wait_for_selector(".amsg.confirm.done", timeout=3000)
    assert page.evaluate("findGame('Hades')?.status") == before      # nor after Cancel
    page.evaluate("$('#asstDialog').close(); window.__asstOn = false; loadAssistant(); 1")
    ok(page)


def test_backups_row(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); openSettings(false, 'sheet'); 1")
    page.wait_for_selector("#backupsBox [data-backupnow]", timeout=3000)
    page.click("#backupsBox [data-backupnow]")
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); 1")
    ok(page)


def test_failed_start_says_why(page):
    page.evaluate("bootFailed(new Error('Test failure')); 1")
    assert "Test failure" in page.inner_text("#bootFail")
    assert page.locator("#bootFail button").count() == 1
    page.evaluate("$('#bootFail').remove(); 1")
    ok(page)


def test_recent_games_row_and_installed_filter(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); uiSet('launched', {}); loadInstalled(true); 1")
    page.wait_for_timeout(400)
    # one game played yesterday on Steam (28 minutes in the last two weeks), whatever earlier tests changed
    name = page.evaluate("""(() => { const g = collapse(withCopies(state.games)).find(g => g.status !== 'Wishlist' && !g.family && !installedOf(g).length && g.type !== 'Modded' && !g.rerun);
      const fact = { recent_minutes: 28, minutes: 600, last_played: Math.floor(Date.now() / 1000 - 26 * 3600) };
      window.__accountData = api.account_data;
      api.account_data = async () => { const d = await __accountData(); d.facts[g.name] = { ...d.facts[g.name], ...fact }; return d; };
      state.facts[g.name] = { ...factsOf(g), ...fact }; return g.name; })()""")
    page.evaluate("go('home'); 1")
    page.wait_for_timeout(600)
    # with no Playing slot picked, Home starts with Recent games (2.5: no hero), before the events banner
    assert page.evaluate("!document.querySelector('#view .hero') && !document.querySelector('#quests')")
    assert page.evaluate("!!(document.querySelector('.recentshelf').compareDocumentPosition(document.querySelector('#eventsHome')) & 4)")
    labels = page.eval_on_selector_all(".recentshelf .rlabel", "els => els.map(e => e.textContent.trim())")
    assert labels[0] == "Yesterday" and "This week" in labels and labels[-1] == "Continue playing", labels
    feat = page.inner_text(".recentshelf .rfeat")
    assert name in feat and "28 min\nlast two weeks" in feat and "10 hrs\nin total" in feat and "Last played" in feat
    # 2.2.3: one cover size for every tab, from the top bar
    page.click("#sizeBtn")
    page.wait_for_timeout(200)
    page.evaluate("const s = $('#sizePop #scale'); s.value = 1.3; s.dispatchEvent(new Event('input', { bubbles: true })); 1")
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--scale').trim()") == "1.3"
    page.click("[data-scale-reset]")
    assert page.evaluate("state.settings.scale") == 1
    page.keyboard.press("Escape")
    assert page.locator("#sizePop").count() == 0
    # 2.2.2: the row stays calm: Newly updated shows, the other badges wait until you point at a game
    assert page.evaluate("[...document.querySelectorAll('.recent-row .copies')].every(e => getComputedStyle(e).opacity === '0')")
    assert page.evaluate("[...document.querySelectorAll('.recent-row .label .medals, .recent-row .label .badge')].every(e => getComputedStyle(e).display === 'none')")
    assert page.evaluate("[...document.querySelectorAll('.recent-row .freshline')].every(e => getComputedStyle(e).opacity !== '0')")
    # newest first; a game started from Masterlog jumps to the front
    page.evaluate("noteLaunch('Hades'); go('home'); 1")
    page.wait_for_timeout(500)
    assert page.inner_text(".recentshelf .rlabel") == "Today"
    assert "Hades" in page.inner_text(".recentshelf .rfeat")
    assert page.locator(".recentshelf .rfeat .rplay").count() == 1 and not page.locator(".recentshelf .rfeat .playtag").is_visible()
    # See all opens the Library sorted by Recently played; the Installed pill shows only installed games
    page.click(".recentshelf .shelf-head .more")
    page.wait_for_timeout(500)
    assert page.evaluate("state.view === 'library' && state.filter.sort === 'played'")
    page.click('[data-multi="status"] button[data-v="Installed"]')
    page.wait_for_timeout(500)
    names = page.evaluate("filtered().map(g => g.name)")
    assert names == ["Hades", "Hollow Knight", "Metal Gear Solid"], names     # an emulated game counts as installed too (2.2)
    page.evaluate("state.filter.status = new Set(); state.filter.sort = 'priority'; uiSet('launched', {}); api.account_data = __accountData; go('home'); 1")
    ok(page)


def test_oled_care_dims_when_idle_and_wakes(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); go('home'); OLED.t = Date.now() - 6 * 60000; oledTick(); 1")
    assert page.evaluate("document.body.classList.contains('oled-dim') && !document.body.classList.contains('oled-idle')")
    page.evaluate("OLED.t = Date.now() - 11 * 60000; oledTick(); 1")
    assert page.evaluate("document.body.classList.contains('oled-idle')")
    # the key that wakes it is swallowed, so it doesn't press anything behind the dark screen
    page.evaluate("window.__keys = 0; window.__k = () => __keys++; addEventListener('keydown', __k); 1")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("!document.body.classList.contains('oled-dim') && __keys === 0")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("__keys === 1")
    # a controller press only wakes it too
    page.evaluate("dispatchEvent(new Event('gamepadconnected')); OLED.t = Date.now() - 6 * 60000; oledTick(); window.__before = document.activeElement; 1")
    page.evaluate("tap(15)"); page.wait_for_timeout(200)
    assert page.evaluate("!document.body.classList.contains('oled-dim') && document.activeElement === __before")
    # the top bar moves a little; with OLED care off it stays put and never dims
    page.evaluate("oledShift(); 1")
    assert page.evaluate("document.body.classList.contains('oled-on')")
    page.evaluate("state.settings.oled_care = false; oledShift(); OLED.t = Date.now() - 60 * 60000; oledTick(); 1")
    assert page.evaluate("!document.body.classList.contains('oled-on') && !document.body.classList.contains('oled-dim')")
    page.evaluate("removeEventListener('keydown', __k); delete state.settings.oled_care; oledPoke(); oledShift(); 1")
    ok(page)


def test_library_shows_each_thing_once(page):
    """2.5: Walk the shelves lives in the top bar only, Modpacks is a filter (shown once you have one) with the
    Modding tab a click away, and the run filters read Replayed and Planned runs."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); if (state.catalog !== 'games') switchCatalog('games'); state.filter.status.clear(); go('library'); 1")
    page.wait_for_timeout(500)
    bar = page.locator("#view .toolbar")
    assert bar.locator("[data-walk], [data-modgo]").count() == 0
    assert page.locator("#walkBtn").is_visible()
    chips = page.eval_on_selector_all("#view [data-multi='status'] button", "els => els.map(e => e.textContent.trim())")
    assert "Replayed" in chips and "Planned runs" in chips and "Replays" not in chips and "Reruns" not in chips
    has_pack = page.evaluate("state.games.some(g => g.type === 'Modded')")
    assert ("Modpacks" in chips) == has_pack
    # no modpack in the library: no Modpacks chip; add one and it's there
    gid = page.evaluate("(() => { const g = state.games.find(g => g.type !== 'Modded' && g.status !== 'Wishlist'); window.__type = [g.id, g.type]; state.games.forEach(x => { if (x.type === 'Modded') x.__was = 1, x.type = ''; }); return g.id; })()")
    page.evaluate("render(); 1")
    assert page.locator("#view [data-multi='status'] button[data-v='Modpacks']").count() == 0
    page.evaluate(f"state.games.find(g => g.id === {gid!r}).type = 'Modded'; render(); 1")
    assert page.locator("#view [data-multi='status'] button[data-v='Modpacks']").count() == 1
    page.evaluate("(() => { const [id, t] = window.__type; state.games.find(g => g.id === id).type = t; state.games.forEach(x => { if (x.__was) { x.type = 'Modded'; delete x.__was; } }); render(); })(); 1")


def test_goty_pick_asked_once_in_history(page):
    """2.5: History → Years asks "Choose your Game of …" once, on the Game of the Year card, not again inside the year."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); if (state.catalog !== 'games') switchCatalog('games'); loadGoty(); 1")
    page.wait_for_timeout(800)
    year = page.evaluate("""(() => { const ys = new Set(yearStats().map(y => y.year));
        return (gotyState.data?.years || []).map(y => y.year).find(y => ys.has(y) && gotyYear(y)?.tga?.winner); })()""")
    assert year
    page.evaluate(f"window.__mine = state.settings.my_goty; state.settings.my_goty = {{}}; state.gotyHistYear = {year}; state.openYears.add({year}); go('stats'); 1")
    page.wait_for_timeout(800)
    assert page.inner_text("#view").count(f"Choose your Game of {year}") == 1
    assert page.locator(f"#view .year[data-year='{year}'] .ygoty").count() == 1        # the year still shows the winner
    page.evaluate("state.settings.my_goty = window.__mine; render(); 1")


def test_usage_count_in_about(page):
    """2.5: Settings → About counts the tabs and features you open on this PC, lists what you never open,
    and Copy diagnostics carries the same line."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); if (state.catalog !== 'games') switchCatalog('games'); uiSet('usage', null); go('library'); go('library'); go('home'); 1")
    page.wait_for_timeout(300)
    page.evaluate("openSettings(false, 'about'); 1")
    page.wait_for_timeout(500)
    chips = page.eval_on_selector_all("#usageBox .use", "els => els.map(e => e.textContent.trim())")
    assert chips[:2] == ["2Library", "1Home"], chips
    never = page.inner_text("#usageBox .usage-never")
    assert "Friends" in never and "Walk the shelves" in never and "Library" not in never
    assert "Library 2, Home 1; never:" in page.evaluate("uiDiag().use")
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); 1")


def test_idling_and_claude_join_the_top_bar_once_set_up(page):
    """2.5: Card idling and Ask Claude sit in the top bar only once they're set up. Until then card idling opens from
    Settings → Accounts, and the free copy/paste hand-off from Settings → Assistant."""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); closePanel(); window.__asstOn = false; loadAssistant(); 1")
    page.wait_for_timeout(200)
    assert page.locator("#cardsBtn").is_visible()          # the stand-in is signed in to Steam
    assert not page.locator("#claudeBtn").is_visible()
    page.evaluate("""window.__cardsView = api.cards_view; api.cards_view = async () => ({ ...(await __cardsView()), active: false, signed_in: null, t: 0 }); paintCards(); 1""")
    page.wait_for_timeout(300)
    assert not page.locator("#cardsBtn").is_visible()
    page.evaluate("openSettings(false, 'accounts'); 1")
    page.click("#cardsOpen")
    page.wait_for_selector("#cardsDialog[open]", timeout=3000)
    assert not page.evaluate("document.querySelector('#settings').open")
    page.evaluate("document.querySelector('#cardsDialog').close(); api.cards_view = window.__cardsView; paintCards(); openSettings(false, 'assistant'); 1")
    page.wait_for_selector("#asstFreeOpen", timeout=3000)
    page.click("#asstFreeOpen")
    page.wait_for_selector("#claudeDialog[open]", timeout=3000)
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); window.__asstOn = true; loadAssistant(); 1")
    page.wait_for_timeout(200)
    assert page.locator("#claudeBtn").is_visible() and page.locator("#cardsBtn").is_visible()
    page.evaluate("window.__asstOn = false; loadAssistant(); 1")
