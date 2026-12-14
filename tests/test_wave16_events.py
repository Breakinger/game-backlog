"""2.2 events and news: Xbox Developer Direct, store sales read from the news (with their end dates), Steam's own
sale pages, the summer showcase schedule, your own events and the big events of the games you follow, tray
reminders, and finding the news feed behind a site you add. Synthetic pages only."""
import html
import json
import os
import sys
import tempfile
import time
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import events  # noqa: E402
import feeds  # noqa: E402

NOW = 1796652000          # Monday 7 December 2026, 14:00 UTC


def item(title, summary="", date=NOW):
    return {"title": title, "summary": summary, "date": date, "url": "https://example.com/a", "source": "Example"}


def test_developer_direct_is_its_own_event():
    hits = events.sightings([item("Xbox Developer Direct returns January 22 at 10am PT")], events.SERIES)
    assert [h["series"] for h in hits] == ["xbox_dd"]
    assert hits[0]["title"] == "Xbox Developer Direct" and hits[0]["timed"]
    assert not events.sightings([item("Xbox Games Showcase set for June 7 at 10am PT")], {"xbox_dd": events.SERIES["xbox_dd"]})


def test_store_sales_from_the_news_carry_their_end():
    hits = events.sightings([item("Fanatical Winter Sale is live now until January 5"),
                             item("Nintendo eShop holiday sale starts December 17", "Runs through January 4."),
                             item("Green Man Gaming Summer Sale kicks off today")], events.SERIES)
    by = {h["series"]: h for h in hits}
    assert by["fanatical_sale"]["title"] == "Fanatical Winter Sale" and by["fanatical_sale"]["start"] == NOW
    assert time.gmtime(by["fanatical_sale"]["end"])[:3] == (2027, 1, 6)        # the end of 5 January, roughly
    assert time.gmtime(by["nintendo_sale"]["start"])[1:3] == (12, 17) and time.gmtime(by["nintendo_sale"]["end"])[1:3] == (1, 5)
    assert by["gmg_sale"]["start"] == NOW
    for k in ("fanatical_sale", "nintendo_sale", "gmg_sale"):
        assert events.SERIES[k]["store"] and events.SERIES[k]["sale"]


def steam_sale_page(name="KONAMI Publisher Sale 2026", start=NOW - 86400, end=NOW + 86400):
    data = {"sale_sections": [{"capsules": [{"id": 1636440, "type": "game"}, {"id": 921851, "type": "sub"}]},
                              {"capsules": [{"id": 3859630, "type": "game"}, {"id": 4150530, "type": "dlc"}, {"id": 1636440, "type": "game"}]}]}
    ev = [{"event_name": name, "rtime32_start_time": start, "rtime32_end_time": end, "jsondata": json.dumps(data)}]
    return f'<html><head><meta property="og:image" content="https://cdn.example/konami.jpg"></head><body><div data-partnereventstore="{html.escape(json.dumps(ev))}"></div></body></html>'


def test_steam_sale_pages_give_name_dates_and_games():
    s = events.parse_steam_sale_page(steam_sale_page(), "https://store.steampowered.com/sale/konamipublishersale2026")
    assert s["title"] == "KONAMI Publisher Sale" and s["series"] == "steam_spot"
    assert s["appids"] == [1636440, 3859630, 4150530]               # games and DLC, once each; no packages
    assert s["start"] == NOW - 86400 and s["end"] == NOW + 86400 and s["art"] == "https://cdn.example/konami.jpg"
    assert events.parse_steam_sale_page("<html>no event here</html>", "x") is None


def test_steam_front_page_sales_skip_weekend_deals():
    featured = {"0": {"id": "cat_spotlight", "items": [{"name": "Publisher Sale", "url": "https://store.steampowered.com/sale/konami?snr=1"}]},
                "1": {"id": "cat_spotlight", "items": [{"name": "WEEKEND DEAL", "url": "https://store.steampowered.com/sale/vr"}]},
                "2": {"id": "cat_spotlight", "items": [{"name": "Free Weekend", "url": "https://store.steampowered.com/app/1"}]}}
    asked = []

    def get(u):
        asked.append(u)
        return json.dumps(featured) if u == events.STEAM_FEATURED else steam_sale_page()
    got = events.steam_spotlight_sales(get)
    assert len(got) == 1 and asked[1:] == ["https://store.steampowered.com/sale/konami"]


