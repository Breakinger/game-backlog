"""2.4 Retro Bay in a browser, on the stand-in library: the fourth Modding tab, the PS2's drive with its games, the
starter plan and play clock, picks with filters, Sharper picture, the burner presets, PS1, Your sites shared with
Emulation, the ON PS2 badge, and the phone's play clock. Fails on any script error."""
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
        pg.wait_for_selector(".mhero.retro", timeout=5000)
        pg.wait_for_selector(".rpick", timeout=5000)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_retro_bay_is_the_fourth_tab_and_finds_the_drive(page):
    assert page.locator(".subtab").all_inner_texts() == ["Overview", "Modpacks", "Emulation", "Retro Bay"]
    assert page.get_attribute(".tab[data-view='modding']", "aria-selected") == "true"
    hero = page.locator(".mhero.retro").inner_text()
    assert "Your PS2's drive" in hero and "3 PS2 games, 1 PS1" in hero and "61 GB free" in hero
    assert page.locator(".rgames .rgame").count() == 3
    ok(page)


def test_on_ps2_badge_shows_for_games_on_the_drive(page):
    on = page.evaluate("state.settings.ps2_drive.games")
    assert len(on) == 3
    assert page.locator(".rgame .typetag.ps2").count() == 3
    ok(page)


def test_plan_lists_owned_ps2_games_and_the_clock_runs(page):
    first = page.locator(".rplan li.first b").first.inner_text()
    assert first and first in page.locator(".rgoal").inner_text()
    assert page.locator(".rplan li").count() <= 5
    page.locator(".rplan li.first [data-rclock]").click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__now.via") == "PS2"
    page.locator("[data-rclock='stop']").click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__now") is None
    ok(page)


def test_picks_filter_between_ps2_and_deck(page):
    plats = page.locator(".rpick .rchip.plat").all_inner_texts()
    assert plats and set(plats) == {"PS2"}
    page.click("[data-rfilter='deck']")
    page.wait_for_timeout(300)
    plats = page.locator(".rpick .rchip.plat").all_inner_texts()
    assert plats and "PS2" not in plats
    assert page.locator(".rpick .rchip.deck").count() >= 1
    page.click("[data-rfilter='ps2']")
    ok(page)


def test_sharper_picture_sets_gsm_and_ticks_the_step(page):
    page.locator(".rgame select[data-rgsm]").nth(1).select_option("9")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__retroGsm") == ["SLES_500.00", 9]
    page.click("[data-rgsmall]")
    page.wait_for_timeout(600)
    assert page.evaluate("uiGet('retro_steps').gsm") is True
    ok(page)


def test_burner_presets_follow_console_and_disc(page):
    page.click("[data-rbcon='PS2']")
    page.wait_for_timeout(200)
    assert "on" in page.get_attribute(".rm[data-rbmed='DVD-R']", "class")          # the best pick for PS2
    assert "Won't play" in page.locator(".rm[data-rbmed='BD-R']").inner_text()
    assert page.locator("[data-rburn]").is_disabled()                              # no game picked yet
    page.click("[data-rbpick]")
    page.wait_for_timeout(300)
    assert not page.locator("[data-rburn]").is_disabled()
    page.click("[data-rburn]")                                                     # first press asks for a blank disc
    page.wait_for_timeout(200)
    assert page.evaluate("window.__retroBurn") is None
    page.click("[data-rburn]")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__retroBurn") == ["C:\\Games\\Sonic Heroes.iso", "D:\\", "PS2", "DVD-R"]
    page.click("[data-rbcon='Xbox 360']")                                         # no best pick: the first that burns
    page.wait_for_timeout(200)
    assert "on" in page.get_attribute(".rm[data-rbmed='DVD+R DL']", "class")
    assert "flash" in page.locator(".rburn .rnote").inner_text().lower() or "needs" in page.get_attribute(".rburn .rnote", "class")
    ok(page)


def test_add_a_game_copies_it_with_a_progress_bar(page):
    page.click("[data-radd]")
    page.wait_for_selector("#retroDlg[open]")
    assert "SLUS-20718" in page.locator("#retroDlg").inner_text()
    page.click("#retroDlg [data-rgo]")
    page.wait_for_selector(".rjob", timeout=3000)
    page.wait_for_selector(".rjob.ok", timeout=5000)
    ok(page)


def test_your_sites_are_the_same_list_as_emulation(page):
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
    ok(page)


def test_retro_night_saves(page):
    page.click(".subtab[data-view='modretro']")
    page.wait_for_selector(".mhero.retro")
    page.select_option("#retroNightDay", "5")
    page.check("#retroNightOn")
    page.wait_for_timeout(200)
    n = page.evaluate("state.settings.retro_night")
    assert n["on"] is True and n["day"] == 5 and n["next"]
    ok(page)
