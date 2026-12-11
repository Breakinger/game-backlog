"""Retro Bay in a browser, on the stand-in library (2.4, rebuilt into sections in 2.4.1): the fourth Modding tab, the
section tiles, the PS2's drive, Play next with Library's layout and the play clock, picks, the picture guide and tools
with GSM warnings, PS1 picture settings, the burner presets, Your sites shared with Emulation, retro night and the
ON PS2 badge. Also checks that nothing spills sideways at common 1080p and 1440p sizes. Fails on any script error."""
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
        pg.wait_for_timeout(2500)
        pg.click(".tab[data-view='modding']")
        pg.wait_for_timeout(300)
        pg.click(".subtab[data-view='modretro']")
        pg.wait_for_selector(".rhero", timeout=5000)
        pg.wait_for_selector(".rpillars", timeout=5000)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def pillar(pg, k):
    pg.click(f"[data-rpillar='{k}']")
    pg.wait_for_selector(f"[data-rpillar='{k}'].on")
    pg.wait_for_timeout(250)


def test_retro_bay_has_one_tile_per_section_and_a_plain_title(page):
    assert page.locator(".subtab").all_inner_texts() == ["Overview", "Modpacks", "Emulation", "Retro Bay"]
    tiles = [t.split("\n")[0] for t in page.locator(".rpil b").all_inner_texts()]
    assert tiles == ["Play next", "Picks for you", "Your drive", "Picture", "Copy and check", "Burn a disc", "Save backups", "Your sites"]
    hero = page.locator(".rhero").inner_text()
    assert "Retro Bay" in hero and "PS1" not in hero and "61 GB free" in hero
    assert page.locator(".rhero .rdisc svg").count() == 1
    ok(page)


def test_your_drive_shows_ps2_and_ps1_games(page):
    pillar(page, "drive")
    assert page.locator(".rshelf .rtag").count() == 4
    assert page.locator(".rshelf .rtag.ps1").count() == 1
    assert len(page.evaluate("state.settings.ps2_drive.games")) == 3
    ok(page)


def test_play_next_uses_library_layout_and_the_clock_runs(page):
    pillar(page, "play")
    assert page.locator(".retrowrap .rtoolbar [data-rsearch]").count() == 1
    assert page.locator(".retrowrap .rtoolbar [data-mode] button").count() == 3
    first = page.locator(".rnext b").inner_text()
    assert first
    page.click(".rnext [data-rclock]")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__now.via") == "PS2"
    page.click("[data-rclock='stop']")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__now") is None
    page.fill("[data-rsearch]", "zzzz-no-game")
    page.wait_for_timeout(500)
    assert page.locator(".retrowrap .rpanel .case").count() == 0
    page.fill("[data-rsearch]", "")
    page.wait_for_timeout(500)
    ok(page)


def test_picks_filter_between_ps2_and_deck(page):
    pillar(page, "picks")
    assert page.locator(".rpcell").count() >= 1
    page.click("[data-rfilter='deck']")
    page.wait_for_timeout(300)
    assert page.locator(".rpcell").count() >= 1
    page.click("[data-rfilter='ps2']")
    page.wait_for_timeout(300)
    ok(page)


def test_picture_guide_has_no_checkboxes_and_names_both_parts(page):
    pillar(page, "picture")
    guide = page.locator(".rguide")
    assert guide.locator("li").count() == 3 and guide.locator("svg").count() == 3
    assert guide.locator("input[type=checkbox]").count() == 0
    text = guide.inner_text()
    assert "converter" in text.lower() and "Amazon" in text and "Taobao" not in text
    assert page.locator(".rba input[data-rba]").count() == 1
    ok(page)


def test_gsm_is_set_and_warns_for_a_game_that_went_black(page):
    page.evaluate("window.__retroGsm = null")
    page.locator("select[data-rgsm]").nth(1).select_option("9")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__retroGsm") == ["SLES_500.00", 9]
    page.evaluate("markGsm('SLES_500.00', true)")
    page.wait_for_timeout(200)
    msgs = []
    page.once("dialog", lambda d: (msgs.append(d.message), d.dismiss()))
    page.locator("select[data-rgsm]").nth(1).select_option("8")
    page.wait_for_timeout(300)
    shown = " ".join(msgs) + page.locator("body").inner_text()
    assert "black screen" in shown.lower()
    page.evaluate("markGsm('SLES_500.00', false)")
    ok(page)