def test_sale_events_last_until_they_end():
    with tempfile.TemporaryDirectory() as d:
        e = events.Events(d)
        e.store = {"t": NOW, "steam": [], "seen": [{"series": "fanatical_sale", "title": "Fanatical Winter Sale", "start": NOW - 3 * 86400, "timed": False, "end": NOW + 86400}],
                   "spots": [events.parse_steam_sale_page(steam_sale_page(), "https://store.steampowered.com/sale/k")]}
        out = {x["series"]: x for x in e.current(NOW, refresh=False)["events"]}
        assert out["fanatical_sale"]["state"] == "live" and out["fanatical_sale"]["store"] == "fanatical"
        assert out["steam_spot"]["appids"] and out["steam_spot"]["links"][0] == ("Open the sale", "https://store.steampowered.com/sale/k")


def test_your_own_events_by_date_and_by_words():
    with tempfile.TemporaryDirectory() as d:
        e = events.Events(d)
        e.store = {"t": NOW, "steam": [], "seen": []}
        e.configure([{"id": "ubi", "name": "Ubisoft Forward", "words": "Ubisoft Forward, Ubi Forward", "hours": 1.5},
                     {"id": "mine", "name": "Friends' LAN", "start": NOW + 3600, "hours": 5, "link": "javascript:alert(1)"},
                     {"id": "", "name": "no id"}, "junk"])
        assert set(events.CUSTOM) == {"c:ubi", "c:mine"}
        assert events.CUSTOM["c:mine"]["links"] == []                    # only web links
        hits = events.sightings([item("Ubi Forward returns December 9 at 12pm PT")])
        assert hits and hits[0]["series"] == "c:ubi" and hits[0]["title"] == "Ubisoft Forward"
        out = e.current(NOW, refresh=False)["events"]
        lan = next(x for x in out if x["series"] == "c:mine")
        assert lan["custom"] and lan["state"] == "soon" and lan["end"] - lan["start"] == 5 * 3600
        e.configure([])
        assert not any(x["series"].startswith("c:") for x in e.current(NOW, refresh=False)["events"])


def test_followed_games_get_their_big_events():
    series = events.game_series(["Warframe: 1999", "Destiny 2", "x"])
    assert set(series) == {"g:warframe", "g:destiny-2"}
    hits = events.sightings([item("Destiny 2 Showcase set for December 10 at 9am PT"),
                             item("Warframe devstream 190 airs this Friday at 2pm ET"),
                             item("Destiny 2 patch notes for update 9.1"), item("Elden Ring showcase on June 1")], series)
    assert sorted((h["series"], h["title"]) for h in hits) == [("g:destiny-2", "Destiny 2 Showcase"), ("g:warframe", "Warframe devstream")]


def test_summer_showcase_schedule():
    listing = ('<div role="listitem"><a href="/events/wholesome-direct-2025"></a><img src="https://cdn.example/w.png" class="image-full is-cms-thumbnail">'
               '<h5 class="event-name-title">Wholesome Direct</h5><p class="event-desc-text">Joyful games.</p>Partner Showcase</div>'
               '<div role="listitem"><a href="/events/day-of-the-devs26"></a><h5 class="event-name-title">Day of the Devs</h5>Flagship Event</div>')
    shows = events.parse_sgf_list(listing)
    assert [(s["title"], s["kind"]) for s in shows] == [("Wholesome Direct", "Partner Showcase"), ("Day of the Devs", "Flagship Event")]
    assert shows[0]["art"] == "https://cdn.example/w.png"
    page = "<div>Date &amp; Time</div><div>June</div><div>6</div><div>9:00 am</div><div>PT</div>"
    june = 1780000000                                                   # May 2026
    assert time.gmtime(events.parse_sgf_when(page, june))[:5] == (2026, 6, 6, 16, 0)
    store = {"sgf": [{"title": "Wholesome Direct", "start": 1780761600, "kind": "Partner Showcase", "url": "u"}],
             "seen": [{"series": "tennocon", "title": "TennoCon", "start": 1784390400, "timed": True}]}      # 18 July 2026
    s = events.season(store, 1780761600 - 86400)
    assert s and s["tennocon"] and s["end"] == 1784390400 + 86400 and len(s["shows"]) == 2
    assert events.season(store, 1784390400 + 3 * 86400) is None          # over after TennoCon
    assert events.season({"sgf": [], "seen": []}, NOW) is None


