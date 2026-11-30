"""Outside sources that turned the app away or rate-limited it: the app must back off instead of asking again,
and a guessed wiki address with no wiki behind it must not count as the site being down."""
import io
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "..", "app"))
import deals  # noqa: E402
import events  # noqa: E402
import feeds  # noqa: E402
import health  # noqa: E402

FIX = os.environ.get("FIXTURES") or os.path.join(ROOT, "fixtures")


def http_error(url, code, headers=None):
    import email.message
    msg = email.message.Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError(url, code, "nope", msg, io.BytesIO(b""))


# ---------- health: guessed Fextralife wikis ----------

def test_missing_fextralife_wiki_is_not_an_outage(tmp_path, monkeypatch):
    h = health.Health(str(tmp_path))
    monkeypatch.setattr(health, "H", h)
    real = socket.getaddrinfo

    def fake_dns(host, *a, **k):
        if host == "wiki.fextralife.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("107.150.176.1", 443))]
        return real(host, *a, **k)
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns)
    err = urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))
    assert health._no_such_wiki("notagame.wiki.fextralife.com", err)
    # the wiki site itself unreachable: that's a real outage
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror(-2, "x")))
    assert not health._no_such_wiki("notagame.wiki.fextralife.com", err)
    # other sites and other errors are untouched
    assert not health._no_such_wiki("www.cheapshark.com", err)
    assert not health._no_such_wiki("eldenring.wiki.fextralife.com", urllib.error.URLError(socket.timeout()))


def test_bundles_report_each_store_on_its_own():
    assert health._source("www.humblebundle.com")[1] == "Humble Bundle"
    assert health._source("www.fanatical.com")[1] == "Fanatical"
    assert health._source("www.humblebundle.com")[0] != health._source("www.fanatical.com")[0]


# ---------- the gate ----------

def test_gate_spaces_requests_and_rests_after_a_refusal():
    g = health.Gate("Test", gap=0.2, rest=60)
    t = time.time()
    g.wait()
    g.wait()
    assert time.time() - t >= 0.19
    assert g.check(http_error("https://x", 429, {"Retry-After": "120"}))
    assert g.resting() and g.until - time.time() > 100   # Retry-After is longer than the rest: honoured
    with pytest.raises(health.Resting):
        g.wait()
    g.until = 0
    g.check(http_error("https://x", 403))
    assert g.until - time.time() > 110                   # second strike: twice as long
    assert not g.check(http_error("https://x", 500))     # a server error isn't a refusal


# ---------- CheapShark ----------

def test_cheapshark_stops_after_429(monkeypatch):
    calls = []

    def fake(url, headers=None, timeout=20):
        calls.append(url)
        raise http_error(url, 429)
    monkeypatch.setattr(deals, "_json", fake)
    monkeypatch.setattr(deals, "CHEAPSHARK", health.Gate("CheapShark", gap=0, rest=60))
    with pytest.raises(urllib.error.HTTPError):
        deals.cheapshark_id("Hollow Knight", 367520)
    for _ in range(5):
        with pytest.raises(health.Resting):
            deals.cheapshark_id("Hollow Knight", 367520)
    assert len(calls) == 1


# ---------- Reddit ----------

def test_reddit_rests_after_a_refusal_instead_of_trying_every_way(monkeypatch):
    calls = []

    def refuse(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        calls.append(url)
        raise http_error(url, 403)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    browser = []

    def browser_fetch(url):
        browser.append(url)
        raise IOError("HTTP 403")
    monkeypatch.setattr(feeds, "BROWSER_FETCH", {"fn": browser_fetch})
    monkeypatch.setattr(feeds, "REDDIT_APP", {"id": None})
    monkeypatch.setattr(feeds, "_plain_blocked", {"until": 0})
    monkeypatch.setattr(feeds, "REDDIT", health.Gate("Reddit", gap=0, rest=60))
    with pytest.raises(IOError):
        feeds.reddit("GameDeals", "r/GameDeals")
    assert len(calls) == 1 and len(browser) == 1       # one plain try, one browser try, then stop
    for sub in ("PS5Deals", "PS4Deals", "NintendoSwitchDeals", "FreeGameFindings"):
        with pytest.raises(health.Resting):
            feeds.reddit(sub, sub)
    assert len(calls) == 1 and len(browser) == 1       # the rest of the subreddits don't ask at all


def test_reddit_through_the_browser_when_plain_requests_are_blocked(monkeypatch):
    listing = {"data": {"children": [{"data": {"title": "[Steam] Hollow Knight (50% off)", "permalink": "/r/GameDeals/x",
                                               "created_utc": 1700000000, "url_overridden_by_dest": "https://store.steampowered.com/app/367520",
                                               "domain": "store.steampowered.com"}}]}}
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, *a, **k: (_ for _ in ()).throw(http_error("u", 403)))
    monkeypatch.setattr(feeds, "BROWSER_FETCH", {"fn": lambda url: json.dumps(listing)})
    monkeypatch.setattr(feeds, "REDDIT_APP", {"id": None})
    monkeypatch.setattr(feeds, "_plain_blocked", {"until": 0})
    monkeypatch.setattr(feeds, "REDDIT", health.Gate("Reddit", gap=0, rest=60))
    posts = feeds.reddit("GameDeals", "r/GameDeals")
    assert posts and posts[0]["title"].startswith("[Steam] Hollow Knight")
    assert feeds._plain_blocked["until"] > time.time()   # plain requests rest; the browser keeps working
    assert not feeds.REDDIT.resting()


