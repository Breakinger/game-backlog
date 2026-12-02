"""The Reddit window and the hidden reader read posts off the page as it's shown. Built here: a page with today's
Reddit markup (shreddit-post) and one with old Reddit's, read in Chromium with the same script the app runs."""
import json
import os
import pathlib
import sys

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
import feeds  # noqa: E402

NEW = """<html><head><title>r/DCULeaks+MarvelStudiosSpoilers</title></head><body>
<shreddit-post permalink="/r/DCULeaks/comments/1x/set_photo/" post-title="Set photo from Atlanta" content-href="https://i.redd.it/abc.jpeg"
  created-timestamp="2026-12-02T19:00:00.000000+0000" subreddit-prefixed-name="r/DCULeaks" domain="i.redd.it">
  <shreddit-post-flair><a><span>Set Photos</span></a></shreddit-post-flair>
  <img src="https://preview.redd.it/abc.jpeg?width=640">
</shreddit-post>
<shreddit-post permalink="/r/MarvelStudiosSpoilers/comments/2y/rumor/" post-title="Rumor: casting news" content-href="https://www.reddit.com/r/MarvelStudiosSpoilers/comments/2y/rumor/"
  created-timestamp="2026-12-02T18:00:00.000000+0000" subreddit-prefixed-name="r/MarvelStudiosSpoilers" spoiler>
  <shreddit-post-flair><a><span>Rumor</span></a></shreddit-post-flair>
  <div slot="text-body"><p>Two sources say so.</p></div>
</shreddit-post>
<shreddit-post permalink="/r/DCULeaks/comments/3z/rules/" post-title="Rules" subreddit-prefixed-name="r/DCULeaks" stickied></shreddit-post>
<shreddit-post permalink="/r/funny/comments/4w/ad/" post-title="Not followed" subreddit-prefixed-name="r/funny"></shreddit-post>
</body></html>"""

OLD = """<html><head><title>DCULeaks</title></head><body><div id="siteTable">
<div class="thing link" data-permalink="/r/DCULeaks/comments/5v/leak/" data-url="https://variety.com/story" data-subreddit-prefixed="r/DCULeaks">
  <a class="thumbnail"><img src="https://b.thumbs.redditmedia.com/t.jpg"></a><a class="title">Trade report: casting</a>
  <span class="linkflairlabel">News</span><time datetime="2026-12-02T17:00:00+00:00"></time></div>
</div></body></html>"""


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        yield b.new_page()
        b.close()


def read(page, markup):
    page.set_content(markup)
    out = json.loads(page.evaluate(feeds.READ_REDDIT_JS))
    return out["rows"], out["title"]


def test_reads_todays_reddit_page(page):
    rows, title = read(page, NEW)
    assert title.startswith("r/DCULeaks")
    label = {"dculeaks": "r/DCULeaks", "marvelstudiosspoilers": "r/MarvelStudiosSpoilers"}
    posts = feeds.page_posts(rows, label)
    assert [p["title"] for p in posts] == ["Set photo from Atlanta", "Rumor: casting news"]   # pinned and unfollowed left out
    a, b = posts
    assert a["url"] == "https://www.reddit.com/r/DCULeaks/comments/1x/set_photo/" and a["source"] == "r/DCULeaks"
    assert a["flair"] == "Set Photos" and a["kind"] == "leak" and a["images"] == ["https://i.redd.it/abc.jpeg"]
    assert a["thumb"].startswith("https://preview.redd.it/") and a["date"] == 1796238000
    assert b["kind"] == "rumor" and b["spoiler"] and b["text"] == "Two sources say so." and b["link"] == ""


def test_reads_old_reddit_page(page):
    rows, _ = read(page, OLD)
    posts = feeds.page_posts(rows, "r/DCULeaks")
    assert len(posts) == 1 and posts[0]["link"] == "https://variety.com/story" and posts[0]["domain"] == "variety.com"
    assert posts[0]["kind"] == "news" and posts[0]["thumb"] == "https://b.thumbs.redditmedia.com/t.jpg"


def test_a_block_page_reads_as_no_posts(page):
    rows, title = read(page, "<html><head><title>Blocked</title></head><body>You've been blocked by network security.</body></html>")
    assert rows == [] and title == "Blocked"