def test_reminders_come_once_per_stage():
    import main
    api = object.__new__(main.Api)
    sent = []
    api._tray = types.SimpleNamespace(notify=lambda text, title="": sent.append(text))
    api._settings = {"event_reminders": {}}
    with tempfile.TemporaryDirectory() as d:
        api._dir = d
        tga = {"id": "tga-1", "series": "tga", "title": "The Game Awards 2026", "sale": False, "custom": False, "start": NOW + 30 * 3600,
               "end": NOW + 33 * 3600, "state": "soon"}
        side = dict(tga, id="sa", series="steam_awards", title="Steam Awards")
        api._events = types.SimpleNamespace(current=lambda now, refresh=False: {"events": [tga, side]})
        assert api._reminder_tick(NOW) == []                          # nothing until Home says what it shows
        api.remind_plan(["tga-1", "sa"])
        assert api._reminder_tick(NOW) == [sent[0]] and sent[0].startswith("Tomorrow: The Game Awards 2026 at ")
        assert api._reminder_tick(NOW + 60) == []                        # once
        api._settings = {"event_reminders": {"off": True}}
        assert api._reminder_tick(NOW + 29.5 * 3600) == []


def test_feeds_behind_a_site_you_add(monkeypatch):
    assert feeds.safe_url("www.gematsu.com") == "https://www.gematsu.com"
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "ftp://x.com/a", "https://user:pw@x.com", "not a site", ""):
        assert feeds.safe_url(bad) is None, bad
    rss = b'<?xml version="1.0"?><rss><channel><title>Example News</title><item><title>Hello</title><link>https://ex.com/1</link><pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
    pages = {"https://ex.com": (b'<html><head><link rel="alternate" type="application/rss+xml" href="/news.xml"></head></html>', "https://ex.com/"),
             "https://ex.com/news.xml": (rss, "https://ex.com/news.xml"),
             "https://plain.com": (b"<html><title>Plain</title><body>The Big Show returns June 3.</body></html>", "https://plain.com/")}

    def fetch(u, timeout=15):
        if u not in pages:
            raise OSError("404")
        return pages[u]
    monkeypatch.setattr(feeds, "_fetch_text", fetch)
    f = feeds.discover("ex.com")
    assert f["kind"] == "feed" and f["url"] == "https://ex.com/news.xml" and f["title"] == "Example News" and f["items"][0]["title"] == "Hello"
    p = feeds.discover("https://plain.com")
    assert p["kind"] == "page" and "Big Show returns June 3" in p["text"]
    assert feeds.discover("file:///etc/passwd")["error"]


def test_news_outlets_you_choose():
    import main
    api = object.__new__(main.Api)
    api._settings = {"news_outlets": {"off": ["Kotaku"], "added": [{"name": "Gematsu", "url": "https://www.gematsu.com/feed"},
                                                                   {"name": "Bad", "url": "javascript:x"}]}}
    names = [s[2] for s in api._news_sources()]
    assert "Kotaku" not in names and "IGN" in names and names[-1] == "Gematsu" and "Bad" not in names
    assert api._news_sources()[-1] == ("rss", ["https://www.gematsu.com/feed"], "Gematsu")


def test_an_update_reads_the_new_sources_at_once(monkeypatch):
    """2.2.1: a list saved by 2.1 (no Steam publisher sales in it) is read again on the first look, not hours later."""
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "events.json"), "w") as f:
        json.dump({"t": time.time() - 60, "steam": [], "seen": []}, f)
    E = events.Events(d)
    started = []
    monkeypatch.setattr(E, "refresh", lambda: started.append(1))
    r = E.current()
    time.sleep(0.2)
    assert started and r["reading"]
    E.store["v"] = events.STORE_V
    started.clear()
    r = E.current()
    time.sleep(0.2)
    assert not started and not r["reading"]


def test_settings_lists_the_shows_and_checks_a_source(monkeypatch):
    """2.4.3: since 2.2.0 both failed (the events module was never imported there), so Settings → Events had no
    switch for The Game Awards, State of Play or the Directs, and checking a source for your own event always failed."""
    import main
    api = object.__new__(main.Api)
    keys = [e["key"] for e in api.events_catalog()]
    assert {"tga", "sop", "direct"} <= set(keys) and "steam_awards" not in keys
    feed = {"kind": "feed", "url": "https://ex.com/feed", "title": "Example", "items": [{"title": "Nintendo Direct returns June 3"}, {"title": "Patch notes"}]}
    monkeypatch.setattr(main.feeds, "discover", lambda url, kind="": feed)
    r = api.event_source_check("ex.com", "Nintendo Direct")
    assert r["kind"] == "feed" and r["count"] == 2 and r["hits"] == ["Nintendo Direct returns June 3"]
