"""Big gaming events on Home, like Steam's banner: showcases (State of Play, Nintendo Direct, Xbox Games Showcase,
PC Gaming Show, Summer Game Fest, Future Games Show, gamescom Opening Night Live), The Game Awards, TennoCon and
the big sales (Steam's seasonal sales, Next Fest, Scream Fest, other stores' holiday sales).

Where the dates come from:
- Steam's sales and Next Fest: Valve's own published schedule (the Steamworks page), read once a day.
- Dates confirmed when this list was written (The Game Awards 2026 on 10 December, the Steam Winter Sale...).
- Showcases, which are usually announced only a few days ahead: announcement headlines in official and press feeds
  (PlayStation Blog, Xbox Wire, Gematsu, Nintendo Life, VGC and the News tab's sources), read for the event's name
  and a date ('State of Play returns tomorrow at 2pm PT'). A sighting is remembered, so it stays after the
  article scrolls off the feed. Only events from a few days before they start until just after they end are shown.

Every event links to its official streams and site, and sales to their store. Its banner shows the event's own
promotional art, loaded live from the official page or the announcement (like game covers are), never stored in
the app itself."""
import html
import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
DAY = 86400
SOON = 3 * DAY          # most events appear three days before they start

YT = "https://www.youtube.com/@{}/streams"
YT_CHANNEL = "https://www.youtube.com/@{}"
TW = "https://www.twitch.tv/{}"
SERIES = {
    "tga": {"name": "The Game Awards", "kind": "Awards show", "theme": "tga", "hours": 3.5, "lead": 21 * DAY,
            "match": r"\bthe game awards\b(?! (?:20\d\d )?(?:nominee|winner|vote|predict))",
            "watch": [("YouTube", YT.format("thegameawards")), ("Twitch", TW.format("thegameawards"))],
            "links": [("Official site", "https://thegameawards.com"), ("All nominees", "https://thegameawards.com/nominees")],
            # thegameawards.com sits behind a Cloudflare check that turns apps away (403); the show's own YouTube
            # channel banner is the same official key art, with this year's date on it
            "art": [YT_CHANNEL.format("thegameawards")]},
    "sop": {"name": "State of Play", "kind": "PlayStation showcase", "theme": "ps", "hours": 1, "match": r"\bstate of play\b",
            "watch": [("YouTube", YT.format("PlayStation")), ("Twitch", TW.format("playstation"))],
            "links": [("PlayStation Blog", "https://blog.playstation.com/")]},
    "direct": {"name": "Nintendo Direct", "kind": "Nintendo showcase", "theme": "nintendo", "hours": 1,
               "match": r"\bnintendo direct\b|\bdirect partner showcase\b",
               "watch": [("YouTube", YT.format("NintendoAmerica")), ("Twitch", TW.format("nintendo"))],
               "links": [("Nintendo Direct", "https://www.nintendo.com/us/nintendo-direct/")]},
    "xbox": {"name": "Xbox Games Showcase", "kind": "Xbox showcase", "theme": "xbox", "hours": 2,
             "match": r"\bxbox games showcase\b|\bxbox partner preview\b",
             "watch": [("YouTube", YT.format("Xbox")), ("Twitch", TW.format("xbox"))],
             "links": [("Xbox Wire", "https://news.xbox.com/")]},
    "xbox_dd": {"name": "Xbox Developer Direct", "kind": "Xbox showcase", "theme": "xbox", "hours": 1.5,
                "match": r"\b(?:xbox )?developer direct\b",
                "watch": [("YouTube", YT.format("Xbox")), ("Twitch", TW.format("xbox"))],
                "links": [("Xbox Wire", "https://news.xbox.com/")]},
    "pcgs": {"name": "PC Gaming Show", "kind": "Showcase", "theme": "pc", "hours": 2, "match": r"\bpc gaming show\b",
             "watch": [("YouTube", YT.format("PCGamer")), ("Twitch", TW.format("pcgamer"))],
             "links": [("Official site", "https://www.pcgamingshow.com/")]},
    "sgf": {"name": "Summer Game Fest", "kind": "Showcase", "theme": "sgf", "hours": 2, "match": r"\bsummer game fest\b",
            "watch": [("YouTube", YT.format("SummerGameFest")), ("Twitch", TW.format("summergamefest"))],
            "links": [("Official site", "https://www.summergamefest.com/")]},
    "fgs": {"name": "Future Games Show", "kind": "Showcase", "theme": "fgs", "hours": 1.5, "match": r"\bfuture games show\b",
            "watch": [("YouTube", YT.format("GamesRadar")), ("Twitch", TW.format("gamesradar"))],
            "links": [("Official site", "https://www.futuregamesshow.com/")]},
    "onl": {"name": "gamescom Opening Night Live", "kind": "Showcase", "theme": "gamescom", "hours": 2,
            "match": r"\bopening night live\b|\bgamescom onl\b",
            "watch": [("YouTube", YT.format("gamescom")), ("Twitch", TW.format("gamescom"))],
            "links": [("gamescom", "https://www.gamescom.global/")]},
    "tennocon": {"name": "TennoCon", "kind": "Warframe convention", "theme": "tenno", "hours": 8, "match": r"\btennocon\b",
                 "watch": [("YouTube", YT.format("PlayWarframe")), ("Twitch", TW.format("warframe"))],
                 "links": [("TennoCon", "https://www.warframe.com/tennocon")]},
    "steam_spot": {"name": "Steam sale", "kind": "Steam sale", "theme": "steam", "sale": True, "store": "steam",
                   "links": [("Open the Steam store", "https://store.steampowered.com/")]},
    "steam_sale": {"name": "Steam Sale", "kind": "Sale", "theme": "steam", "sale": True, "store": "steam",
                   "links": [("Open the Steam store", "https://store.steampowered.com/")]},
    "next_fest": {"name": "Steam Next Fest", "kind": "Demo festival", "theme": "nextfest", "sale": True,
                  "links": [("Next Fest on Steam", "https://store.steampowered.com/sale/nextfest")]},
    "scream": {"name": "Steam Scream Fest", "kind": "Halloween sale", "theme": "halloween", "sale": True, "store": "steam",
               "links": [("Open the Steam store", "https://store.steampowered.com/")]},
    "steam_awards": {"name": "The Steam Awards", "kind": "Community awards", "theme": "steam", "sale": False,
                     "links": [("Nominate and vote", "https://store.steampowered.com/steamawards")]},
    "ps_sale": {"name": "PlayStation Store sale", "kind": "Sale", "theme": "ps", "sale": True, "store": "ps",
                "match": r"\b(days of play|playstation store (?:holiday|black friday|winter|spring|summer|halloween|christmas) sale)\b",
                "links": [("PlayStation Store deals", "https://store.playstation.com/en-us/pages/deals")]},
    "xbox_sale": {"name": "Xbox Store sale", "kind": "Sale", "theme": "xbox", "sale": True, "store": "xbox",
                  "match": r"\bxbox (?:ultimate game|black friday|holiday|countdown|spring|summer|winter|halloween) sale\b|\bultimate game sale\b",
                  "links": [("Xbox sales and specials", "https://www.xbox.com/en-US/promotions/sales/sales-and-specials")]},
    "epic_sale": {"name": "Epic Games Store sale", "kind": "Sale", "theme": "epic", "sale": True, "store": "epic",
                  "match": r"\bepic (?:games store )?(?:mega|holiday|spring|summer|black friday) sale\b",
                  "links": [("Epic Games Store", "https://store.epicgames.com/en-US/free-games")]},
    "nintendo_sale": {"name": "Nintendo eShop sale", "kind": "Sale", "theme": "nintendo", "sale": True, "store": "nintendo",
                      "match": r"\b(?:nintendo )?eshop (?:[a-z0-9' ]{0,30})?sale\b|\bnintendo (?:switch )?(?:holiday|black friday|cyber|winter|spring|summer|year-end|mar10|anniversary) (?:sale|deals)\b",
                      "links": [("Nintendo sales", "https://www.nintendo.com/us/store/sales-and-deals/")]},
    "fanatical_sale": {"name": "Fanatical sale", "kind": "Sale", "theme": "pc", "sale": True, "store": "fanatical",
                       "match": r"\bfanatical(?:'s)? [a-z0-9' ]{0,30}sale\b",
                       "links": [("Fanatical", "https://www.fanatical.com/en/on-sale")]},
    "humble_sale": {"name": "Humble Store sale", "kind": "Sale", "theme": "pc", "sale": True, "store": "humble",
                    "match": r"\bhumble (?:store |bundle )?[a-z0-9' ]{0,30}sale\b",
                    "links": [("Humble Store", "https://www.humblebundle.com/store/search?sort=bestselling&filter=onsale")]},
    "gmg_sale": {"name": "Green Man Gaming sale", "kind": "Sale", "theme": "pc", "sale": True, "store": "gmg",
                 "match": r"\b(?:green man gaming|gmg)(?:'s)? [a-z0-9' ]{0,30}sale\b",
                 "links": [("Green Man Gaming", "https://www.greenmangaming.com/hot-deals/")]},
}
SALE_DAYS = 7           # a sale announced without an end date is shown for a week
CUSTOM = {}             # events you added in Settings → Events, as series ("c:<id>")


