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

def _fresh_reddit(monkeypatch, browser=None, page=None):
    monkeypatch.setattr(feeds, "BROWSER_FETCH", {"fn": browser})
    monkeypatch.setattr(feeds, "BROWSER_PAGE", {"fn": page})
    monkeypatch.setattr(feeds, "REDDIT_APP", {"id": None})
    monkeypatch.setattr(feeds, "_way", {"last": None})
    monkeypatch.setattr(feeds, "_skip", {})
    monkeypatch.setattr(feeds, "REDDIT", health.Gate("Reddit", gap=0, rest=60))


# what www.reddit.com/r/<sub>/new/.rss sends: an Atom feed, with the post's HTML in <content>
ATOM = """<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
<category term="DCULeaks" label="r/DCULeaks"/><updated>2026-12-02T20:00:00+00:00</updated><id>/r/DCULeaks/new/.rss</id>
<link rel="alternate" href="https://www.reddit.com/r/DCULeaks/new/"/><title>newest submissions : DCULeaks</title>
<entry><author><name>/u/someone</name><uri>https://www.reddit.com/user/someone</uri></author><category term="DCULeaks" label="r/DCULeaks"/>
<content type="html">&lt;!-- SC_OFF --&gt;&lt;div class="md"&gt;&lt;p&gt;Per &lt;a href="https://example.com/scoop"&gt;the trades&lt;/a&gt;, filming starts in &lt;strong&gt;March&lt;/strong&gt;.&lt;/p&gt;
&lt;ul&gt;&lt;li&gt;Atlanta&lt;/li&gt;&lt;li&gt;London&lt;/li&gt;&lt;/ul&gt;&lt;/div&gt;&lt;!-- SC_ON --&gt; &amp;#32; submitted by &amp;#32; &lt;a href="https://www.reddit.com/user/someone"&gt; /u/someone &lt;/a&gt; &lt;br/&gt; &lt;span&gt;&lt;a href="https://www.reddit.com/r/DCULeaks/comments/1abc/rumor_filming_starts_in_march/"&gt;[link]&lt;/a&gt;&lt;/span&gt; &amp;#32; &lt;span&gt;&lt;a href="https://www.reddit.com/r/DCULeaks/comments/1abc/rumor_filming_starts_in_march/"&gt;[comments]&lt;/a&gt;&lt;/span&gt;</content>
<id>t3_1abc</id><link href="https://www.reddit.com/r/DCULeaks/comments/1abc/rumor_filming_starts_in_march/"/>
<updated>2026-12-02T19:00:00+00:00</updated><published>2026-12-02T19:00:00+00:00</published><title>[Rumor] Filming starts in March</title></entry>
<entry><author><name>/u/other</name></author><category term="DCULeaks" label="r/DCULeaks"/>
<content type="html">&lt;table&gt; &lt;tr&gt;&lt;td&gt; &lt;a href="https://www.reddit.com/r/DCULeaks/comments/1abd/set_photo/"&gt; &lt;img src="https://b.thumbs.redditmedia.com/x.jpg" alt="Set photo" title="Set photo" /&gt; &lt;/a&gt; &lt;/td&gt;&lt;td&gt; &amp;#32; submitted by &amp;#32; &lt;a href="https://www.reddit.com/user/other"&gt; /u/other &lt;/a&gt; &lt;br/&gt; &lt;span&gt;&lt;a href="https://i.redd.it/abc123.jpeg"&gt;[link]&lt;/a&gt;&lt;/span&gt; &amp;#32; &lt;span&gt;&lt;a href="https://www.reddit.com/r/DCULeaks/comments/1abd/set_photo/"&gt;[comments]&lt;/a&gt;&lt;/span&gt; &lt;/td&gt;&lt;/tr&gt;&lt;/table&gt;</content>
<id>t3_1abd</id><media:thumbnail url="https://b.thumbs.redditmedia.com/x.jpg"/><link href="https://www.reddit.com/r/DCULeaks/comments/1abd/set_photo/"/>
<updated>2026-12-02T18:00:00+00:00</updated><published>2026-12-02T18:00:00+00:00</published><title>Set photo from Atlanta</title></entry>
</feed>"""


def test_reddit_feed_reads_posts_like_the_listing():
    posts = feeds.reddit_feed(ATOM.encode(), "r/DCULeaks")
    assert [p["title"] for p in posts] == ["[Rumor] Filming starts in March", "Set photo from Atlanta"]
    a, b = posts
    assert a["url"] == "https://www.reddit.com/r/DCULeaks/comments/1abc/rumor_filming_starts_in_march/"
    assert a["kind"] == "rumor" and a["flair"] == "Rumor" and a["date"] == 1796238000
    assert "[the trades](https://example.com/scoop)" in a["text"] and "**March**" in a["text"] and "- London" in a["text"]
    assert "submitted by" not in a["text"] and a["link"] == ""
    assert b["images"] == ["https://i.redd.it/abc123.jpeg"] and b["thumb"] == "https://b.thumbs.redditmedia.com/x.jpg"
    assert b["domain"] == "i.redd.it" and b["text"] == "" and b["kind"] == "other"


def test_reddit_feed_refuses_a_login_page():
    with pytest.raises(Exception):
        feeds.reddit_feed(b"<!doctype html><html><body>Log in</body></html>", "r/x")