def test_ps1_games_get_picture_settings(page):
    pillar(page, "picture")
    page.locator("select[data-rps1pic]").first.select_option("smooth")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__ps1Pic")
    ok(page)


def test_burner_presets_follow_console_and_disc(page):
    pillar(page, "burn")
    page.click("[data-rbcon='PS2']")
    page.wait_for_timeout(200)
    assert "on" in page.get_attribute(".rm[data-rbmed='DVD-R']", "class")
    assert "Won't play" in page.locator(".rm[data-rbmed='BD-R']").inner_text()
    assert page.locator("[data-rburn]").is_disabled()
    page.click("[data-rbpick]")
    page.wait_for_timeout(300)
    assert not page.locator("[data-rburn]").is_disabled()
    page.click("[data-rburn]")
    page.wait_for_timeout(200)
    assert page.evaluate("window.__retroBurn") is None
    page.click("[data-rburn]")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__retroBurn") == ["C:\\Games\\Sonic Heroes.iso", "D:\\", "PS2", "DVD-R"]
    page.click("[data-rbcon='Xbox 360']")
    page.wait_for_timeout(200)
    assert "on" in page.get_attribute(".rm[data-rbmed='DVD+R DL']", "class")
    ok(page)


def test_add_a_game_copies_it_with_a_progress_bar(page):
    pillar(page, "drive")
    page.click("[data-radd]")
    page.wait_for_selector("#retroDlg[open]")
    assert "SLUS-20718" in page.locator("#retroDlg").inner_text()
    page.click("#retroDlg [data-rgo]")
    page.wait_for_selector(".rjob", timeout=3000)
    page.wait_for_selector(".rjob.ok", timeout=5000)
    ok(page)


def test_your_sites_are_the_same_list_as_emulation(page):
    pillar(page, "sites")
    f = page.locator(".retrowrap #romAdd")
    f.locator("input[name=name]").fill("My site")
    f.locator("input[name=url]").fill("example.org")
    f.locator("button[type=submit]").click()
    page.wait_for_timeout(300)
    assert page.evaluate("state.settings.rom_sites") == [{"name": "My site", "url": "https://example.org"}]
    page.click(".subtab[data-view='modemu']")
    page.wait_for_selector(".mhero.emu")
    assert "My site" in page.locator(".msites").inner_text()
    page.locator("[data-romdel='0']").click()
    page.wait_for_timeout(200)
    page.click(".subtab[data-view='modretro']")
    page.wait_for_selector(".rpillars")
    ok(page)


def test_retro_night_saves(page):
    pillar(page, "play")
    page.select_option("#retroNightDay", "5")
    page.check("#retroNightOn")
    page.wait_for_timeout(200)
    n = page.evaluate("state.settings.retro_night")
    assert n["on"] is True and n["day"] == 5 and n["next"]
    ok(page)


SPILL = """() => { const W = document.querySelector('.retrowrap').getBoundingClientRect(), bad = [];
  for (const el of document.querySelectorAll('.retrowrap *')) {
    if (el.closest('.rba, svg')) continue;                       // the before/after picture is clipped on purpose
    const r = el.getBoundingClientRect();
    if (r.width && (r.right > W.right + 1 || r.left < W.left - 1)) bad.push(el.className || el.tagName);
  } return [...new Set(bad)].slice(0, 5); }"""


@pytest.mark.parametrize("size", [(1280, 720), (1536, 864), (1920, 1080), (2560, 1440)])
def test_nothing_spills_sideways_on_common_screens(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    try:
        for k in ["play", "picks", "drive", "picture", "copy", "burn", "saves", "sites"]:
            pillar(page, k)
            assert page.evaluate(SPILL) == [], (size, k)
    finally:
        page.set_viewport_size({"width": 1600, "height": 1000})
    ok(page)
