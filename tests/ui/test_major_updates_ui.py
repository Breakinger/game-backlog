"""2.3.7: Steam's MAJOR UPDATE and expansions stand out (cover, list, game page, What's new, a notification once), and
the platform you set stays on top of a copy only seen on a linked account (Warframe on Steam, PS5 on PlayStation)."""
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
        pg.wait_for_timeout(3000)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_the_platform_you_set_stays_on_top(page):
    page.wait_for_function("state.facts && state.facts.Warframe", timeout=15000)
    top = page.evaluate("(() => { const g = collapse(withCopies(state.games)).find(g => g.name === 'Warframe'); return [g.platform, !!g.virtual, (dupsOf.get(g) || []).map(d => d.platform)]; })()")
    assert top == ["Epic Games", False, ["PS5"]], top
    ok(page)


def test_major_update_badges_and_one_notification(page):
    page.evaluate("uiSet('major_told', {}); refreshUpdated(); 1")
    page.wait_for_timeout(800)
    t = page.locator("#toast").inner_text()
    assert "major update or expansion" in t or "Major update: Warframe" in t, t
    page.evaluate("$('#toast').hidden = true; refreshUpdated(); 1")
    page.wait_for_timeout(800)
    assert page.locator("#toast").is_hidden()                    # told once
    page.evaluate("go('library'); 1")
    page.wait_for_timeout(800)
    assert page.locator(".freshline.major", has_text="Major update").count()
    assert page.locator(".freshline.major", has_text="Major expansion").count()
    assert page.locator(".freshline:not(.major)", has_text="Newly updated!").count()     # a hotfix stays the small one
    gid = page.evaluate("state.games.find(g => g.name === 'Warframe').id")
    page.evaluate(f"openPanel('game', {gid}); 1")
    page.wait_for_timeout(900)
    assert "Tau" in page.locator(".freshbar.major").inner_text()
    page.evaluate("closePanel(); state.mode = 'list'; go('library'); 1")
    page.wait_for_timeout(700)
    assert page.locator(".fresh-dot.major", has_text="MAJOR").count()
    page.evaluate("state.mode = 'covers'; go('home'); 1")
    page.wait_for_timeout(2500)
    assert page.locator("#whatsNew .wn-kind.k-big", has_text="Major update").count()
    ok(page)
