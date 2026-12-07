"""2.2 (Wave 16) in a browser, on the stand-in library: EmuDeck in Settings and on the Play button, Now playing, Simple
mode, the first run, the Play timeline and achievement hunting. Fails on any script error."""
import os
import pathlib

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = (ROOT / "dev" / "preview.html").as_uri()


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(URL)
        pg.wait_for_timeout(3500)       # the play log and Now playing load 3 s in
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_emulated_game_plays_in_its_emulator(page):
    page.evaluate("loadInstalled(true); 1")
    page.wait_for_timeout(600)
    page.evaluate("openGameByName('Metal Gear Solid'); 1")
    page.wait_for_timeout(900)
    bar = page.locator("#panel .playbar").first
    assert "DuckStation (PlayStation)" in bar.inner_text()
    assert "Last session 1 h 35 min" in bar.inner_text() and "in DuckStation" not in bar.inner_text()
    bar.locator(".playbtn").click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__played") == ["Metal Gear Solid", "emu"]
    page.evaluate("closePanel(); 1")
    page.wait_for_timeout(400)
    # it counts as installed: the Installed filter has it
    page.evaluate("go('library'); 1")
    page.wait_for_timeout(400)
    assert page.evaluate("installedOf(state.games.find(g => g.name === 'Metal Gear Solid')).length") == 1
    ok(page)


def test_settings_emulation(page):
    page.evaluate("openSettings(false, 'emu'); 1")
    page.wait_for_timeout(700)
    box = page.locator("#emuBox")
    assert "/home/deck/Emulation" in box.inner_text()
    assert box.locator(".emusys li").count() == 2
    assert "PCSX2 isn't set up" in box.inner_text()
    box.locator("[data-emuadd='f00d']").click()
    page.wait_for_timeout(800)
    assert page.evaluate("window.__emuAdded") == ["f00d"]
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_now_playing_chip(page):
    page.evaluate("window.__now = { game: 'Elden Ring', since: Date.now() / 1000 - 125 * 60, via: 'Steam' }; pollNowPlaying(); 1")
    page.wait_for_timeout(300)
    chip = page.locator("#nowPlay")
    assert chip.is_visible()
    assert "Elden Ring" in chip.inner_text() and "2 h 5 min" in chip.inner_text()
    chip.click()
    page.wait_for_timeout(700)
    assert page.evaluate("panelItem && findItem(panelItem.kind, panelItem.id).name") == "Elden Ring"
    page.evaluate("closePanel(); window.__now = null; pollNowPlaying(); 1")
    page.wait_for_timeout(400)
    assert not chip.is_visible()
    ok(page)


def test_timeline(page):
    page.evaluate("go('stats'); 1")
    page.wait_for_timeout(500)
    assert page.locator(".subtab[data-view='timeline']").count()
    page.locator(".subtab[data-view='timeline']").click()
    page.wait_for_timeout(700)
    assert page.locator(".tab[data-view='stats'][aria-selected='true']").count() == 1     # History stays lit
    assert page.locator(".tlgrid .tlday:not(.out)").count() >= 365
    assert page.locator(".tlgrid .tlday.l2, .tlgrid .tlday.l3").count() >= 1
    played = page.locator(".tlgrid .tlday.l2").first
    played.click()
    page.wait_for_timeout(300)
    assert "Metal Gear Solid" in page.locator(".tldaybox").inner_text()
    ok(page)


def test_timeline_before_the_play_log(page):
    """2.2.1: with no hours logged yet, the sheet's dates and last played still mark the calendar."""
    page.evaluate("go('timeline'); 1")
    page.wait_for_timeout(500)
    page.evaluate("window.__keepLog = playLog.list; playLog.list = []; playLog.t = Date.now(); render(); 1")
    page.wait_for_timeout(500)
    assert page.locator(".tlgrid .tlday.mk").count() >= 2
    assert page.locator(".tlgrid .tlday.mk.fin").count() >= 1
    txt = page.locator(".tlfacts").inner_text()
    assert "games finished" in txt and "hours played" not in txt
    day = page.locator(".tlgrid .tlday.mk.fin").first
    day.click()
    page.wait_for_timeout(300)
    assert "Finished" in page.locator(".tldaybox").inner_text()
    page.evaluate("playLog.list = window.__keepLog; tl.day = null; render(); 1")
    ok(page)


