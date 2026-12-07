"""The News catalog: breaking news from the gaming press, leaks and rumours from the subreddits you follow, and
updates for your own games. Reads public RSS feeds and Reddit's public listings and feeds; nothing is posted or logged in."""
import concurrent.futures as cf
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime

BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
REDDIT_UA = "windows:masterlog:1.0 (personal game backlog app)"
FRESH = 15 * 60   # each source is fetched at most every 15 minutes

SECTIONS = {
    "breaking": [
        ("rss", ["https://feeds.feedburner.com/ign/games-all", "https://www.ign.com/rss/v2/articles/feed?categories=games"], "IGN"),
        ("rss", ["https://www.pcgamer.com/rss/"], "PC Gamer"),
        ("rss", ["https://kotaku.com/rss"], "Kotaku"),
        ("rss", ["https://www.eurogamer.net/feed"], "Eurogamer"),
        ("steam", 593110, "Steam"),
        ("rss", ["https://news.google.com/rss/search?q=" + urllib.parse.quote("site:bloomberg.com video games when:14d") + "&hl=en-US&gl=US&ceid=US:en"], "Bloomberg"),
        ("rss", ["https://bsky.app/profile/jasonschreier.bsky.social/rss"], "Jason Schreier"),
    ],
}
NS = {"media": "http://search.yahoo.com/mrss/", "atom": "http://www.w3.org/2005/Atom", "content": "http://purl.org/rss/1.0/modules/content/"}


