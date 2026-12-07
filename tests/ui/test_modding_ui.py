"""2.3 Modding in a browser, on the stand-in library: the tab after Backlog, the game being modded with Play modded,
mod managers with Scan this PC and Add your own, the mod page, modpacks, Emulation with your own sites, the
background, and Simple mode hiding it all. Fails on any script error."""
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
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_tab_sits_after_backlog_and_shows_the_modded_game(page):
    tabs = page.locator("#tabs .tab").all_inner_texts()
    assert tabs[:3] == ["Home", "Backlog", "Modding"]
    page.click(".tab[data-view='modding']")
    page.wait_for_selector(".mhero h1", timeout=4000)
    assert page.locator(".mhero h1").inner_text() == "The Elder Scrolls V: Skyrim"     # the Modded run that's Playing
    assert "Mod Organizer 2 · Lorerim" in page.locator(".mhero").inner_text()
    assert page.get_attribute(".tab[data-view='modding']", "aria-selected") == "true"
    names = page.locator(".mgames .modg > b").all_inner_texts()
    assert names[0] == "The Elder Scrolls V: Skyrim" and "Minecraft" in names and "Cyberpunk 2077" not in names   # on the wishlist
    assert page.evaluate("document.body.classList.contains('modding-on') && !document.getElementById('modBg').hidden")
    ok(page)


def test_modding_now_card_has_the_games_art_behind_it(page):
    page.click(".tab[data-view='modding']")
    page.wait_for_selector("#modHeroBg.on", timeout=4000)
    bg = page.locator("#modHeroBg")
    assert "wide" in bg.get_attribute("class")                                    # the hero art, like the game page
    assert "url(" in bg.evaluate("e => e.style.backgroundImage")
    ok(page)


def test_play_modded_uses_the_profile(page):
    page.locator(".mhero [data-modplay]").click()
    page.wait_for_timeout(300)
    assert page.evaluate("window.__modPlayed") == ["The Elder Scrolls V: Skyrim", "mo2:C:\\Lorerim\\profiles\\Lorerim"]
    ok(page)


def test_mod_managers_scan_and_launch(page):
    cards = page.locator(".modtools .mt")
    assert cards.count() == 7
    assert "Installed" in cards.first.inner_text()
    page.locator(".mt:has-text('Prism Launcher') [data-modtool]").click()
    page.wait_for_timeout(200)
    assert page.evaluate("window.__modLaunched") == "prism"
    page.click("#modScan")
    page.wait_for_timeout(700)
    assert page.evaluate("window.__modScans") == 1
    assert "scanned just now" in page.locator(".mh:has-text('Mod managers')").inner_text()
    assert page.locator(".msites .ms").count() == 8
    ok(page)


def test_add_your_own_app(page):
    page.locator("button.madd[data-modadd]").click()
    page.wait_for_selector("#modAppForm")
    page.click("[data-modpick]")
    page.wait_for_timeout(200)
    f = page.locator("#modAppForm")
    assert f.locator("input[name=name]").input_value() == "Deadlock Mod Manager"
    f.locator("input[name=game]").fill("Minecraft")
    f.locator("input[name=game]").press("Enter")
    assert "Minecraft" in page.locator("#modAppGames").inner_text()
    f.locator("button[type=submit]").click()
    page.wait_for_timeout(600)
    assert page.locator("#modAppForm").count() == 0
    card = page.locator(".mt:has-text('Deadlock Mod Manager')")
    assert card.count() == 1 and "Your app" in card.inner_text()
    ok(page)


def test_mod_page_opens_and_closes(page):
    page.locator(".modg[data-modpage='The Elder Scrolls V: Skyrim']").click()
    page.wait_for_selector(".mpage h1")
    assert page.locator(".mpage h1").inner_text() == "The Elder Scrolls V: Skyrim"
    page.wait_for_selector("#modSites button")
    assert "Nexus Mods" in page.locator("#modSites").inner_text()
    assert "Starts the program picked in Mod Organizer" in page.locator(".mpage").inner_text()
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    assert page.locator(".mpage").count() == 0
    ok(page)


def test_modpacks_yours_and_popular(page):
    page.click(".subtab[data-view='modpacks']")
    page.wait_for_selector(".mpacks .mp", timeout=4000)
    page.wait_for_timeout(500)
    text = page.locator("#view").inner_text()
    assert "Lorerim" in text and "Nolvus Ascension" in text and "Get with Wabbajack" in text
    page.select_option("#packTool", "vortex")                                     # launcher
    page.wait_for_timeout(200)
    assert "Night City Plus" in page.locator("#view").inner_text() and "Nolvus Ascension" not in page.locator("#view").inner_text()
    page.click("[data-packclear]")
    page.select_option("#packGame", "Minecraft")                                  # game
    page.wait_for_timeout(200)
    text = page.locator("#view").inner_text()
    assert "Fabulously Optimized" in text and "Night City Plus" not in text and "Lorerim" not in text
    page.click("[data-packclear]")
    page.wait_for_timeout(200)
    page.locator("#packLo").fill("6")                                              # mod count: 500 and up
    page.wait_for_timeout(200)
    text = page.locator("#view").inner_text()
    assert "500+ mods" in text and "Nolvus Ascension" in text and "Night City Plus" not in text
    assert "Fabulously Optimized" not in text and "doesn't say how many mods" in text or "don't say how many mods" in text
    page.locator("#packHi").fill("4")                                              # pushes the low handle down with it: up to 100
    page.wait_for_timeout(200)
    assert page.locator("#packLo").input_value() == "4"
    page.click("[data-packclear]")
    ok(page)


def test_emulation_lists_emulators_and_your_sites(page):
    page.click(".subtab[data-view='modemu']")
    page.wait_for_selector(".mhero.emu")
    assert page.locator(".memus .memu.on").count() == 4 and page.locator(".memus .memu.off").count() == 3
    page.locator(".memu.on [data-emulaunch]").first.click()
    page.wait_for_timeout(200)
    assert page.evaluate("window.__emuLaunched") == "pcsx2"
    page.locator(".memu.off [data-emudeck]").first.click()
    page.wait_for_timeout(200)
    assert page.evaluate("window.__emudeck") == 1
    f = page.locator("#romAdd")
    f.locator("input[name=name]").fill("My site")
    f.locator("input[name=url]").fill("example.org")
    f.locator("button[type=submit]").click()
    page.wait_for_timeout(200)
    assert page.evaluate("state.settings.rom_sites") == [{"name": "My site", "url": "https://example.org"}]
    page.locator("[data-romdel='0']").click()
    page.wait_for_timeout(200)
    assert page.evaluate("state.settings.rom_sites") == []
    ok(page)


def test_simple_mode_hides_modding(page):
    page.evaluate("state.settings.simple_mode = true; applySimple(); render(); 1")
    page.wait_for_timeout(200)
    assert "Modding" not in page.locator("#tabs").inner_text()
    assert not page.evaluate("document.body.classList.contains('modding-on')")
    page.evaluate("state.settings.simple_mode = false; applySimple(); render(); 1")
    ok(page)