def test_reddit_uses_the_feed_when_the_listing_is_refused(monkeypatch):
    """What users saw: Reddit refused the JSON listing, and Masterlog gave up without trying the feed."""
    calls = []

    def fake(req, *a, **k):
        url = req.full_url
        calls.append(url)
        if ".json" in url:
            raise http_error(url, 403)
        assert url.startswith("https://www.reddit.com/r/") and url.endswith("/new/.rss?limit=50")
        assert "masterlog" in req.get_header("User-agent").lower()      # says who it is, no browser disguise
        return io.BytesIO(ATOM.encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    _fresh_reddit(monkeypatch)
    posts = feeds.reddit("DCULeaks", "r/DCULeaks")
    assert len(posts) == 2 and len(calls) == 2
    assert not feeds.REDDIT.resting()
    # next subreddit: straight to the feed, the refused listing isn't asked again
    calls.clear()
    feeds.reddit("MarvelStudiosSpoilers", "r/MarvelStudiosSpoilers")
    assert len(calls) == 1 and calls[0].endswith("/r/MarvelStudiosSpoilers/new/.rss?limit=50")


def test_reddit_rests_only_after_every_way_is_refused(monkeypatch):
    calls, browser = [], []

    def refuse(req, *a, **k):
        calls.append(req.full_url)
        raise http_error(req.full_url, 403)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)

    def browser_fetch(url):
        browser.append(url)
        raise IOError("HTTP 403")
    _fresh_reddit(monkeypatch, browser_fetch)
    with pytest.raises(IOError) as e:
        feeds.reddit("GameDeals", "r/GameDeals")
    assert len(calls) == 2 and len(browser) == 2       # listing, feed, then both through the browser, once each
    assert "HTTP 403" in str(e.value) and "HTTP 403" in feeds.WHY["text"]
    for sub in ("PS5Deals", "PS4Deals", "NintendoSwitchDeals", "FreeGameFindings"):
        with pytest.raises(health.Resting):
            feeds.reddit(sub, sub)
    assert len(calls) == 2 and len(browser) == 2       # then Reddit rests: the rest of the subreddits don't ask at all
    assert feeds.REDDIT.until - time.time() <= 60 + 1


def test_reddit_through_the_browser_when_plain_requests_are_blocked(monkeypatch):
    listing = {"data": {"children": [{"data": {"title": "[Steam] Hollow Knight (50% off)", "permalink": "/r/GameDeals/x",
                                               "created_utc": 1700000000, "url_overridden_by_dest": "https://store.steampowered.com/app/367520",
                                               "domain": "store.steampowered.com"}}]}}
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, *a, **k: (_ for _ in ()).throw(http_error("u", 403)))
    _fresh_reddit(monkeypatch, lambda url: json.dumps(listing))
    posts = feeds.reddit("GameDeals", "r/GameDeals")
    assert posts and posts[0]["title"].startswith("[Steam] Hollow Knight")
    assert feeds._way["last"] == "browser" and feeds._skip.get("json", 0) > time.time()   # plain requests rest; the browser keeps working
    assert not feeds.REDDIT.resting()


def test_reddit_reads_the_page_when_everything_else_is_refused(monkeypatch):
    """One request for all four subreddits; when the listing and feed are refused even in the browser, the posts are
    read off the subreddit page itself, the way you'd see it."""
    asked, pages = [], []
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, *a, **k: (asked.append(req.full_url), (_ for _ in ()).throw(http_error(req.full_url, 403)))[1])

    def page(url):
        pages.append(url)
        return [{"title": "Set photo", "permalink": "/r/DCULeaks/comments/1x/set_photo/", "sub": "r/DCULeaks", "flair": "Set Photos",
                 "date": "2026-12-02T19:00:00.000000+0000"},
                {"title": "Casting", "permalink": "/r/MarvelStudiosSpoilers/comments/2y/c/", "sub": "r/MarvelStudiosSpoilers", "flair": "Rumor"}]
    _fresh_reddit(monkeypatch, lambda url: (_ for _ in ()).throw(IOError("HTTP 403")), page)
    posts = feeds.reddit_many(feeds.DEFAULT_SUBS)
    multi = "+".join(feeds.DEFAULT_SUBS)
    assert all(f"/r/{multi}/" in u for u in asked) and len(asked) == 2
    assert pages == [f"https://www.reddit.com/r/{multi}/new/"]
    assert [(p["source"], p["kind"]) for p in posts] == [("r/DCULeaks", "leak"), ("r/MarvelStudiosSpoilers", "rumor")]
    assert feeds._way["last"] == "page" and not feeds.REDDIT.resting()


def test_opening_reddit_yourself_gives_every_way_a_fresh_chance(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, *a, **k: (_ for _ in ()).throw(http_error(req.full_url, 403)))
    _fresh_reddit(monkeypatch)
    with pytest.raises(IOError):
        feeds.reddit("DCULeaks", "r/DCULeaks")
    assert feeds.REDDIT.resting() and feeds._skip and feeds.WHY["text"]
    feeds.reddit_unblock()
    assert not feeds.REDDIT.resting() and not feeds._skip and not feeds.WHY["text"]


def test_leaks_tab_says_what_reddit_said_and_when_it_tries_again(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, *a, **k: (_ for _ in ()).throw(http_error(req.full_url, 429)))
    _fresh_reddit(monkeypatch)
    out = feeds.Feeds().section("leaks", 50, [("reddit", s, "r/" + s) for s in feeds.DEFAULT_SUBS])
    assert out["errors"] == ["r/" + s + ": blocked" for s in feeds.DEFAULT_SUBS]
    assert "HTTP 429" in out["why"] and out["retry"] > time.time()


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