GAME_EVENT_WORDS = r"(?:showcase|livestream|live stream|direct|convention|fest|reveal|premiere|presentation|stream|summit|anniversary stream|devstream|dev stream)"


def game_series(names):
    """Big official events for your favourite and top-ranked games: a headline that names the game with a
    showcase, livestream, Direct, convention or reveal ('Warframe TennoCon', 'Destiny 2 Showcase')."""
    out = {}
    for n in names if isinstance(names, list) else []:
        n = str(n or "").strip()
        if len(n) < 3 or len(n) > 80:
            continue
        base = re.sub(r"\s*[:(\[].*$", "", n).strip() or n          # 'Warframe: 1999' → 'Warframe'
        nm = re.escape(base)
        key = "g:" + re.sub(r"\W+", "-", base.lower()).strip("-")[:40]
        out[key] = {"name": f"{base} event", "kind": f"{base} event", "theme": "custom", "hours": 2, "lead": 5 * DAY, "game": base,
                    "match": rf"\b{nm}\b.{{0,40}}\b{GAME_EVENT_WORDS}\b|\b{GAME_EVENT_WORDS}\b.{{0,20}}\b{nm}\b"}
    return out


def ser(key):
    return SERIES.get(key) or CUSTOM.get(key) or {}


def custom_series(entries):
    """Your own events (Settings → Events) as series: matched in the news by the words you gave, read from the
    source you gave, or on the date you typed."""
    out = {}
    for c in entries if isinstance(entries, list) else []:
        if not isinstance(c, dict):
            continue
        cid, name = str(c.get("id") or "")[:40], str(c.get("name") or "").strip()[:80]
        if not cid or not name:
            continue
        words = [w.strip() for w in str(c.get("words") or name).split(",") if len(w.strip()) >= 3][:6]
        link = c.get("link") if isinstance(c.get("link"), str) and c["link"].startswith(("https://", "http://")) else None
        try:
            hours = min(max(float(c.get("hours") or 2), 0.25), 24 * 14)
        except (TypeError, ValueError):
            hours = 2
        out["c:" + cid] = {"name": name, "kind": "Your event", "theme": "custom", "hours": hours, "lead": 7 * DAY, "custom": True,
                           "match": "|".join(r"\b" + re.escape(w) + r"\b" for w in words) or None,
                           "links": [("Open", link)] if link else [], "source": c.get("source") or "",
                           "start": c.get("start") if isinstance(c.get("start"), (int, float)) else None}
    return out
