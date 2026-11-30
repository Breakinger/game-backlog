"""The News catalog: breaking news from the gaming press, leaks and rumours from the subreddits you follow, and
updates for your own games. Reads public RSS feeds and Reddit's public listings; nothing is posted or logged in."""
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


BROWSER_FETCH = {"fn": None}   # set by the app: reads a Reddit page through its own browser engine
_plain_blocked = {"until": 0}    # once plain requests are turned away, go straight to the browser for a while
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


def _reddit_posts(data, label):
    out = []
    for c in (data.get("data") or {}).get("children") or []:
        p = c.get("data") or {}
        if p.get("over_18") or p.get("stickied") or p.get("removed_by_category"):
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
                    "date": int(p.get("created_utc") or 0), "source": label, "summary": _clean(text, 260),
                    "thumb": thumb or (pics[0] if pics else None), "flair": flair, "kind": kind_of(flair), "spoiler": bool(p.get("spoiler")),
                    "score": p.get("score"), "comments": p.get("num_comments"),
                    "text": text[:8000], "images": pics,
                    "link": link if link and "reddit.com" not in domain and not domain.startswith("self.") else "",
                    "domain": domain if domain and not domain.startswith("self.") else ""})
    return out


# Reddit answers bursts with 403s (and 429s), and then refuses the app's browser window too. Every subreddit read
# goes through one gate: one request at a time, two seconds apart, and after a refusal all of Reddit rests
# (15 minutes, longer each time it happens again, up to 6 hours) instead of each subreddit trying every way in.
REDDIT = None


def _reddit_gate():
    global REDDIT
    if REDDIT is None:
        import health
        REDDIT = health.Gate("Reddit", gap=2.0, rest=15 * 60)
    return REDDIT


def _refused(e):
    code = getattr(e, "code", None)
    return code in (403, 429) or bool(re.search(r"\bHTTP (?:Error )?(403|429)\b", str(e)))


def reddit(sub, label):
    """A subreddit's newest posts. Reddit blocks a lot of apps, so this tries, in order: your own Reddit app ID
    (if set), Reddit's public JSON, its RSS feed, then the app's own browser engine. Plain requests that were turned
    away aren't tried again for six hours."""
    gate = _reddit_gate()
    errors = []
    tok = None
    try:
        tok = _reddit_oauth()
    except Exception as e:
        errors.append(f"app: {e}")
    if tok:
        gate.wait()
        try:
            req = urllib.request.Request(f"https://oauth.reddit.com/r/{sub}/new?limit=50&raw_json=1",
                                         headers={"Authorization": f"Bearer {tok}", "User-Agent": REDDIT_UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                out = _reddit_posts(json.load(r), label)
            gate.ok()
            return out
        except Exception as e:
            errors.append(f"oauth: {e}")
            if _refused(e) and not BROWSER_FETCH["fn"]:
                gate.refused()
                raise IOError("Reddit refused (" + "; ".join(errors[-2:]) + ")")
    if time.time() > _plain_blocked["until"]:
        tries = [("json", f"https://www.reddit.com/r/{sub}/new.json?limit=50&raw_json=1", "application/json"),
                 ("rss", f"https://old.reddit.com/r/{sub}/new/.rss", "application/atom+xml,application/xml")]
        for kind, url, accept in tries:
            gate.wait()
            try:
                raw = _get(url, REDDIT_UA, accept=accept)
                if kind == "json":
                    out = _reddit_posts(json.loads(raw), label)
                else:
                    out = parse_feed(raw, label)
                    for i in out:
                        i["summary"] = ""
                gate.ok()
                return out
            except Exception as e:
                errors.append(f"{kind}: {e}")
                if _refused(e):
                    break   # turned away: the other plain way won't fare better
        _plain_blocked["until"] = time.time() + 6 * 3600
    # the app's own browser engine: Reddit serves it like any visitor
    if BROWSER_FETCH["fn"]:
        gate.wait()
        try:
            out = _reddit_posts(json.loads(BROWSER_FETCH["fn"](f"https://www.reddit.com/r/{sub}/new.json?limit=50&raw_json=1")), label)
            gate.ok()
            return out
        except Exception as e:
            errors.append(f"browser: {e}")
            if _refused(e):
                gate.refused()
    elif errors and _refused(IOError(errors[-1])):
        gate.refused()
    raise IOError("Reddit refused every way in (" + "; ".join(errors[-2:]) + ")")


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

    def _load_all(self, sources):
        # Reddit turns away bursts, so subreddits are read one after another, never side by side
        return [self._load(*s) for s in sources]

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
                    errors.append(err)
        seen, out = set(), []
        for i in sorted(items, key=lambda x: -(x.get("date") or 0)):
            if i.get("kind") == "gone":
                continue
            k = (i.get("url") or i.get("title", "")).split("?")[0]
            if k in seen:
                continue
            seen.add(k)
            out.append(i)
        return {"items": out[:limit], "errors": errors, "sources": [s[2] for s in sources]}
