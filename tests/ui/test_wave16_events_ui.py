"""2.2 events, sales, news outlets and holidays in a browser, on the stand-in library: a store sale shows the
wishlist games it covers, reminders at the top of Home, Settings → Events & sales, your own news outlets, the
summer showcase season and the holiday decorations. Fails on any script error."""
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
        pg.wait_for_timeout(3500)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def home(pg):
    pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); if (state.catalog !== 'games') switchCatalog('games'); loadDeals(true); loadEvents(true); go('home'); 1")
    pg.wait_for_timeout(1200)


def test_a_sale_shows_the_wishlist_games_it_covers(page):
    home(page)
    # favourites and the top 10 are sent along, so Masterlog watches for their own events
    assert isinstance(page.evaluate("window.__follow"), list)
    assert page.evaluate("homeEvents().some(e => e.id === 'konami')")
    card = page.locator(".ev[data-ev='konami']")
    names = card.locator(".ev-sale .ev-nom b").all_inner_texts()
    # only wishlist games in the sale (appids 100, 103, 106, 109 in the stand-in) that Steam has discounted
    want = page.evaluate("""state.games.filter(g => g.status === 'Wishlist' && [100, 103, 106, 109].includes(dealState.data.games[g.name]?.appid) && dealState.data.games[g.name]?.steam?.discount > 0).map(g => g.name)""")
    assert sorted(names) == sorted(want) and names
    assert card.locator(".ev-off").first.inner_text().startswith("-")
    ok(page)


def test_console_sales_only_when_you_own_games_there(page):
    home(page)
    owns = page.evaluate("ownsFor('nintendo')")
    ids = page.evaluate("eventState.data.events.map(e => e.id)")
    assert ("eshop" in ids) == owns
    page.evaluate("state.settings.sale_stores = { nintendo: !ownsFor('nintendo') }; loadEvents(true); 1")
    page.wait_for_timeout(600)
    assert ("eshop" in page.evaluate("eventState.data.events.map(e => e.id)")) != owns
    page.evaluate("state.settings.sale_stores = {}; loadEvents(true); 1")
    ok(page)


def test_reminders_on_home(page):
    page.evaluate("state.settings.event_reminders = {}; uiSet('remind_hidden', {}); 1")
    home(page)
    box = page.locator("#evRemind")
    assert box.is_visible()
    tga = box.locator(".evr", has_text="The Game Awards 2026")
    assert tga.count() == 1 and "in 1d" in tga.inner_text()
    assert box.locator(".evr", has_text="Steam Awards").count() == 0        # small things don't get a reminder
    tga.locator("[data-evwatch]").click()
    assert page.evaluate("state.settings.event_reminders.watch.tga") == 1
    assert "Reminder set" in tga.inner_text()
    assert "tga" in page.evaluate("window.__remindIds")
    tga.locator("[data-evhide]").click()
    assert box.locator(".evr", has_text="The Game Awards 2026").count() == 0
    ok(page)



def test_each_event_once_on_home(page):
    """2.5: the strip at the top shows live and next events, the Events section the rest; Details moves an event
    from the strip into the section as a full card."""
    page.evaluate("state.settings.event_reminders = {}; uiSet('remind_hidden', {}); eventState.opened.clear(); 1")
    home(page)
    strip = page.evaluate("[...document.querySelectorAll('#evRemind .evr')].map(x => x.dataset.evr)")
    section = page.evaluate("[...document.querySelectorAll('#eventsHome .ev')].map(x => x.dataset.ev)")
    assert "sop" in strip and "konami" in section
    assert not set(strip) & set(section)
    page.locator("#evRemind .evr[data-evr='sop'] [data-evshow]").click()
    page.wait_for_timeout(400)
    assert page.locator("#evRemind .evr[data-evr='sop']").count() == 0
    assert page.locator("#eventsHome .ev[data-ev='sop']").count() == 1
    assert page.evaluate("homeEvents()[eventState.i].id") == "sop"
    # with reminders off there's no strip, so the section has every event
    page.evaluate("state.settings.event_reminders = { off: true }; fillEvents(); 1")
    assert page.evaluate("homeEvents().length === eventState.data.events.length && document.querySelector('#evRemind').hidden")
    page.evaluate("state.settings.event_reminders = {}; eventState.opened.clear(); fillEvents(); 1")
    ok(page)


def test_settings_events_and_your_own(page):
    page.evaluate("openSettings(false, 'events'); 1")
    page.wait_for_timeout(600)
    pane = page.locator("#eventsBox")
    assert "Xbox Developer Direct" in pane.inner_text() and "Green Man Gaming" in pane.inner_text()
    pane.locator("[data-evoff='tga']").uncheck(force=True)
    assert "tga" in page.evaluate("state.settings.events_off")
    page.wait_for_timeout(500)
    assert "tga" not in page.evaluate("eventState.data.events.map(e => e.id)")
    pane.locator("[data-evoff='tga']").check(force=True)
    form = page.locator("#evAdd")
    form.locator("input[name=ev_name]").fill("Ubisoft Forward")
    form.locator("input[name=ev_source]").fill("news.example.com")
    page.locator("#evAddBtn").click()
    page.wait_for_timeout(800)
    custom = page.evaluate("state.settings.events_custom")
    assert custom[-1]["name"] == "Ubisoft Forward" and custom[-1]["source"] == "https://news.example.com/feed"
    assert "Watching Example News" in pane.inner_text() and "Ubisoft Forward returns June 12" in page.inner_text("#evNote")
    page.locator("[data-evdel]").last.click()
    assert page.evaluate("state.settings.events_custom.length") == len(custom) - 1
    ok(page)