SEASON_THEME = {"winter": "winter", "spring": "spring", "summer": "summer", "autumn": "autumn"}

# Dates confirmed when this was written (times as announced; Steam sales start and end at 10am Pacific)
KNOWN = [
    {"series": "steam_awards", "title": "The Steam Awards: nominations", "start": "2026-11-26T00:00:00Z", "end": "2026-11-30T18:00:00Z",
     "note": "Nominate your favourite games of the year in each category."},
    {"series": "tga", "title": "The Game Awards 2026", "start": "2026-12-11T01:00:00Z", "end": "2026-12-11T04:30:00Z",
     "note": "Live from the Peacock Theater in Los Angeles: the year's awards and world premieres."},
    {"series": "steam_sale", "title": "Steam Winter Sale", "season": "winter", "start": "2026-12-17T18:00:00Z", "end": "2027-01-04T18:00:00Z"},
    {"series": "next_fest", "title": "Steam Next Fest: February", "start": "2027-02-22T18:00:00Z", "end": "2027-03-01T18:00:00Z"},
    {"series": "steam_sale", "title": "Steam Spring Sale", "season": "spring", "start": "2027-03-18T17:00:00Z", "end": "2027-03-25T17:00:00Z"},
    {"series": "next_fest", "title": "Steam Next Fest: June", "start": "2027-06-14T17:00:00Z", "end": "2027-06-21T17:00:00Z"},
    {"series": "steam_sale", "title": "Steam Summer Sale", "season": "summer", "start": "2027-06-24T17:00:00Z", "end": "2027-07-08T17:00:00Z"},
]

NEWS_FEEDS = [
    ("PlayStation Blog", "https://blog.playstation.com/feed/"),
    ("Xbox Wire", "https://news.xbox.com/en-us/feed/"),
    ("Gematsu", "https://www.gematsu.com/feed"),
    ("Nintendo Life", "https://www.nintendolife.com/feeds/latest"),
    ("VGC", "https://www.videogameschronicle.com/feed/"),
]
STEAM_SCHEDULE = "https://partner.steamgames.com/doc/marketing/upcoming_events"

MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTH_RX = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


# ---------------- time zones (without a time zone database: Windows Python doesn't ship one) ----------------