# ---------- Fanatical ----------

def test_fanatical_rests_for_a_day_after_a_block(monkeypatch):
    calls = []

    def fake(url, headers=None, timeout=20):
        calls.append(url)
        raise http_error(url, 403)
    monkeypatch.setattr(deals, "_json", fake)
    monkeypatch.setattr(deals, "FANATICAL", health.Gate("Fanatical", gap=0, rest=24 * 3600, longest=3 * 24 * 3600))
    with pytest.raises(urllib.error.HTTPError):
        deals.fanatical_bundles()
    with pytest.raises(health.Resting):
        deals.fanatical_bundles()
    assert len(calls) == 1 and deals.FANATICAL.until - time.time() > 23 * 3600


# ---------- event art ----------

BANNER = ('{"banner":{"imageBannerViewModel":{"image":{"sources":['
          '{"url":"https://yt3.googleusercontent.com/abc=w1060-fcrop64=1,0-k-c0xffffffff-no-nd-rj","width":1060,"height":175},'
          '{"url":"https://yt3.googleusercontent.com/abc=w2560-fcrop64=1,0-k-c0xffffffff-no-nd-rj","width":2560,"height":423},'
          '{"url":"https://yt3.googleusercontent.com/abc=w1707-fcrop64=1,0-k-c0xffffffff-no-nd-rj","width":1707,"height":282}]}}}}')


def test_youtube_banner_picks_the_widest():
    assert events.youtube_banner(BANNER) == "https://yt3.googleusercontent.com/abc=w2560-fcrop64=1,0-k-c0xffffffff-no-nd-rj"
    assert events.youtube_banner("<html>no banner</html>") is None


def test_game_awards_art_skips_the_blocked_site():
    pages = events.art_pages({"series": "tga"})
    assert pages and not any("thegameawards.com" in p for p in pages)
    assert events.art_pages({"series": "tga", "url": "https://news.example/tga"})[0] == "https://news.example/tga"
    assert events.art_pages({"series": "sop"}) == ["https://blog.playstation.com/"]


def test_youtube_banner_live_copy():
    """The canary saves a fresh copy of The Game Awards' channel page; its banner must still be readable."""
    path = os.path.join(FIX, "yt_tga.html")
    if not os.path.exists(path):
        pytest.skip("no copy of yt_tga.html yet")
    assert (events.youtube_banner(open(path, encoding="utf-8", errors="replace").read()) or "").startswith("https://yt3.googleusercontent.com/")


def test_fanatical_reads_games_from_the_bundle_list(monkeypatch):
    listing = [{"name": "Build your own Boomer Shooter Bundle", "slug": "boomer", "type": "pick-and-mix", "available_valid_until": 1799481600,
                "bundle_covers": [{"name": "ULTRAKILL", "type": "game"}, {"name": "Doom Eternal", "type": "game"}]},
               {"name": "Robotics Book Bundle", "slug": "robots", "type": "bundle", "bundle_covers": [{"name": "AI for Robotics", "type": "book"}]}]
    calls = []
    monkeypatch.setattr(deals, "_json", lambda url, headers=None, timeout=20: calls.append((url, headers)) or listing)
    monkeypatch.setattr(deals, "FANATICAL", health.Gate("Fanatical", gap=0, rest=60))
    out = deals.fanatical_bundles()
    assert [b["name"] for b in out] == ["Build your own Boomer Shooter Bundle"]
    assert out[0]["items"] == ["ULTRAKILL", "Doom Eternal"] and out[0]["url"].endswith("/pick-and-mix/boomer")
    assert len(calls) == 1 and calls[0][1]["User-Agent"].startswith("Masterlog/")   # one request, saying who it is
