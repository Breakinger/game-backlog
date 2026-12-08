"""2.3.3 Smooth: the background and the holiday scenery cost a few layers, not a hundred; without the graphics card (or with
Effects: Off) they keep still, so scrolling stays smooth; Settings says when the graphics card isn't drawing Masterlog."""
import os
import pathlib

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = (ROOT / "dev" / "preview.html").as_uri()

MOVING = """() => document.getAnimations().filter(a => a.playState === 'running' && a.effect?.target?.closest?.('#towers, #festBg, #festFx')).length"""
FPS = """async () => { const v = document.querySelector('#view'); let n = 0; const t0 = performance.now();
  await new Promise(r => { let d = 1; (function f(now) { n++; v.scrollTop += 30 * d; if (v.scrollTop + v.clientHeight >= v.scrollHeight - 2) d = -1; if (v.scrollTop <= 0) d = 1;
    now - t0 < 3000 ? requestAnimationFrame(f) : r(); })(t0); });
  return n / 3; }"""


def launch(p):
    exe = os.environ.get("CHROME")
    return p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])


def opened(b, query=""):
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(URL + query)
    pg.wait_for_timeout(2500)
    pg.evaluate("festPreview('2026-12-08'); 1")
    return pg


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = launch(p)
        yield b
        b.close()


def test_snow_is_three_sheets_not_a_flake_each(browser):
    pg = opened(browser)
    assert pg.locator("#festFx .snow").count() == 3
    assert pg.locator("#festFx .flake").count() == 0
    # nothing in the scenery is blurred or recoloured as a whole each frame any more
    assert pg.evaluate("getComputedStyle(document.querySelector('#festBg')).filter") == "none"
    assert pg.evaluate("getComputedStyle(document.querySelector('#festBg .tree')).filter") == "none"
    assert pg.locator("#towers .dust").count() == 1 and pg.locator("#towers .scan").count() == 0
    assert pg.evaluate("getComputedStyle(document.querySelector('#towers .floor')).transform") == "none"
    assert pg.evaluate(MOVING) > 0                                      # with the graphics card it still moves
    assert not pg.evaluate("document.body.classList.contains('soft-draw')")
    assert not pg.errors, pg.errors
    pg.close()


def test_without_the_graphics_card_the_background_keeps_still_and_scrolling_is_smooth(browser):
    pg = opened(browser, "?soft")
    assert pg.evaluate("document.body.classList.contains('soft-draw')")
    assert pg.evaluate(MOVING) == 0
    assert pg.evaluate("getComputedStyle(document.querySelector('#festFx')).display") == "none"
    assert pg.locator("#festBg .tree").count() == 2                     # the scenery is still there, just still
    pg.click(".tab[data-view='library']")
    pg.wait_for_timeout(1200)
    # the test browser draws without a graphics card too: before 2.3.3 it managed about 8 frames a second here
    assert pg.evaluate(FPS) > 25
    pg.evaluate("openSettings(false, 'sound'); 1")
    pg.wait_for_timeout(300)
    note = pg.locator("#drawNote")
    assert note.is_visible() and "graphics card isn't drawing Masterlog" in note.inner_text()
    assert not pg.errors, pg.errors
    pg.close()


def test_effects_off_keeps_the_background_still_too(browser):
    pg = opened(browser)
    pg.evaluate("state.settings.fx_level = 'off'; applyFx(); 1")
    pg.wait_for_timeout(200)
    assert pg.evaluate(MOVING) == 0
    assert pg.evaluate("document.querySelector('#drawNote').hidden")      # the graphics card is fine: no note
    pg.evaluate("state.settings.fx_level = 'full'; applyFx(); 1")
    pg.wait_for_timeout(200)
    assert pg.evaluate(MOVING) > 0
    assert not pg.errors, pg.errors
    pg.close()