def _nth_sunday(year, month, n):
    d = datetime(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_sunday(year, month):
    d = datetime(year, month + 1, 1) - timedelta(days=1) if month < 12 else datetime(year, 12, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def _us_dst(dt):
    return _nth_sunday(dt.year, 3, 2) <= dt.replace(tzinfo=None) < _nth_sunday(dt.year, 11, 1)


def _eu_dst(dt):
    return _last_sunday(dt.year, 3) <= dt.replace(tzinfo=None) < _last_sunday(dt.year, 10)


def _offset(zone, local):
    z = zone.upper().replace(".", "")
    if z in ("PT", "PST", "PDT", "PACIFIC"):
        return -7 if _us_dst(local) else -8
    if z in ("ET", "EST", "EDT", "EASTERN"):
        return -4 if _us_dst(local) else -5
    if z in ("BST", "UK"):
        return 1 if _eu_dst(local) else 0
    if z in ("CET", "CEST"):
        return 2 if _eu_dst(local) else 1
    if z in ("GMT", "UTC"):
        return 0
    if z == "JST":
        return 9
    return None


# ---------------- reading a date out of an announcement ----------------

def extract_when(text, published):
    """(start as a Unix time, has a time of day) for the first date in text, read relative to when it was
    published: 'tomorrow', 'this Thursday', 'June 4', '4 June', with '2pm PT' / '22:00 CET' when given."""
    t = " " + (text or "").lower() + " "
    pub = datetime.fromtimestamp(published, timezone.utc)
    day = None
    m = re.search(MONTH_RX + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!:)", t) or None
    m2 = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + MONTH_RX + r"\b", t)
    if m:
        day = (MONTHS[m.group(1)[:3]], int(m.group(2)))
    elif m2:
        day = (MONTHS[m2.group(2)[:3]], int(m2.group(1)))
    date = None
    if day:
        mon, d = day
        try:
            date = datetime(pub.year, mon, d)
            if date < pub.replace(tzinfo=None) - timedelta(days=60):
                date = datetime(pub.year + 1, mon, d)
        except ValueError:
            date = None
    elif re.search(r"\b(today|tonight|later today)\b", t):
        date = datetime(pub.year, pub.month, pub.day)
    elif re.search(r"\btomorrow\b", t):
        date = datetime(pub.year, pub.month, pub.day) + timedelta(days=1)
    else:
        w = re.search(r"\b(?:this|next|on|for|airs|returns|streams)\s+(" + "|".join(WEEKDAYS) + r")\b", t) \
            or re.search(r"\b(" + "|".join(WEEKDAYS) + r")\b(?=[^.]{0,20}\b\d{1,2}(?::\d{2})?\s*(?:a\.?m|p\.?m))", t)
        if w:
            target = WEEKDAYS.index(w.group(1))
            ahead = (target - pub.weekday()) % 7 or 7
            date = datetime(pub.year, pub.month, pub.day) + timedelta(days=ahead)
    if date is None:
        return None, False
    tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\s*(pt|pst|pdt|et|est|edt|bst|gmt|utc|cet|cest|jst)\b", t) \
        or re.search(r"\b(\d{1,2}):(\d{2})\s*()(pt|pst|pdt|et|est|edt|bst|gmt|utc|cet|cest|jst)\b", t)
    if tm:
        h, mi = int(tm.group(1)), int(tm.group(2) or 0)
        ap = (tm.group(3) or "").replace(".", "")
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        local = date.replace(hour=h, minute=mi)
        off = _offset(tm.group(4), local)
        if off is not None and 0 <= h < 24:
            return int((local - timedelta(hours=off)).replace(tzinfo=timezone.utc).timestamp()), True
    # a date with no time: count it from 9am Pacific, when most showcases are in the afternoon in Europe
    local = date.replace(hour=9)
    return int((local - timedelta(hours=_offset("PT", local))).replace(tzinfo=timezone.utc).timestamp()), False


def og_image(page, base):
    """The picture a page shares for itself (og:image / twitter:image): an event site's key art."""
    for rx in (r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)',
               r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
               r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)'):
        m = re.search(rx, page or "", re.I)
        if m:
            url = html.unescape(m.group(1)).strip()
            if url.startswith("//"):
                url = "https:" + url
            elif url.startswith("/"):
                from urllib.parse import urljoin
                url = urljoin(base, url)
            if url.startswith("https://"):
                return url
    return None


def youtube_banner(page):
    """A YouTube channel's banner (the widest copy): channels refresh it for each show with that year's key art."""
    m = re.search(r'"banner":\{"imageBannerViewModel":\{"image":\{"sources":\[(.*?)\]', page or "")
    block = m.group(1) if m else ""
    best, width = None, 0
    for u, w in re.findall(r'"url":"(https://yt3\.googleusercontent\.com/[^"]+)","width":(\d+)', block):
        if int(w) > width:
            best, width = u.replace("\\u0026", "&"), int(w)
    return best


def art_pages(e):
    """Where an event's official art is looked up, best first: its announcement, then the official pages."""
    s = ser(e.get("series"))
    return [u for u in [e.get("url")] + (s.get("art") or [u for _, u in (s.get("links") or [])][:1]) if u]


