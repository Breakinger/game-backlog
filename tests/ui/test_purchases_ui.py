"""2.5.1 in a browser, on the stand-in library: a game bought on Steam is announced after Sync or on coming back to the
window, and a bought wishlist game moves to the library once, with Undo."""
import os
import pathlib

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = (ROOT / "dev" / "preview.html").as_uri()

SETUP = """(() => {
  window.__data = { facts: state.facts, candidates: [], wishlist: [], wish_appids: [], new: [], bought: [], unreviewed: [] };
  window.__edits = []; window.__nudges = [];
  api.account_data = async () => __data;
  api.accounts_nudge = async m => { __nudges.push(m); return true; };
  api.edit = async (tab, row, name, changes) => { __edits.push([name, changes]); return { ok: true }; };
  api.sync = async () => ({ error: 'stand-in' });      // keep the page's own list
  window.sync = async () => {};
  $('#toast').hidden = true; uiSet('bought_done', {});
})()"""


@pytest.fixture
def page():
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(URL)
        pg.wait_for_timeout(2500)
        pg.evaluate(SETUP)
        yield pg
        assert not pg.errors, pg.errors
        b.close()


def wish(pg):
    return pg.evaluate("(() => { const g = state.games.find(g => g.status === 'Wishlist'); return { name: g.name, row: g.row, platform: g.platform }; })()")


def test_sync_announces_a_purchase_and_says_it_again_when_asked(page):
    page.evaluate("""__data.new = [{ id: 'steam:77', name: 'Tiny Glade', platform: 'Steam', source: 'steam', appid: 77 }];
      __data.candidates = __data.new; 1""")
    page.click("#syncBtn")
    page.wait_for_timeout(700)
    assert page.evaluate("__nudges.includes(true)")
    assert "Tiny Glade just showed up on your Steam account." in page.inner_text("#toast")
    page.evaluate("$('#toast').hidden = true; 1")      # missed it
    page.click("#syncBtn")
    page.wait_for_timeout(700)
    assert page.locator("#toast").is_visible()
    page.click("#toast .toast-act")
    page.wait_for_timeout(400)
    assert "Tiny Glade" in page.inner_text("#importForm")


def test_coming_back_to_the_window_checks_steam(page):
    page.evaluate("window.dispatchEvent(new Event('focus')); 1")
    page.wait_for_timeout(300)
    assert page.evaluate("__nudges.length >= 1 && __nudges.every(m => !m)")


def test_nothing_is_announced_while_nobody_is_looking(page):
    page.evaluate("""setBackground(true); __data.new = [{ id: 'steam:78', name: 'Tiny Glade', platform: 'Steam', source: 'steam' }]; pollAccounts(false); 1""")
    page.wait_for_timeout(400)
    assert not page.locator("#toast").is_visible()
    page.evaluate("setBackground(false); 1")
    page.wait_for_timeout(500)
    assert "Tiny Glade" in page.inner_text("#toast")


def test_a_bought_wishlist_game_moves_once_with_undo(page):
    g = wish(page)
    page.evaluate("g => { __data.bought = [{ id: 'steam:9', game: g.name, row: g.row, platform: g.platform, wished: g.platform, source: 'steam', move: true }]; pollAccounts(false); pollAccounts(false); }", g)
    page.wait_for_timeout(600)
    assert page.evaluate("__edits") == [[g["name"], {"status": "Library"}]]
    assert page.evaluate("n => state.games.find(g => g.name === n).status", g["name"]) == "Library"
    assert f"You bought {g['name']}" in page.inner_text("#toast")
    page.click("#toast .toast-act")
    page.wait_for_timeout(300)
    assert page.evaluate("__edits.at(-1)") == [g["name"], {"status": "Wishlist"}]
    # put back on purpose: it stays there
    page.evaluate("n => { state.games.find(g => g.name === n).status = 'Wishlist'; pollAccounts(false); }", g["name"])
    page.wait_for_timeout(400)
    assert page.evaluate("__edits.length") == 2


def test_wished_for_another_platform_asks_first(page):
    g = wish(page)
    page.evaluate("g => { __data.bought = [{ id: 'steam:9', game: g.name, row: g.row, platform: 'Steam', wished: 'PS5', source: 'steam', move: false }]; pollAccounts(false); }", g)
    page.wait_for_timeout(500)
    assert page.evaluate("__edits") == []
    assert "on your wishlist for PS5" in page.inner_text("#toast")
    page.click("#toast .toast-act")
    page.wait_for_timeout(300)
    assert page.evaluate("__edits") == [[g["name"], {"status": "Library", "platform": "Steam", "format": "Digital"}]]