def test_news_tab_and_your_outlets(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); switchCatalog('news'); go('breaking'); 1")
    page.wait_for_timeout(1000)
    assert page.locator("#tabs").inner_text().split("\n")[0].strip() == "News"
    page.locator("#outletsOpen").click()
    page.wait_for_timeout(300)
    page.fill("#outAddQ", "www.gematsu.com")
    page.locator("#outAdd").click()
    page.wait_for_timeout(800)
    assert page.evaluate("state.settings.news_outlets.added[0]") == {"name": "Gematsu", "url": "https://www.gematsu.com/feed"}
    page.locator("[data-outlet='Kotaku']").uncheck(force=True)
    assert "Kotaku" in page.evaluate("state.settings.news_outlets.off")
    page.locator("[data-outdel='0']").click()
    assert page.evaluate("state.settings.news_outlets.added") == []
    page.evaluate("$('#subsDialog').close(); switchCatalog('games'); 1")
    ok(page)


def test_summer_showcase_season(page):
    page.evaluate("""(() => { const now = Date.now() / 1000; window.__season = { start: now - 86400, end: now + 20 * 86400, tennocon: true, shows: [
      { title: 'Wholesome Direct', start: now, kind: 'Partner Showcase', hours: 1, url: 'https://www.summergamefest.com/events/wholesome' },
      { title: 'TennoCon', start: now + 19 * 86400, kind: 'Warframe convention', hours: 8, watch: [['YouTube', 'x']] }] }; })()""")
    home(page)
    box = page.locator("#seasonHome")
    assert box.is_visible() and "until TennoCon" in box.inner_text()
    assert box.locator(".sday.today .sshow", has_text="Wholesome Direct").count() == 1
    page.evaluate("state.settings.events_off = ['season']; fillSeason(); 1")
    assert not box.is_visible()
    page.evaluate("state.settings.events_off = []; window.__season = null; 1")
    ok(page)


def test_holidays(page):
    for day, cls, hello in [("2027-01-07", "fest-xmas", "Merry Christmas"), ("2026-12-31", "fest-nye", None), ("2027-01-01", "fest-ny", "Happy New Year 2027"),
                            ("2027-05-02", "fest-easter", "Christ is risen! Happy Easter"), ("2026-10-31", "fest-halloween", "Happy Halloween")]:
        page.evaluate("state.settings.holidays = { calendar: 'orthodox' }; 1")
        page.evaluate(f"festPreview('{day}'); 1")
        assert page.evaluate(f"document.body.classList.contains('{cls}')"), day
        assert page.locator("#festFx").count() == 1
        # 2.2.1: the scenery behind the library (tree, graveyard, meadow, fireworks or stars)
        scene = {"fest-xmas": ".tree", "fest-halloween": ".graves", "fest-easter": ".bunny", "fest-ny": ".burst", "fest-nye": ".star"}[cls]
        assert page.locator(f"#festBg {scene}").count() >= 1, day
        assert page.evaluate("getComputedStyle($('#festBg')).zIndex") == "0"
        if hello:
            assert hello in page.inner_text("#festHello"), day
            page.locator("#festHello button").click()
            page.wait_for_timeout(450)
        else:
            assert "New Year in" in page.inner_text("#festCount")
    # Western: Christmas on 25 December, and 7 January is ordinary
    page.evaluate("state.settings.holidays = { calendar: 'western' }; festPreview('2026-12-25'); 1")
    assert page.evaluate("document.body.classList.contains('fest-big')")
    page.evaluate("festPreview('2027-01-07'); 1")
    assert not page.evaluate("document.body.classList.contains('fest-xmas')")
    page.evaluate("state.settings.holidays = { off: true }; festPreview('2026-12-25'); 1")
    assert page.locator("#festFx").count() == 0 and page.locator("#festBg").count() == 0
    page.evaluate("state.settings.holidays = {}; festPreview(null); 1")
    ok(page)


def test_easter_dates():
    import subprocess, json
    js = (ROOT / "app" / "ui" / "js" / "08s-holidays.js").read_text()
    start = js.index("function easterWestern"); end = js.index("/* where Christmas")
    code = js[start:end] + "console.log(JSON.stringify([2025, 2026, 2027].map(y => [easterWestern(y), easterOrthodox(y)].map(d => `${d.getMonth() + 1}-${d.getDate()}`))));"
    node = subprocess.run(["node", "-e", code], capture_output=True, text=True)
    if node.returncode:
        pytest.skip("node isn't installed")
    assert json.loads(node.stdout) == [["4-20", "4-20"], ["4-5", "4-12"], ["3-28", "5-2"]]