def _iso(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


# ---------------- Steam's published schedule ----------------

def _plain(page):
    page = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    page = re.sub(r"</(tr|p|div|h\d|li|br)>|<br\s*/?>", "\n", page, flags=re.I)
    page = re.sub(r"</t[dh]>", " | ", page, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", page))


def parse_steam_schedule(page):
    """Seasonal sales, Next Fests and Scream Fest from Valve's 'Upcoming Steam sales and events' page."""
    text = _plain(page)
    out = []
    pt = lambda y, mon, d, h=10: int((datetime(y, mon, d, h) - timedelta(hours=_offset("PT", datetime(y, mon, d, h)))).replace(tzinfo=timezone.utc).timestamp())
    for m in re.finditer(r"(Spring|Summer|Autumn|Fall|Winter) Sale (\d{4})\s*\|?\s*([A-Z][a-z]+) (\d{1,2}), (\d{4})\s*[-–]\s*([A-Z][a-z]+) (\d{1,2}), (\d{4})", text):
        season = m.group(1).lower().replace("fall", "autumn")
        s = pt(int(m.group(5)), MONTHS[m.group(3)[:3].lower()], int(m.group(4)))
        e = pt(int(m.group(8)), MONTHS[m.group(6)[:3].lower()], int(m.group(7)))
        out.append({"series": "steam_sale", "title": f"Steam {m.group(1).replace('Fall', 'Autumn')} Sale", "season": season, "start": s, "end": e, "source": "Steam"})
    for m in re.finditer(r"Next Fest\s*\|?\s*([A-Z][a-z]+) (\d{1,2})\s*[-–]\s*(?:([A-Z][a-z]+) )?(\d{1,2}), (\d{4})", text):
        y = int(m.group(5))
        m1, m2 = MONTHS[m.group(1)[:3].lower()], MONTHS[(m.group(3) or m.group(1))[:3].lower()]
        y1 = y - 1 if m1 > m2 else y
        out.append({"series": "next_fest", "title": f"Steam Next Fest: {m.group(1)}", "start": pt(y1, m1, int(m.group(2))),
                    "end": pt(y, m2, int(m.group(4))), "source": "Steam"})
    # themed fests sit under '2026 Fests'-style headings; only Scream Fest (Halloween) is shown
    year = None
    for line in text.split("\n"):
        h = re.search(r"\b(20\d\d) Fests\b", line)
        if h:
            year = int(h.group(1))
        if year and re.search(r"scream", line, re.I):
            ds = re.findall(r"\b([A-Z][a-z]{2})[a-z]* (\d{1,2})\b", line)
            if len(ds) >= 2:
                (a, b), (c, d) = ds[0], ds[1]
                if a.lower() in MONTHS and c.lower() in MONTHS:
                    y2 = year + (1 if MONTHS[c.lower()] < MONTHS[a.lower()] else 0)
                    out.append({"series": "scream", "title": "Steam Scream Fest", "start": pt(year, MONTHS[a.lower()], int(b)),
                                "end": pt(y2, MONTHS[c.lower()], int(d)), "source": "Steam"})
    return out


# ---------------- announcements in the news ----------------

LIVE_RX = r"\b(is live|now live|is on now|is now on|has begun|has started|kicks off|is here|starts today|begins today|now on|live now)\b"
END_RX = r"\b(?:until|through|thru|ends(?: on)?|ending|runs to|runs until|lasts until)\s+([^.;]{3,40})"


def _sale_name(rx, title, fallback):
    m = re.search(rx, title, re.I)
    if not m:
        return fallback
    words = m.group(0).strip().split()
    if len(words) < 2 or len(words) > 7:
        return fallback
    return " ".join(w if any(c.isupper() for c in w[1:]) or w.isupper() else w[:1].upper() + w[1:] for w in words)


def _event_name(s, title):
    """A game's own event is named the way the headline names it ('TennoCon 2027', 'Destiny 2 Showcase')."""
    if not s.get("game"):
        return s["name"]
    m = re.search(r"\b" + re.escape(s["game"]) + r"\b[^,.:;!?|–—-]{0,40}?\b" + GAME_EVENT_WORDS + r"\b", title, re.I)
    return m.group(0).strip()[:70] if m else s["name"]


def sightings(items, series=None):
    """Events spotted in news items: [{series, title, start, timed, url, source}] (sales may carry an end)."""
    out = []
    series = series if series is not None else {**SERIES, **CUSTOM}
    for it in items:
        title = it.get("title") or ""
        text = f"{title}. {it.get('summary') or ''}"
        published = int(it.get("date") or 0)
        if not published:
            continue
        for key, s in series.items():
            rx = s.get("match")
            if not rx or not re.search(rx, title, re.I):
                continue
            # an announcement says when ('announced', 'set for', 'returns', 'airs', 'tomorrow'); a recap doesn't
            if re.search(r"\b(everything announced|recap|biggest announcements|all the announcements|every announcement|round-?up|review)\b", title, re.I):
                continue
            # read the date from the sentence that names the event
            sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if re.search(rx, x, re.I)] or [title]
            end = None
            if s.get("sale"):
                # 'until December 15' is when a sale ends, not when it starts
                for x in (sentences + re.split(r"(?<=[.!?])\s+", text))[:8]:
                    em = re.search(END_RX, x, re.I)
                    if em:
                        end = extract_when(em.group(1), published)[0]
                        if end:
                            break
                sentences = [re.sub(END_RX, " ", x, flags=re.I) for x in sentences]
            found = [extract_when(x, published) for x in sentences[:4]]
            found = [f for f in found if f[0]]
            # prefer a sentence that gives the time of day, as long as it's the same day
            start, timed = (found[0] if found else (None, False))
            for f in found:
                if f[1] and start and abs(f[0] - start) < DAY:
                    start, timed = f
                    break
            if s.get("sale") and (not start or re.search(LIVE_RX, text, re.I)) and re.search(LIVE_RX + "|" + END_RX, text, re.I):
                start, timed = (start if start and start <= published else published), False
            if not start or not (published - DAY <= start <= published + 120 * DAY):
                continue
            name = _sale_name(rx, title, s["name"]) if s.get("sale") else _event_name(s, title)
            hit = {"series": key, "title": name, "start": start, "timed": timed,
                   "url": it.get("url"), "source": it.get("source"), "headline": title, "thumb": it.get("thumb")}
            if end and end > start:
                hit["end"] = end + 15 * 3600     # the end of that day, more or less, wherever you are
            out.append(hit)
    return out


def parse_steam_sale_page(page, url):
    """A Steam sale page's own event data: its name, start and end, and the games in it."""
    m = re.search(r'data-partnereventstore="([^"]*)"', page)
    if not m:
        return None
    try:
        ev = json.loads(html.unescape(m.group(1)))[0]
        data = json.loads(ev.get("jsondata") or "{}")
    except (ValueError, IndexError, TypeError):
        return None
    start, end = ev.get("rtime32_start_time"), ev.get("rtime32_end_time")
    name = re.sub(r"\s+20\d\d$", "", (ev.get("event_name") or "").strip())
    if not (name and isinstance(start, int) and isinstance(end, int) and end > start):
        return None
    appids = []
    for sec in data.get("sale_sections") or []:
        for c in sec.get("capsules") or []:
            if c.get("type") in ("game", "dlc") and isinstance(c.get("id"), int):
                appids.append(c["id"])
    return {"series": "steam_spot", "title": name, "start": start, "end": end, "url": url, "source": "Steam",
            "appids": list(dict.fromkeys(appids))[:400], "art": og_image(page, url)}


# ---------------- the summer showcase season ----------------

SGF_EVENTS = "https://www.summergamefest.com/events"
SGF_BASE = "https://www.summergamefest.com"
SEASON_END = (7, 20)     # without a TennoCon date, the summer season winds down around 20 July


def parse_sgf_list(page):
    """Summer Game Fest's own schedule page: every showcase in this year's season, with its art."""
    out = []
    for block in re.split(r'role="listitem"', page)[1:]:
        h = re.search(r'href="(/events/[^"#?]+)"', block)
        t = re.search(r'class="event-name-title"[^>]*>([^<]+)<', block)
        if not h or not t:
            continue
        d = re.search(r'class="event-desc-text"[^>]*>([^<]*)<', block)
        img = re.search(r'<img[^>]+src="(https://[^"]+)"[^>]*class="[^"]*cms-thumbnail', block) or re.search(r'<img[^>]+src="(https://cdn[^"]+)"', block)
        kind = re.search(r"(Flagship Event|Partner Showcase|Community Spotlight)", block)
        out.append({"slug": h.group(1), "title": html.unescape(t.group(1)).strip(), "note": html.unescape(d.group(1)).strip() if d else "",
                    "art": html.unescape(img.group(1)) if img else None, "kind": kind.group(1) if kind else "Showcase"})
    return list({e["slug"]: e for e in out}.values())


def parse_sgf_when(page, now):
    """'June 6 · 9:00 am PT' from a showcase's page, as a Unix time (this year's season, or next year's)."""
    text = "\n".join(l.strip() for l in _plain(page).split("\n") if l.strip())
    m = re.search(MONTH_RX + r"\s+(\d{1,2})\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s+(PT|ET|CEST|BST)\b", text, re.I)
    if not m:
        return None
    mon, day, h, mi, ap, zone = MONTHS[m.group(1)[:3].lower()], int(m.group(2)), int(m.group(3)), int(m.group(4) or 0), m.group(5).lower(), m.group(6).upper()
    h = h % 12 + (12 if ap == "pm" else 0)
    year = datetime.fromtimestamp(now, timezone.utc).year
    try:
        local = datetime(year, mon, day, h, mi)
    except ValueError:
        return None
    if local < datetime.fromtimestamp(now, timezone.utc).replace(tzinfo=None) - timedelta(days=240):
        local = local.replace(year=year + 1)
    off = _offset(zone, local)
    return int((local - timedelta(hours=off)).replace(tzinfo=timezone.utc).timestamp()) if off is not None else None


def sgf_schedule(get, now, old=None):
    """This year's summer showcases with their times (each page read once; the list again every refresh)."""
    known = {e["slug"]: e for e in old or []}
    out = []
    for e in parse_sgf_list(get(SGF_EVENTS))[:40]:
        hit = known.get(e["slug"])
        fresh = hit and hit.get("start") and now - hit.get("t", 0) < 2 * DAY      # each page is read again every two days
        start, t = (hit["start"], hit["t"]) if fresh else (None, now)
        if not fresh:
            try:
                start = parse_sgf_when(get(SGF_BASE + e["slug"]), now)
            except Exception:
                start, t = (hit.get("start"), hit.get("t", 0)) if hit else (None, 0)
        if start:
            out.append({**e, "start": start, "url": SGF_BASE + e["slug"], "t": t})
    return out


def season(store, now=None):
    """The summer showcase season, when it's on or a week away: every show, day by day, until TennoCon."""
    now = now or time.time()
    shows = [dict(s) for s in store.get("sgf") or []]
    for s in store.get("seen") or []:
        sr = ser(s["series"])
        if sr and not sr.get("sale") and datetime.fromtimestamp(s["start"], timezone.utc).month in (5, 6, 7) and s.get("timed"):
            if not any(abs(x["start"] - s["start"]) < 2 * 3600 and x["title"].lower()[:8] == s["title"].lower()[:8] for x in shows):
                shows.append({"title": s["title"], "start": s["start"], "kind": sr.get("kind"), "url": s.get("url"), "series": s["series"]})
    if not shows:
        return None
    first = min(s["start"] for s in shows)
    y = datetime.fromtimestamp(first, timezone.utc).year
    tenno = [s["start"] for s in store.get("seen") or [] if s["series"] == "tennocon" and datetime.fromtimestamp(s["start"], timezone.utc).year == y]
    end = max(tenno) + DAY if tenno else max(max(s["start"] for s in shows) + DAY,
                                             int(datetime(y, *SEASON_END, tzinfo=timezone.utc).timestamp()))
    if not (first - 7 * DAY <= now <= end):
        return None
    for s in shows:
        sr = ser(s.get("series") or "")
        s["hours"] = sr.get("hours", 1.5)
        s["watch"] = sr.get("watch") or []
    shows.sort(key=lambda s: s["start"])
    return {"start": first, "end": end, "tennocon": bool(tenno), "shows": shows}


STEAM_FEATURED = "https://store.steampowered.com/api/featuredcategories?cc=us&l=english"
SPOT_SKIP = r"weekend deal|free weekend|daily deal|midweek|play for free"


def steam_spotlight_sales(get):
    """Steam's publisher, franchise and themed sales shown on its front page right now."""
    data = json.loads(get(STEAM_FEATURED))
    urls = []
    for k, v in data.items():
        if not isinstance(v, dict) or v.get("id") != "cat_spotlight":
            continue
        for it in v.get("items") or []:
            u = (it.get("url") or "").split("?")[0]
            if "/sale/" in u and not re.search(SPOT_SKIP, it.get("name") or "", re.I):
                urls.append(u)
    out = []
    for u in list(dict.fromkeys(urls))[:6]:
        try:
            got = parse_steam_sale_page(get(u), u)
        except Exception:
            got = None
        if got:
            out.append(got)
    return out


STORE_V = 2          # bump when refresh() starts saving something new, so the first look after an update reads it


class Events:
    def __init__(self, data_dir, feeds=None):
        self.path = os.path.join(data_dir, "events.json")
        self.feeds = feeds
        self.lock = threading.Lock()
        self.busy = False
        try:
            with open(self.path, encoding="utf-8") as f:
                self.store = json.load(f)
        except (OSError, ValueError):
            self.store = {"t": 0, "steam": [], "seen": []}

    def _get(self, url, timeout=20):
        h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
        if "youtube.com/" in url:
            h["Cookie"] = "CONSENT=YES+1; SOCS=CAI"   # skip the cookie notice shown in Europe, as the Videos tab does
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        try:
            store = dict(self.store)
            import health
            try:
                found = parse_steam_schedule(self._get(STEAM_SCHEDULE))
                if found:
                    store["steam"] = found
                health.record("parse_steam_schedule", bool(found), None if found else "Steam's schedule page changed shape: no sale dates could be read",
                              "Reading: Steam's sale schedule", "Dates of Steam's seasonal sales and Next Fest")
            except Exception:
                pass
            items = []
            if self.feeds is not None:
                try:
                    import feeds as feedmod
                    for label, url in NEWS_FEEDS:
                        try:
                            items += feedmod.parse_feed(feedmod._get(url), label)
                        except Exception:
                            pass
                    items += (self.feeds.section("breaking") or {}).get("items") or []
                except Exception:
                    pass
            items += self._custom_items()
            try:
                spots = steam_spotlight_sales(self._get)
                store["spots"] = spots
                health.record("steam_spotlights", True, label="Reading: Steam's front page sales", purpose="Steam publisher and franchise sales")
            except Exception:
                pass
            now = time.time()
            if datetime.fromtimestamp(now, timezone.utc).month in (4, 5, 6, 7):
                try:
                    store["sgf"] = sgf_schedule(self._get, now, store.get("sgf"))
                    health.record("sgf_schedule", bool(store["sgf"]), None if store["sgf"] else "Summer Game Fest's schedule page changed shape",
                                  "Reading: Summer Game Fest schedule", "The summer showcase season on Home")
                except Exception:
                    pass
            seen = [s for s in store.get("seen") or [] if max(s["start"], s.get("end") or 0) > now - 7 * DAY]
            for s in sightings(items):
                # the same event seen in several articles: keep one, preferring an exact time
                same = next((x for x in seen if x["series"] == s["series"] and abs(x["start"] - s["start"]) < 1.5 * DAY), None)
                if same:
                    if s["timed"] and not same.get("timed"):
                        same.update(s)
                    continue
                seen.append(s)
            store["seen"] = seen
            store["t"] = now
            store["v"] = STORE_V
            # the official promotional art for each event on show: the announcement's own picture, or the image the
            # official site shares for itself (its og:image), looked up at most once a day per page
            art = dict(store.get("art") or {})
            self.store = {**self.store, **store}
            for e in self.current(now, refresh=False)["events"]:
                for page in art_pages(e):
                    hit = art.get(page)
                    if hit and now - hit.get("t", 0) < DAY:
                        break
                    try:
                        body = self._get(page, timeout=15)
                        img = youtube_banner(body) if "youtube.com/@" in page else og_image(body, page)
                    except Exception:
                        img = None
                    art[page] = {"img": img, "t": now}
                    if img:
                        health.record("event_art", True, label="Event pages", purpose="Official art for the Events banner")
                        break
            store["art"] = art
            with self.lock:
                self.store = store
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(store, f)
                os.replace(tmp, self.path)
        finally:
            self.busy = False

    def configure(self, custom, games=None):
        """Your own events from Settings → Events, and the big events of your favourite and top games. Swapped in
        whole, so a refresh running at the same time never sees half of it."""
        global CUSTOM
        new = {k: v for k, v in game_series(games or []).items() if k not in SERIES}
        new.update(custom_series(custom))
        CUSTOM = new

    def _custom_items(self):
        """News from the sources you gave your own events: a feed, or a page whose sentences name the event."""
        import feeds as feedmod
        out = []
        for key, c in list(CUSTOM.items())[:12]:
            if not c.get("source"):
                continue
            try:
                got = feedmod.discover(c["source"], c["name"])
            except Exception:
                continue
            if got.get("kind") == "feed":
                out += got["items"][:40]
            elif got.get("kind") == "page" and c.get("match"):
                now = int(time.time())
                for x in re.split(r"(?<=[.!?])\s+", got["text"]):
                    if re.search(c["match"], x, re.I):
                        out.append({"title": x[:300], "summary": "", "date": now, "url": got["url"], "source": got["title"] or c["name"]})
                    if len(out) > 60:
                        break
        return out

    def _art(self, e):
        if e.get("thumb") or e.get("art"):
            return e.get("thumb") or e["art"]
        arts = self.store.get("art") or {}
        for page in art_pages(e):
            if (arts.get(page) or {}).get("img"):
                return arts[page]["img"]
        return None

    def current(self, now=None, refresh=True):
        """Events live now or starting soon, most important first."""
        now = now or time.time()
        # a stale list, or one saved by an older Masterlog that didn't read everything this one does (2.2 added
        # Steam's publisher sales and the summer schedule): read again now rather than up to three hours later
        reading = refresh and not self.busy and (time.time() - (self.store.get("t") or 0) > 3 * 3600 or self.store.get("v") != STORE_V)
        if reading:
            threading.Thread(target=self.refresh, daemon=True).start()
        pool = []
        for k in KNOWN:
            pool.append({**k, "start": _iso(k["start"]), "end": _iso(k["end"]), "timed": True, "source": "Confirmed"})
        for s in self.store.get("steam") or []:
            pool.append({**s, "timed": True})
        for s in self.store.get("spots") or []:
            pool.append({**s, "timed": True})
        for key, c in CUSTOM.items():
            if c.get("start"):
                pool.append({"series": key, "title": c["name"], "start": int(c["start"]), "end": int(c["start"] + c["hours"] * 3600), "timed": True, "source": "You"})
        for s in self.store.get("seen") or []:
            sr = ser(s["series"])
            if not sr:
                continue          # one of your events you've since removed
            if sr.get("sale"):
                end = s.get("end") or s["start"] + SALE_DAYS * DAY
            else:
                end = s["start"] + int(sr.get("hours", 2) * 3600) if s.get("timed") else s["start"] + DAY
            pool.append({**s, "end": end})
        out, keys = [], set()
        for e in sorted(pool, key=lambda e: e["start"]):
            sr = ser(e["series"])
            lead = sr.get("lead", SOON)
            after = 12 * 3600 if not sr.get("sale") else 0       # a show's replay stays up for half a day
            if not (e["start"] - lead <= now <= e["end"] + after):
                continue
            key = (e["series"], int(e["start"] // DAY))
            if key in keys or any(k[0] == e["series"] and abs(k[1] - e["start"] // DAY) <= 1 for k in keys):
                if e["series"] != "steam_spot":
                    continue
            keys.add(key)
            state = "live" if e["start"] <= now < e["end"] else "ended" if now >= e["end"] else "soon"
            theme = SEASON_THEME.get(e.get("season"), sr.get("theme", "steam"))
            out.append({"id": f"{e['series']}-{int(e['start'])}", "series": e["series"], "title": e.get("title") or sr.get("name"),
                        "kind": e.get("kind") or sr.get("kind", "Event"), "theme": theme, "sale": bool(sr.get("sale")), "store": sr.get("store"),
                        "custom": bool(sr.get("custom")), "appids": e.get("appids") or [], "start": e["start"],
                        "end": e["end"], "timed": bool(e.get("timed", True)), "state": state, "note": e.get("note") or "",
                        "watch": sr.get("watch") or [], "links": ([("Open the sale", e["url"])] if e["series"] == "steam_spot" else []) + (sr.get("links") or []),
                        "source": e.get("source"), "url": e.get("url") if e["series"] != "steam_spot" else None, "headline": e.get("headline"), "art": self._art(e)})
        rank = {"live": 0, "soon": 1, "ended": 2}
        prio = lambda e: 0 if e["series"] == "tga" else 1 if not e["sale"] else 2
        out.sort(key=lambda e: (rank[e["state"]], prio(e), e["start"]))
        return {"events": out, "checked": self.store.get("t") or 0, "reading": bool(reading) or self.busy, "season": season(self.store, now)}