def _get(url, ua=BROWSER_UA, timeout=15, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": accept, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _clean(text, limit=300):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _date(s):
    if not s:
        return 0
    try:
        return int(parsedate_to_datetime(s).timestamp())
    except Exception:
        pass
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except Exception:
        return 0


def _img_in(text):
    m = re.search(r"<img[^>]+src=[\"']([^\"']+)", text or "", re.I)
    return html.unescape(m.group(1)) if m else None


def parse_feed(raw, source):
    """RSS 2.0 or Atom into news items, with a thumbnail wherever the feed has one."""
    root = ET.fromstring(raw)
    out = []
    items = root.findall(".//item") or root.findall(".//atom:entry", NS)
    for it in items:
        atom = it.tag.endswith("entry")
        title = (it.findtext("atom:title", "", NS) if atom else it.findtext("title")) or ""
        if atom:
            link_el = it.find("atom:link[@rel='alternate']", NS)
            if link_el is None:
                link_el = it.find("atom:link", NS)
            link = link_el.get("href") if link_el is not None else ""
            date = _date(it.findtext("atom:published", "", NS) or it.findtext("atom:updated", "", NS))
            body = it.findtext("atom:content", "", NS) or it.findtext("atom:summary", "", NS)
        else:
            link = it.findtext("link") or ""
            date = _date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
            body = it.findtext("content:encoded", "", NS) or it.findtext("description") or ""
        thumb = None
        for tag in ("media:thumbnail", "media:content", "media:group/media:content", "media:group/media:thumbnail"):
            el = it.find(tag, NS)
            if el is not None and el.get("url") and (el.get("medium") in (None, "image") or tag.endswith("thumbnail")):
                thumb = el.get("url")
                break
        if not thumb:
            enc = it.find("enclosure")
            if enc is not None and (enc.get("type") or "").startswith("image"):
                thumb = enc.get("url")
        thumb = thumb or _img_in(body)
        src = it.find("source")
        label = source
        if source == "Bloomberg" and src is not None and src.text:
            if "bloomberg" not in src.text.lower():
                continue
            if title.endswith(" - " + src.text):
                title = title[: -len(src.text) - 3]
        summary = _clean(body)
        if source == "Jason Schreier":
            title, summary = (summary[:140] + ("…" if len(summary) > 140 else "")), ""
        out.append({"title": html.unescape(title).strip(), "url": link, "date": date, "source": label,
                    "summary": summary if summary != title else "", "thumb": thumb})
    return out


MAX_PAGE = 4 * 1024 * 1024
FEED_PATHS = ("feed", "rss", "feed.xml", "rss.xml", "atom.xml", "index.xml", "feeds/posts/default")


def safe_url(text):
    """A web address you typed, tidied: http(s) only, with https:// added when it's left out. None if it isn't one."""
    u = (text or "").strip()
    if not u or len(u) > 500 or any(c.isspace() for c in u):
        return None
    if not re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
        u = "https://" + u
    p = urllib.parse.urlsplit(u)
    if p.scheme.lower() not in ("http", "https") or not p.hostname or "." not in p.hostname or p.username or p.password:
        return None
    return u


def _fetch_text(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept": "application/rss+xml, application/atom+xml, text/xml, text/html;q=0.9, */*;q=0.5",
                                               "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(MAX_PAGE), r.geturl()


def _feed_title(raw):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return ""
    t = root.findtext("channel/title") or root.findtext("atom:title", "", NS) or ""
    return html.unescape(t).strip()


def discover(text, label=None):
    """Find the news feed behind an address you typed: the feed itself, a feed the page links to, or one at a
    usual place (/feed, /rss…). {"kind": "feed", "url", "title", "items"}, or {"kind": "page", "url", "title",
    "text"} when the page has no feed (events can still read dates from it), or {"error"}."""
    url = safe_url(text)
    if not url:
        return {"error": "That doesn't look like a web address. Paste the site's address, like www.gematsu.com."}
    try:
        raw, final = _fetch_text(url)
    except Exception as e:
        return {"error": f"Couldn't open {urllib.parse.urlsplit(url).hostname} ({e.__class__.__name__})."}

    def as_feed(raw, u):
        try:
            items = parse_feed(raw, label or "")
        except Exception:
            return None
        title = _feed_title(raw) or urllib.parse.urlsplit(u).hostname
        return {"kind": "feed", "url": u, "title": title, "items": [dict(i, source=label or title) for i in items]}

    head = raw[:600].lstrip().lower()
    if head.startswith(b"<?xml") or b"<rss" in head or b"<feed" in head:
        f = as_feed(raw, final)
        if f:
            return f
    page = raw.decode("utf-8", "replace")
    cands = []
    for m in re.finditer(r"<link\b[^>]*>", page, re.I):
        tag = m.group(0)
        if re.search(r"rel=[\"']?alternate", tag, re.I) and re.search(r"type=[\"']?application/(rss|atom)\+xml", tag, re.I):
            h = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if h:
                cands.append(urllib.parse.urljoin(final, html.unescape(h.group(1))))
    base = "{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(final))
    cands += [urllib.parse.urljoin(base, p) for p in FEED_PATHS]
    for c in list(dict.fromkeys(cands))[:10]:
        if not safe_url(c):
            continue
        try:
            raw2, final2 = _fetch_text(c, timeout=10)
        except Exception:
            continue
        f = as_feed(raw2, final2)
        if f and f["items"]:
            return f
    tm = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    title = _clean(tm.group(1), 80) if tm else urllib.parse.urlsplit(final).hostname
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    return {"kind": "page", "url": final, "title": title, "text": _clean(body, 20000)}


BROWSER_FETCH = {"fn": None}   # set by the app: reads a Reddit page through its own browser engine
REDDIT_APP = {"id": None}   # optional: your own free Reddit app ID (Settings), the reliable way past Reddit's blocks
_reddit_token = {"token": None, "until": 0}


def _reddit_oauth():
    if not REDDIT_APP.get("id"):
        return None
    if _reddit_token["token"] and time.time() < _reddit_token["until"]:
        return _reddit_token["token"]
    import base64
    auth = base64.b64encode(f"{REDDIT_APP['id']}:".encode()).decode()
    req = urllib.request.Request("https://www.reddit.com/api/v1/access_token", method="POST",
                                 data=urllib.parse.urlencode({"grant_type": "https://oauth.reddit.com/grants/installed_client",
                                                              "device_id": "DO_NOT_TRACK_THIS_DEVICE"}).encode(),
                                 headers={"Authorization": f"Basic {auth}", "User-Agent": REDDIT_UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=15) as r:
        out = json.load(r)
    _reddit_token.update(token=out["access_token"], until=time.time() + int(out.get("expires_in", 3600)) - 120)
    return _reddit_token["token"]


# Leaks and rumours: the subreddits you follow (Settings in the tab), only their posts, never the comments
DEFAULT_SUBS = ["GamingLeaksAndRumours", "LeaksAndRumors", "DCULeaks", "MarvelStudiosSpoilers"]
SUB_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_]{1,20}$")
# what a post's flair says it is. Moderators' "removed" marks and debunked posts are dropped; chat is hidden by default
_GONE = re.compile(r"^\s*removed|not a (leak|rumou?r)|\brule ?\d|low.?effort|duplicate|repost|misleading|\bfake\b|debunk|\bfalse\b|\bspam\b", re.I)
_TALK = re.compile(r"discuss|\bmeta\b|question|opinion|theor|humou?r|meme|megathread|\bpoll\b|\bfan\b|fan.?(art|made|cast|edit)|request|apprecia|"
                   r"\brant\b|off.?topic|weekly|daily|community|shitpost|joke|recommend|\bhelp\b|specula|serious|reaction|\bama\b|mod post|petition|prediction", re.I)
_RUMOR = re.compile(r"rumou?r|unverified|unconfirmed|claim|scoop|insider|hearsay|alleged|whisper", re.I)
_LEAK = re.compile(r"leak|datamin|set (photo|pic|image|video)|spy (shot|photo)|footage", re.I)
_NEWS = re.compile(r"news|official|announce|trailer|teaser|release|box office|casting|\bcast\b|first look|promo|poster|clip|interview|article|"
                   r"report|confirm|image|video|reveal|press|update|patch|marketing|merch|toy|still|rating|trade", re.I)


def kind_of(flair):
    """leak, rumor, news, talk (discussion and other chat), gone (removed or debunked) or other (no flair or one we don't know)."""
    f = (flair or "").strip()
    if not f:
        return "other"
    for kind, rx in (("gone", _GONE), ("talk", _TALK), ("rumor", _RUMOR), ("leak", _LEAK), ("news", _NEWS)):
        if rx.search(f):
            return kind
    return "other"


def sub_name(text):
    """'r/DCULeaks', 'https://www.reddit.com/r/DCULeaks/new' or 'DCULeaks' -> 'DCULeaks' (None if it isn't one)."""
    t = (text or "").strip()
    m = re.search(r"(?:^|/)r/([A-Za-z0-9_]+)", t)
    t = m.group(1) if m else t.strip("/ ")
    return t if SUB_NAME.match(t) else None


def _images(p):
    """The post's pictures, largest sensible size first: a gallery, or the preview of an image or link post."""
    out = []
    meta = p.get("media_metadata") or {}
    for g in ((p.get("gallery_data") or {}).get("items") or [])[:8]:
        m = meta.get(g.get("media_id")) or {}
        if m.get("status") != "valid" or m.get("e") not in ("Image", "AnimatedImage"):
            continue
        res = [r for r in (m.get("p") or []) if r.get("x", 0) <= 1080]
        best = (res[-1] if res else None) or m.get("s") or {}
        u = best.get("u") or best.get("gif")
        if u:
            out.append(html.unescape(u))
    if not out:
        for im in ((p.get("preview") or {}).get("images") or [])[:1]:
            res = [r for r in (im.get("resolutions") or []) if r.get("width", 0) <= 1080]
            best = (res[-1] if res else None) or im.get("source") or {}
            if best.get("url"):
                out.append(html.unescape(best["url"]))
    return out


def _lab(label, sub):
    """A post's source label: the label given, or for several subreddits read at once, the one for its subreddit."""
    if isinstance(label, dict):
        return label.get((sub or "").lower()) or ("r/" + sub if sub else "Reddit")
    return label


def _reddit_posts(data, label):
    out = []
    for c in (data.get("data") or {}).get("children") or []:
        p = c.get("data") or {}
        if p.get("over_18") or p.get("stickied") or p.get("removed_by_category"):
            continue
        if isinstance(label, dict) and (p.get("subreddit") or "").lower() not in label:
            continue
        thumb = None
        imgs = ((p.get("preview") or {}).get("images") or [])
        if imgs:
            res = imgs[0].get("resolutions") or []
            pick = next((r for r in res if r.get("width", 0) >= 320), None) or (res[-1] if res else imgs[0].get("source"))
            thumb = pick and html.unescape(pick.get("url") or "")
        elif str(p.get("thumbnail", "")).startswith("http"):
            thumb = p["thumbnail"]
        link = p.get("url_overridden_by_dest") or ""
        domain = p.get("domain") or ""
        text = p.get("selftext") or ""
        if text.strip() in ("[removed]", "[deleted]"):
            text = ""
        pics = _images(p)
        flair = html.unescape(p.get("link_flair_text") or "").strip()
        out.append({"title": html.unescape(p.get("title", "")), "url": "https://www.reddit.com" + p.get("permalink", ""),
                    "date": int(p.get("created_utc") or 0), "source": _lab(label, p.get("subreddit")), "summary": _clean(text, 260),
                    "thumb": thumb or (pics[0] if pics else None), "flair": flair, "kind": kind_of(flair), "spoiler": bool(p.get("spoiler")),
                    "score": p.get("score"), "comments": p.get("num_comments"),
                    "text": text[:8000], "images": pics,
                    "link": link if link and "reddit.com" not in domain and not domain.startswith("self.") else "",
                    "domain": domain if domain and not domain.startswith("self.") else ""})
    return out


def _md(body):
    """The text of a post in Reddit's feed (HTML) back into the small part of Reddit's formatting the reader shows."""
    t = re.sub(r"(?is)<a [^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", lambda m: f"[{re.sub(r'<[^>]+>', '', m.group(2)).strip()}]({html.unescape(m.group(1))})", body)
    t = re.sub(r"(?is)</?(strong|b)>", "**", t)
    t = re.sub(r"(?is)</?(em|i)>", "*", t)
    t = re.sub(r"(?is)<li[^>]*>", "\n- ", t)
    t = re.sub(r"(?is)<h\d[^>]*>", "\n\n## ", t)
    t = re.sub(r"(?is)<br\s*/?>", "\n", t)
    t = re.sub(r"(?is)</(p|ul|ol|h\d|blockquote|pre|table)>", "\n\n", t)
    t = re.sub(r"(?is)<[^>]+>", "", t)
    t = html.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", t)).strip()


_TITLE_TAG = re.compile(r"^\s*[\[(]([^\])]{2,30})[\])]")


def reddit_feed(raw, label):
    """A subreddit's Atom feed (the way feed readers read Reddit) into the same posts as the JSON listing. The feed
    has no flairs, so a tag at the start of the title ('[Rumor] …') stands in for one."""
    root = ET.fromstring(raw)
    if not root.tag.endswith("feed"):
        raise ValueError("Reddit sent a page, not the feed")
    out = []
    for it in root.findall("atom:entry", NS):
        link_el = it.find("atom:link", NS)
        url = (link_el.get("href") if link_el is not None else "") or ""
        if "/comments/" not in url:
            continue
        cat = it.find("atom:category", NS)
        sub = (cat.get("term") if cat is not None else "") or (re.search(r"/r/([^/]+)/", url) or [None, ""])[1]
        if isinstance(label, dict) and sub.lower() not in label:
            continue
        title = html.unescape(it.findtext("atom:title", "", NS) or "").strip()
        body = it.findtext("atom:content", "", NS) or ""
        m = re.search(r"(?s)<!-- SC_OFF -->(.*?)<!-- SC_ON -->", body)
        text = _md(m.group(1)) if m else ""
        if text in ("[removed]", "[deleted]"):
            text = ""
        lm = re.search(r"<a href=\"([^\"]+)\">\[link\]</a>", body)
        link = html.unescape(lm.group(1)) if lm else ""
        domain = (urllib.parse.urlsplit(link).hostname or "").removeprefix("www.") if link else ""
        if "reddit.com" in domain:
            link, domain = "", ""
        pics = [link] if domain in ("i.redd.it", "i.imgur.com") and re.search(r"\.(jpe?g|png|gif|webp)$", link, re.I) else []
        th = it.find("media:thumbnail", NS)
        thumb = (th.get("url") if th is not None else None) or (pics[0] if pics else None) or _img_in(body)
        tag = _TITLE_TAG.match(title)
        flair = tag.group(1).strip() if tag and kind_of(tag.group(1)) != "other" else ""
        out.append({"title": title, "url": url.split("?")[0], "date": _date(it.findtext("atom:published", "", NS) or it.findtext("atom:updated", "", NS)),
                    "source": _lab(label, sub), "summary": _clean(text, 260), "thumb": thumb, "flair": flair, "kind": kind_of(flair),
                    "spoiler": False, "score": None, "comments": None, "text": text[:8000], "images": pics,
                    "link": link, "domain": domain})
    return out


# Reddit answers bursts with 403s (and 429s). Every read goes through one gate: one request at a time, two seconds
# apart, and the subreddits you follow are read together in one request (r/A+B+C). Each read tries every way in
# (your own app ID if set, the JSON listing, the Atom feed that feed readers use, then the app's own browser engine:
# the listing, the feed, and finally the subreddit page itself, read the way you see it), starting with the way
# that last worked. Only when every way was turned away does Reddit rest (15 minutes, longer each time it
# happens again, up to 2 hours), so one refusal never blanks the tab for the whole day.
REDDIT = None
_way = {"last": None}     # the way in that worked last time, tried first
_skip = {}                # way -> time: a way Reddit turned away isn't asked again until then
WHY = {"text": ""}        # what Reddit said last time every way failed, for the tab and Source status


def _reddit_gate():
    global REDDIT
    if REDDIT is None:
        import health
        REDDIT = health.Gate("Reddit", gap=2.0, rest=15 * 60, longest=2 * 3600)
    return REDDIT


def _refused(e):
    code = getattr(e, "code", None)
    return code in (403, 429) or bool(re.search(r"\bHTTP (?:Error )?(403|429)\b", str(e)))


def _short(e):
    code = getattr(e, "code", None)
    if code:
        return f"HTTP {code}"
    m = re.search(r"\bHTTP (?:Error )?(\d{3})\b", str(e))
    return f"HTTP {m.group(1)}" if m else (str(e)[:80] or e.__class__.__name__)


def page_posts(rows, label):
    """Posts read off a subreddit page in the app's browser (what you'd see on Reddit) into the usual post shape."""
    out = []
    for r in rows or []:
        if not isinstance(r, dict) or r.get("nsfw") or r.get("pinned"):
            continue
        link = (r.get("permalink") or "").split("?")[0]
        if "/comments/" not in link:
            continue
        url = link if link.startswith("http") else "https://www.reddit.com" + link
        sub = (r.get("sub") or "").removeprefix("r/") or (re.search(r"/r/([^/]+)/", url) or [None, ""])[1]
        if isinstance(label, dict) and sub.lower() not in label:
            continue
        href = r.get("href") or ""
        domain = (urllib.parse.urlsplit(href).hostname or "").removeprefix("www.") if href.startswith("http") else ""
        if "reddit.com" in domain:
            href, domain = "", ""
        pics = [href] if domain in ("i.redd.it", "i.imgur.com") else []
        text = (r.get("text") or "").strip()
        flair = html.unescape(r.get("flair") or "").strip()
        out.append({"title": html.unescape(r.get("title") or "").strip(), "url": url, "date": _date(r.get("date") or ""),
                    "source": _lab(label, sub), "summary": _clean(text, 260), "thumb": r.get("thumb") or (pics[0] if pics else None),
                    "flair": flair, "kind": kind_of(flair), "spoiler": bool(r.get("spoiler")), "score": None, "comments": None,
                    "text": text[:8000], "images": pics, "link": href, "domain": domain})
    return out


# Reads the posts off a Reddit page as it's shown: today's Reddit (shreddit-post elements) or old Reddit's layout
READ_REDDIT_JS = r"""(function () {
  var rows = [], q = function (el, sel) { return el.querySelector(sel); };
  document.querySelectorAll('shreddit-post').forEach(function (p) {
    var a = function (n) { return p.getAttribute(n) || ''; };
    var fl = q(p, 'shreddit-post-flair, flair-text, [slot="post-flair"]');
    var img = q(p, 'img[src*="preview.redd.it"], img[src*="i.redd.it"], img[src*="external-preview.redd.it"], img[src*="thumbs.redditmedia.com"]');
    var tb = q(p, '[slot="text-body"]');
    rows.push({title: a('post-title'), permalink: a('permalink'), href: a('content-href'), date: a('created-timestamp'),
      sub: a('subreddit-prefixed-name'), flair: fl ? fl.textContent.trim() : '', thumb: img ? img.src : '', text: tb ? tb.innerText : '',
      nsfw: p.hasAttribute('nsfw'), spoiler: p.hasAttribute('spoiler'), pinned: p.hasAttribute('stickied') || p.hasAttribute('pinned')});
  });
  if (!rows.length) document.querySelectorAll('#siteTable > .thing.link').forEach(function (t) {
    var ti = q(t, 'a.title'), tm = q(t, 'time'), fl = q(t, '.linkflairlabel'), th = q(t, 'a.thumbnail img');
    rows.push({title: ti ? ti.textContent : '', permalink: t.getAttribute('data-permalink') || '', href: t.getAttribute('data-url') || '',
      date: tm ? tm.getAttribute('datetime') : '', sub: t.getAttribute('data-subreddit-prefixed') || '', flair: fl ? fl.textContent.trim() : '',
      thumb: th ? th.src : '', nsfw: t.classList.contains('over18'), spoiler: t.classList.contains('spoiler'), pinned: t.classList.contains('stickied')});
  });
  return JSON.stringify({title: document.title, rows: rows});
})()"""

BROWSER_PAGE = {"fn": None}   # set by the app: opens a Reddit page in its browser engine and reads the posts on it


def _ways(sub):
    """(name, how) pairs; how() returns the raw answer and the parser to use on it. sub can be 'A+B+C'."""
    many = "+" in sub
    listing = f"https://www.reddit.com/r/{sub}/new.json?limit={100 if many else 50}&raw_json=1"
    feed = f"https://www.reddit.com/r/{sub}/new/.rss?limit={100 if many else 50}"

    def oauth():
        tok = _reddit_oauth()
        req = urllib.request.Request(f"https://oauth.reddit.com/r/{sub}/new?limit=50&raw_json=1",
                                     headers={"Authorization": f"Bearer {tok}", "User-Agent": REDDIT_UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.read(), "json"
    out = []
    if REDDIT_APP.get("id"):
        out.append(("app", oauth))
    out += [("json", lambda: (_get(listing, REDDIT_UA, accept="application/json"), "json")),
            ("rss", lambda: (_get(feed, REDDIT_UA, accept="application/atom+xml,application/xml;q=0.9"), "rss"))]
    if BROWSER_FETCH["fn"]:
        out += [("browser", lambda: (BROWSER_FETCH["fn"](listing), "json")),
                ("browser feed", lambda: (BROWSER_FETCH["fn"](feed), "rss"))]
    if BROWSER_PAGE["fn"]:
        out.append(("page", lambda: (BROWSER_PAGE["fn"](f"https://www.reddit.com/r/{sub}/new/"), "page")))
    return out


def reddit_unblock():
    """You opened Reddit yourself (and maybe signed in): every way in gets a fresh chance."""
    _skip.clear()
    _way["last"] = None
    WHY["text"] = ""
    if REDDIT is not None:
        with REDDIT.lock:
            REDDIT.until, REDDIT.strikes = 0, 0


def reddit_many(subs):
    """The newest posts of several subreddits in one request (r/A+B+C), each labelled with its own subreddit."""
    label = {s.lower(): "r/" + s for s in subs}
    return reddit("+".join(subs), label)


def reddit(sub, label):
    """A subreddit's newest posts (posts only, never comments), trying every way in until one works."""
    gate = _reddit_gate()
    gate.wait()   # raises Resting while Reddit rests
    ways = _ways(sub)
    ways.sort(key=lambda w: w[0] != _way["last"])
    errors, refused, asked = [], 0, 0
    now = time.time()
    ways = [w for w in ways if _skip.get(w[0], 0) <= now] or ways   # all turned away lately: time to ask them all again
    for name, how in ways:
        if asked:
            gate.wait()
        asked += 1
        try:
            raw, kind = how()
            if kind == "page":
                out = page_posts(raw, label)
                if not out:
                    raise IOError("the page showed no posts")
            else:
                raw = raw.encode() if isinstance(raw, str) else raw
                out = _reddit_posts(json.loads(raw), label) if kind == "json" else reddit_feed(raw, label)
        except Exception as e:
            errors.append(f"{name}: {_short(e)}")
            if _refused(e):
                refused += 1
                _skip[name] = time.time() + 2 * 3600   # leave this way alone for a while; the others still get asked
            continue
        _way["last"] = name
        _skip.pop(name, None)
        gate.ok()
        WHY["text"] = ""
        return out
    WHY["text"] = "; ".join(errors[-6:])
    if refused:
        gate.refused()
    raise IOError("Reddit turned Masterlog away (" + WHY["text"] + ")")


def steam_news_hub(appid, label):
    data = json.loads(_get(f"https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={appid}&count=15&maxlength=400&format=json"))
    out = []
    for it in (data.get("appnews") or {}).get("newsitems") or []:
        body = it.get("contents") or ""
        m = re.search(r"\{STEAM_CLAN_IMAGE\}(/[^\s\]\[\"'<>]+\.(?:png|jpe?g|gif|webp))", body, re.I)
        thumb = "https://clan.akamai.steamstatic.com/images" + m.group(1) if m else _img_in(body)
        out.append({"title": html.unescape(it.get("title", "")), "url": it.get("url"), "date": int(it.get("date") or 0),
                    "source": label, "summary": _clean(re.sub(r"\[/?[a-z0-9*]+[^\]]*\]", " ", body)), "thumb": thumb})
    return out


class Feeds:
    def __init__(self):
        self.cache = {}     # source label -> (time, items, error)
        self.lock = threading.Lock()
        self.pool = cf.ThreadPoolExecutor(max_workers=6)

    def _load(self, kind, arg, label):
        hit = self.cache.get(label)
        if hit and time.time() - hit[0] < FRESH:
            return hit
        try:
            if kind == "reddit":
                items = reddit(arg, label)
            elif kind == "steam":
                items = steam_news_hub(arg, label)
            else:
                items, err = None, None
                for url in arg:
                    try:
                        items = parse_feed(_get(url), label)
                        break
                    except Exception as e:
                        err = e
                if items is None:
                    raise err or IOError("no feed")
            entry = (time.time(), items, None)
        except Exception as e:
            old = hit[1] if hit else []
            reason = "blocked" if kind == "reddit" else e.__class__.__name__
            entry = (time.time() - FRESH + 120, old, f"{label}: {reason}")  # try again in two minutes
        with self.lock:
            self.cache[label] = entry
        return entry

    @staticmethod
    def _many_key(sources):
        return "reddit:" + "+".join(sorted(s[1].lower() for s in sources))

    def _load_all(self, sources):
        # Reddit turns away bursts, so the subreddits are read together, in one request (r/A+B+C)
        if len(sources) == 1:
            return [self._load(*sources[0])]
        key = self._many_key(sources)
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < FRESH:
            return [hit]
        try:
            entry = (time.time(), reddit("+".join(s[1] for s in sources), {s[1].lower(): s[2] for s in sources}), None)
        except Exception:
            entry = (time.time() - FRESH + 120, hit[1] if hit else [], [f"{s[2]}: blocked" for s in sources])
        with self.lock:
            self.cache[key] = entry
        return [entry]

    def offer(self, sources, items):
        """Posts read some other way (the Reddit window you opened) stand in for the next read."""
        if items:
            with self.lock:
                self.cache[self._many_key(sources) if len(sources) > 1 else sources[0][2]] = (time.time(), items, None)

    def section(self, name, limit=120, sources=None):
        sources = sources if sources is not None else (SECTIONS.get(name) or [])
        slow = [s for s in sources if s[0] == "reddit"]
        futures = [self.pool.submit(self._load, *s) for s in sources if s[0] != "reddit"]
        if slow:
            futures.append(self.pool.submit(self._load_all, slow))
        items, errors = [], []
        for f in futures:
            got_all = f.result()
            for _, got, err in (got_all if isinstance(got_all, list) else [got_all]):
                items += got
                if err:
                    errors += err if isinstance(err, list) else [err]
        seen, out = set(), []
        for i in sorted(items, key=lambda x: -(x.get("date") or 0)):
            if i.get("kind") == "gone":
                continue
            k = (i.get("url") or i.get("title", "")).split("?")[0]
            if k in seen:
                continue
            seen.add(k)
            out.append(i)
        res = {"items": out[:limit], "errors": errors, "sources": [s[2] for s in sources]}
        if slow and any(e.endswith(" blocked") for e in errors):
            res["why"] = WHY["text"]
            res["retry"] = int(REDDIT.until) if REDDIT is not None and REDDIT.resting() else 0
        return res