def test_started_on_in_modify(page):
    page.evaluate("openGameByName('Hades'); 1")
    page.wait_for_timeout(700)
    page.evaluate("showPanelTab('edit'); 1")
    page.wait_for_timeout(500)
    assert page.locator("#editForm input[name=started]").count() == 1
    page.evaluate("closePanel(); 1")
    page.wait_for_timeout(300)
    ok(page)


def test_achievement_hunting(page):
    page.evaluate("go('hunt'); 1")
    page.wait_for_timeout(600)
    txt = page.locator(".hunt").inner_text()
    assert "Stray" in txt and "21 / 24" in txt
    page.locator("[data-hunt=\"Stray\"]").click()
    page.wait_for_timeout(800)
    lst = page.locator("#huntList").inner_text()
    assert "Easy one" in lst and "Hidden until you unlock it" in lst and "Done" not in lst
    page.locator("[data-huntpin=\"Stray\"]").first.click()
    page.wait_for_timeout(300)
    assert page.evaluate("state.settings.hunting") == ["Stray"]
    assert "Your hunt list 1" in page.locator(".hunt").inner_text().replace("\n", " ")
    # 2.2.1: covers fill their tile instead of showing a corner of the full-size picture
    page.evaluate("document.querySelectorAll('.hunt details').forEach(d => d.open = true); 1")
    page.wait_for_timeout(800)
    sizes = page.evaluate("[...document.querySelectorAll('.hart img')].map(i => [i.getBoundingClientRect().width, i.parentElement.getBoundingClientRect().width])")
    assert sizes and all(abs(w - pw) < 1 for w, pw in sizes)
    # 2.2.3: the numbers at the top sit apart as tiles, covers are bigger, and a game you own twice shows once
    gaps = page.evaluate("[...document.querySelectorAll('.huntstats > div')].map(d => d.getBoundingClientRect().left)")
    assert len(gaps) == 4 and all(b - a > 100 for a, b in zip(gaps, gaps[1:]))
    assert page.evaluate("document.querySelector('.hart').getBoundingClientRect().width") >= 70
    before = page.locator(".huntrow .hname", has_text="Stray").count()
    page.evaluate("state.games.push({ ...state.games.find(g => g.name === 'Stray'), id: 990001, platform: 'Xbox Series' }); render(); 1")
    page.wait_for_timeout(400)
    assert page.locator(".huntrow .hname", has_text="Stray").count() == before
    page.evaluate("state.games = state.games.filter(g => g.id !== 990001); render(); 1")
    ok(page)


def test_accounts_buttons_stay_on_one_line(page):
    page.evaluate("openSettings(false, 'accounts'); 1")
    page.wait_for_timeout(900)
    rows = page.evaluate("[...document.querySelectorAll('#accountsBox .acct-act button')].map(b => [b.textContent.trim(), b.getBoundingClientRect().height])")
    assert rows and all(h < 44 for _, h in rows), rows
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_simple_mode(page):
    page.evaluate("setSimple(true); 1")
    page.wait_for_timeout(500)
    tabs = page.locator("#tabs .tab").all_inner_texts()
    assert tabs == ["Backlog", "Completed", "Wishlist"]
    assert not page.locator(".catalogs").is_visible()
    assert not page.locator("#walkBtn").is_visible()
    page.evaluate("go('home'); 1")
    page.wait_for_timeout(300)
    assert page.evaluate("state.view") == "backlog"
    page.evaluate("go('wishlist'); 1")
    page.wait_for_timeout(400)
    assert not page.locator(".subtabs").is_visible()
    page.evaluate("setSimple(false); 1")
    page.wait_for_timeout(400)
    assert "Library" in page.locator("#tabs").inner_text()
    ok(page)


def test_first_run(page):
    page.evaluate("state.games = []; state.settings.sheet_url = ''; go('home'); 1")
    page.wait_for_timeout(400)
    v = page.locator("#view")
    assert "Add games by hand" in v.inner_text() and "Link your accounts" in v.inner_text() and "Optional" in v.inner_text()
    assert v.locator("#frSimple").count() == 1
    page.fill("#quickAdd input[name=name]", "Okami")
    page.locator("#quickAdd label.mchip", has_text="Wishlist").click()
    page.locator("#quickAdd button[type=submit]").click()
    page.wait_for_timeout(1500)
    # the mock sync brings back a full library, but the first run stays until Done
    assert "Okami" in page.locator("#quickAdded .frspine:not(.blank)").first.inner_text()
    assert page.locator("#quickAdd input[name=status][value=Wishlist]").is_checked()
    page.locator("#frDone").click()
    page.wait_for_timeout(500)
    assert page.locator(".firstrun").count() == 0
    ok(page)
