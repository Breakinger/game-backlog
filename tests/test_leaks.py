"""Leaks and rumors: the subreddits you follow, read as posts only. No network: Reddit's listing shape is built here."""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import feeds  # noqa: E402


def post(**kw):
    base = {"title": "T", "permalink": "/r/DCULeaks/comments/abc/t/", "created_utc": 1764500000, "selftext": "", "domain": "self.DCULeaks",
            "link_flair_text": "Rumor", "score": 10, "num_comments": 99}
    base.update(kw)
    return {"kind": "t3", "data": base}


def listing(*posts):
    return {"data": {"children": list(posts)}}


def test_flair_kinds():
    k = feeds.kind_of
    assert [k(f) for f in ("Rumour", "Rumor", "Unverified", "Scooper Claim")] == ["rumor"] * 4
    assert [k(f) for f in ("Leak", "Set Photos", "Datamine")] == ["leak"] * 3
    assert [k(f) for f in ("News", "Official", "Trailer", "Box Office", "Confirmed")] == ["news"] * 5
    assert [k(f) for f in ("Discussion", "Meta", "Fan Art", "Speculation", "Humor", "Question")] == ["talk"] * 6
    assert [k(f) for f in ("Removed - Not a leak", "Removed: Rule 3", "Fake", "Debunked")] == ["gone"] * 4
    assert k("") == "other" and k("Kittens") == "other"


def test_sub_names():
    assert feeds.sub_name("r/DCULeaks") == "DCULeaks"
    assert feeds.sub_name("https://www.reddit.com/r/MarvelStudiosSpoilers/new/") == "MarvelStudiosSpoilers"
    assert feeds.sub_name(" GamingLeaksAndRumours ") == "GamingLeaksAndRumours"
    assert feeds.sub_name("not a sub!") is None and feeds.sub_name("") is None


def test_posts_keep_text_and_pictures_and_drop_removed():
    gallery = post(title="Gallery", media_metadata={"a": {"status": "valid", "e": "Image", "p": [{"x": 640, "u": "https://preview.redd.it/a.jpg?w=640&amp;s=1"}],
                                                          "s": {"u": "https://i.redd.it/a.jpg"}}},
                   gallery_data={"items": [{"media_id": "a"}]})
    out = feeds._reddit_posts(listing(
        post(title="Long", selftext="Line one\n\n**bold** and more " * 50),
        post(title="Gone", removed_by_category="moderator"),
        post(title="Pinned", stickied=True),
        post(title="Link", url_overridden_by_dest="https://variety.com/x", domain="variety.com", link_flair_text="News"),
        post(title="Deleted text", selftext="[removed]"),
        gallery), "r/DCULeaks")
    titles = [p["title"] for p in out]
    assert titles == ["Long", "Link", "Deleted text", "Gallery"]
    assert len(out[0]["text"]) > 1000 and len(out[0]["summary"]) <= 262
    assert out[1]["link"] == "https://variety.com/x" and out[1]["kind"] == "news"
    assert out[2]["text"] == ""
    assert out[3]["images"] == ["https://preview.redd.it/a.jpg?w=640&s=1"] and out[3]["thumb"]


def test_section_reads_all_subreddits_in_one_request_and_drops_removed_flairs(monkeypatch):
    calls = []

    def fake(sub, label):
        calls.append((sub, label))
        out = []
        for s in sub.split("+"):
            out += [{"title": s + " a", "url": f"https://www.reddit.com/r/{s}/1", "date": 2, "source": label[s.lower()], "kind": "rumor", "flair": "Rumor"},
                    {"title": s + " b", "url": f"https://www.reddit.com/r/{s}/2", "date": 1, "source": label[s.lower()], "kind": "gone", "flair": "Removed"}]
        return out

    monkeypatch.setattr(feeds, "reddit", fake)
    f = feeds.Feeds()
    src = [("reddit", s, "r/" + s) for s in feeds.DEFAULT_SUBS]
    out = f.section("leaks", 50, src)
    assert calls == [("+".join(feeds.DEFAULT_SUBS), {s.lower(): "r/" + s for s in feeds.DEFAULT_SUBS})]   # one request, not four
    assert len(out["items"]) == 4 and all(i["kind"] != "gone" for i in out["items"])
    assert {i["source"] for i in out["items"]} == {"r/" + s for s in feeds.DEFAULT_SUBS}
    # the 15-minute cache: a second look doesn't ask Reddit again
    f.section("leaks", 50, src)
    assert len(calls) == 1
    # posts from the Reddit window stand in for the next read
    f2 = feeds.Feeds()
    f2.offer(src, [{"title": "from the window", "url": "https://www.reddit.com/r/DCULeaks/comments/9/x/", "date": 5, "source": "r/DCULeaks", "kind": "leak"}])
    assert [i["title"] for i in f2.section("leaks", 50, src)["items"]] == ["from the window"] and len(calls) == 1
