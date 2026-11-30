"""Xbox: the Microsoft Store catalog, Game Pass, and read-only Xbox account access.

- Store: Microsoft's public catalog (no key) gives covers (a proper 2:3 poster), prices in your market with the
  sale's end date, player ratings, release dates and which Xbox systems and PCs a game runs on.
- Game Pass: Microsoft's public Game Pass lists (console, PC, leaving soon), with titles in one call.
- Account: signing in uses Microsoft's device code page (microsoft.com/link), the same sign-in the Xbox app uses.
  Masterlog never sees your password; it keeps a refresh token in the encrypted vault and only reads your
  title history, achievements and minutes played. Nothing is bought, posted or changed.
"""
import calendar
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Masterlog/1.0"
HOUR = 3600
# the platform values Masterlog uses for Xbox games: consoles by generation, and the Xbox app on Windows
# (Microsoft Store purchases and PC Game Pass both live there)
SERIES, ONE, X360, PC = "Xbox Series", "Xbox One", "Xbox 360", "Xbox PC"
PLATFORMS = (SERIES, ONE, X360, PC)
CONSOLES = (SERIES, ONE, X360)
MARKETS = {"US": "en-US", "GB": "en-GB", "DE": "de-DE", "FR": "fr-FR", "IT": "it-IT", "ES": "es-ES", "NL": "nl-NL", "PL": "pl-PL",
           "TR": "tr-TR", "BR": "pt-BR", "AR": "es-AR", "MX": "es-MX", "CA": "en-CA", "AU": "en-AU", "IN": "en-IN", "JP": "ja-JP"}
GAMEPASS_LISTS = {"console": "f6f1f99f-9b49-4ccd-b3bf-4d9767a77f5e", "pc": "fdd9e2a7-0fee-49f6-ad69-4354098401ff",
                  "leaving": "393f05bf-e596-4ef6-9487-6d4fa0eab987"}


def _req(url, data=None, headers=None, timeout=25, method=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    if isinstance(data, (dict, list)):
        data = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
    return json.loads(body or "{}")


def _https(uri):
    return ("https:" + uri) if uri and uri.startswith("//") else uri


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"[™®©]", "", (s or "").lower())).strip()


# ---------------- Microsoft Store ----------------

def store_url(product_id, locale="en-US"):
    return f"https://www.xbox.com/{locale}/games/store/x/{product_id}"


def search_url(name, locale="en-US"):
    return f"https://www.xbox.com/{locale}/search/results/games?q={urllib.parse.quote(name)}"


def suggest(q, market="US", limit=8):
    """Product IDs of games whose titles match, from the store's own search box."""
    lang = MARKETS.get(market, "en-US")
    url = ("https://displaycatalog.mp.microsoft.com/v7.0/productFamilies/autosuggest?"
           + urllib.parse.urlencode({"market": market, "languages": lang, "query": q[:80], "productFamilyNames": "Games"}))
    data = {}
    for wait in (0, 0.4, 0.8, 1.2):     # the search box sometimes answers empty for a moment
        time.sleep(wait)
        data = _req(url, timeout=15)
        if data.get("Results"):
            break
    out = []
    for fam in data.get("Results") or []:
        for p in fam.get("Products") or []:
            if p.get("Type") == "Game" and p.get("ProductId") and p["ProductId"] not in out:
                out.append(p["ProductId"])
    return out[:limit]


def _platforms(p):
    props = p.get("Properties") or {}
    gens = set(props.get("XboxConsoleGenCompatible") or [])
    allowed = set()
    for s in p.get("DisplaySkuAvailabilities") or []:
        for a in s.get("Availabilities") or []:
            for pl in ((a.get("Conditions") or {}).get("ClientConditions") or {}).get("AllowedPlatforms") or []:
                allowed.add(pl.get("PlatformName"))
    out = []
    if "ConsoleGen9" in gens:
        out.append(SERIES)
    if "ConsoleGen8" in gens or ("Windows.Xbox" in allowed and not gens):
        out.append(ONE)
    if "Windows.Desktop" in allowed:
        out.append(PC)
    return out


def _price(p):
    """The game's own price (not a Game Pass member discount), and when a sale ends."""
    for s in (p.get("DisplaySkuAvailabilities") or [])[:2]:
        for a in s.get("Availabilities") or []:
            if "Purchase" not in (a.get("Actions") or []) or a.get("Remediations"):
                continue
            pr = (a.get("OrderManagementData") or {}).get("Price") or {}
            if "ListPrice" not in pr:
                continue
            final, base = float(pr.get("ListPrice") or 0), float(pr.get("MSRP") or pr.get("ListPrice") or 0)
            end = (a.get("Conditions") or {}).get("EndDate") or ""
            ends = None
            if final < base and end[:4].isdigit() and int(end[:4]) < 9000:
                try:
                    ends = calendar.timegm(time.strptime(end[:19], "%Y-%m-%dT%H:%M:%S"))
                except Exception:
                    ends = None
            return {"final": final, "initial": base, "currency": pr.get("CurrencyCode") or "USD",
                    "discount": round(100 - final / base * 100) if base and final < base else 0, "ends": ends}
    return None


def parse_product(p, locale="en-US"):
    lp = (p.get("LocalizedProperties") or [{}])[0]
    mp = (p.get("MarketProperties") or [{}])[0]
    imgs = {}
    for im in lp.get("Images") or []:
        imgs.setdefault(im.get("ImagePurpose"), _https(im.get("Uri")))
    rating = next((u for u in mp.get("UsageData") or [] if u.get("AggregateTimeSpan") == "AllTime"), None)
    title_id = next((a.get("Value") for a in p.get("AlternateIds") or [] if a.get("IdType") == "XboxTitleId"), None)
    rel = (mp.get("OriginalReleaseDate") or "")[:10]
    pid = p.get("ProductId")
    return {"id": pid, "title": lp.get("ProductTitle") or "", "poster": imgs.get("Poster"), "boxart": imgs.get("BoxArt"),
            "hero": imgs.get("SuperHeroArt") or imgs.get("TitledHeroArt"), "developer": lp.get("DeveloperName") or "",
            "publisher": lp.get("PublisherName") or "", "release": rel if rel and not rel.startswith(("1753", "9998")) else "",
            "platforms": _platforms(p), "price": _price(p), "title_id": title_id, "kind": p.get("ProductType"),
            "rating": {"stars": round(float(rating["AverageRating"]), 2), "count": int(rating.get("RatingCount") or 0), "url": store_url(pid, locale)}
            if rating and rating.get("RatingCount") else None,
            "url": store_url(pid, locale)}


def products(ids, market="US"):
    lang = MARKETS.get(market, "en-US")
    out = []
    ids = [i for i in ids if re.fullmatch(r"[A-Za-z0-9]{12}", i or "")]
    for i in range(0, len(ids), 20):
        data = _req("https://displaycatalog.mp.microsoft.com/v7.0/products?"
                    + urllib.parse.urlencode({"bigIds": ",".join(ids[i:i + 20]), "market": market, "languages": lang}), timeout=25)
        out += [parse_product(p, lang) for p in data.get("Products") or []]
    return out


def find(name, market="US", same=None):
    """The store's product for this game, or None. Prefers the exact title, then one you can buy (not a free demo)."""
    from art import same_title
    same = same or same_title
    clean = re.sub(r"\s*\((?:xbox|pc|windows)[^)]*\)\s*$", "", name, flags=re.I)
    hits = [p for p in products(suggest(clean, market), market) if p["title"] and same(clean, re.sub(r"\s*(for )?(xbox|windows)( series x\|s| one| pc| 10)?\s*$", "", p["title"], flags=re.I), 0.8)]
    if not hits:
        return None
    exact = [p for p in hits if _norm(p["title"]) == _norm(clean)]
    priced = sorted((p for p in hits if (p.get("price") or {}).get("initial")), key=lambda p: len(p["title"]))
    return next((p for p in exact if p in priced), None) or (priced[0] if priced else (exact or hits)[0])


NOT_A_GAME = re.compile(r"\b(upgrade|season pass|expansion pass|add-?on|dlc|soundtrack|demo|bundle|pack)\b", re.I)


def store_search(q, market="US", limit=6):
    """Rows for the wishlist's store search: every match the Microsoft Store has, with its systems."""
    out = []
    for p in products(suggest(q, market, limit), market):
        if not p["title"] or p.get("kind") not in (None, "Game") or NOT_A_GAME.search(p["title"]):
            continue
        out.append({"name": re.sub(r"\s+standard edition$", "", p["title"], flags=re.I), "source": "Microsoft Store", "platforms": p["platforms"], "image": p["poster"] or p["boxart"] or "",
                    "link": p["url"], "release": p["release"], "coming": bool(p["release"] and p["release"] > time.strftime("%Y-%m-%d")),
                    "xbox_id": p["id"]})
    return out


# ---------------- Game Pass ----------------

class GamePass:
    """What's on Game Pass right now (console, PC) and what's leaving soon. Refreshed every 12 hours."""

    def __init__(self):
        self.lock = threading.Lock()
        self.data, self.t, self.market = None, 0, None

    def lists(self, market="US"):
        with self.lock:
            if self.data and self.market == market and time.time() - self.t < 12 * HOUR:
                return self.data
        lang = MARKETS.get(market, "en-US").lower()
        ids = {}
        for k, sigl in GAMEPASS_LISTS.items():
            rows = _req(f"https://catalog.gamepass.com/sigls/v2?id={sigl}&language={lang}&market={market}", timeout=20)
            ids[k] = [r["id"] for r in rows if isinstance(r, dict) and r.get("id")]
        every = sorted({i for v in ids.values() for i in v})
        titles = {}
        for i in range(0, len(every), 400):
            data = _req(f"https://catalog.gamepass.com/products?market={market}&language={MARKETS.get(market, 'en-US')}&hydration=RemoteLowJade0",
                        data={"Products": every[i:i + 400]}, timeout=40)
            for pid, p in (data.get("Products") or {}).items():
                if p.get("ProductTitle"):
                    titles[pid] = {"title": p["ProductTitle"], "poster": _https((p.get("Image_Poster") or {}).get("URL") if isinstance(p.get("Image_Poster"), dict) else None)}
        games = {}
        for k, v in ids.items():
            for pid in v:
                t = titles.get(pid)
                if not t:
                    continue
                g = games.setdefault(_norm(t["title"]), {"id": pid, "title": t["title"], "poster": t["poster"], "console": False, "pc": False, "leaving": False})
                g[k] = True
        out = {"games": games, "t": time.time(), "counts": {k: len(v) for k, v in ids.items()}}
        with self.lock:
            self.data, self.t, self.market = out, time.time(), market
        return out

    @staticmethod
    def lookup(data, name, same=None):
        """Game Pass facts for one of your games: {console, pc, leaving, id, title} or None."""
        if not data or not name:
            return None
        games = data.get("games") or {}
        hit = games.get(_norm(name))
        if hit:
            return hit
        if same is None:
            from art import same_title as same
        words = {w for w in _norm(name).split() if len(w) > 2}
        for k, g in games.items():
            if words & set(k.split()) and same(name, g["title"], 0.9):
                return g
        return None


# ---------------- Xbox account (read-only) ----------------

class XboxLive:
    CLIENT = "000000004C12AE6F"   # Microsoft's own Xbox sign-in client, the one the Xbox app uses
    SCOPE = "service::user.auth.xboxlive.com::MBI_SSL"
    LIVE = "https://login.live.com"

    class SignInError(Exception):
        pass

    @staticmethod
    def _form(url, form):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(),
                                     headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode() or "{}")
            except Exception:
                return {"error": f"http {e.code}"}

    @classmethod
    def start(cls):
        """A short code you type at microsoft.com/link, and what Masterlog polls with."""
        out = cls._form(f"{cls.LIVE}/oauth20_connect.srf", {"client_id": cls.CLIENT, "scope": cls.SCOPE, "response_type": "device_code"})
        if not out.get("device_code"):
            raise cls.SignInError("Microsoft didn't hand out a sign-in code. Try again in a minute.")
        return {"code": out["user_code"], "url": out.get("verification_uri") or "https://www.microsoft.com/link",
                "device": out["device_code"], "interval": int(out.get("interval") or 5), "until": time.time() + int(out.get("expires_in") or 900)}

    @classmethod
    def poll(cls, device_code):
        """The sign-in's tokens once you've finished on Microsoft's page, None while it's still waiting."""
        out = cls._form(f"{cls.LIVE}/oauth20_token.srf", {"client_id": cls.CLIENT, "device_code": device_code,
                                                         "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        err = out.get("error")
        if err in ("authorization_pending", "slow_down"):
            return None
        if err == "expired_token":
            raise cls.SignInError("The code ran out of time. Press Link again for a new one.")
        if err in ("access_denied", "authorization_declined"):
            raise cls.SignInError("Sign-in was cancelled on Microsoft's page.")
        if err or not out.get("access_token"):
            raise cls.SignInError(out.get("error_description") or "Microsoft didn't accept the sign-in.")
        return cls._tokens(out)

    @classmethod
    def refresh(cls, refresh_token):
        out = cls._form(f"{cls.LIVE}/oauth20_token.srf", {"client_id": cls.CLIENT, "grant_type": "refresh_token",
                                                         "refresh_token": refresh_token, "scope": cls.SCOPE})
        if not out.get("access_token"):
            raise cls.SignInError("Xbox sign-in expired. Link it again.")
        return cls._tokens(out)

    @staticmethod
    def _tokens(out):
        return {"access": out["access_token"], "refresh": out.get("refresh_token"), "access_until": time.time() + int(out.get("expires_in") or 3600) - 60}

    @classmethod
    def xsts(cls, access):
        """Trade the Microsoft sign-in for Xbox Live tokens: {xuid, gamertag, header, until}."""
        user = None
        for prefix in ("t=", "d="):
            try:
                user = _req("https://user.auth.xboxlive.com/user/authenticate", data={
                    "RelyingParty": "http://auth.xboxlive.com", "TokenType": "JWT",
                    "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": prefix + access}},
                    headers={"x-xbl-contract-version": "1"})
                break
            except urllib.error.HTTPError:
                continue
        if not user or not user.get("Token"):
            raise cls.SignInError("Xbox Live didn't accept the sign-in. Link it again.")
        try:
            x = _req("https://xsts.auth.xboxlive.com/xsts/authorize", data={
                "RelyingParty": "http://xboxlive.com", "TokenType": "JWT",
                "Properties": {"UserTokens": [user["Token"]], "SandboxId": "RETAIL"}}, headers={"x-xbl-contract-version": "1"})
        except urllib.error.HTTPError as e:
            try:
                code = json.loads(e.read().decode() or "{}").get("XErr")
            except Exception:
                code = None
            raise cls.SignInError({2148916233: "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then link again.",
                                   2148916235: "Xbox Live isn't available in your account's country.",
                                   2148916238: "This is a child account. An adult in the family has to allow it at account.microsoft.com/family first."}
                                  .get(code, "Xbox Live didn't accept the sign-in. Link it again."))
        claims = ((x.get("DisplayClaims") or {}).get("xui") or [{}])[0]
        until = time.time() + 12 * HOUR
        try:
            until = calendar.timegm(time.strptime(x.get("NotAfter", "")[:19], "%Y-%m-%dT%H:%M:%S")) - 300
        except Exception:
            pass
        # a second token for the Microsoft Store's own services: the licenses your account holds
        store = None
        try:
            st = _req("https://xsts.auth.xboxlive.com/xsts/authorize", data={
                "RelyingParty": "http://mp.microsoft.com/", "TokenType": "JWT",
                "Properties": {"UserTokens": [user["Token"]], "SandboxId": "RETAIL"}}, headers={"x-xbl-contract-version": "1"})
            sc = ((st.get("DisplayClaims") or {}).get("xui") or [{}])[0]
            store = f"XBL3.0 x={sc.get('uhs') or claims.get('uhs')};{st['Token']}"
        except Exception:
            store = None
        return {"xuid": claims.get("xid"), "gamertag": claims.get("gtg") or "Xbox", "header": f"XBL3.0 x={claims.get('uhs')};{x['Token']}",
                "store_header": store, "until": until}

    @staticmethod
    def licenses(auth, market="US"):
        """Everything your Microsoft account holds a license for (bought, redeemed, free, or through Game Pass), from
        the Microsoft Store's collections service. This, not play history, is what you own."""
        if not auth.get("store_header"):
            raise XboxLive.SignInError("Couldn't read your Xbox licenses. Unlink Xbox and link it again.")
        out, token = [], None
        for _ in range(60):
            body = {"maxPageSize": 100, "excludeDuplicates": True, "market": market, "validityType": "All",
                    "beneficiaries": [{"identityType": "xuid", "identityValue": auth["xuid"], "localTicketReference": "masterlog"}]}
            if token:
                body["continuationToken"] = token
            data = _req("https://collections.mp.microsoft.com/v7.0/collections/query", data=body, timeout=40,
                        headers={"Authorization": auth["store_header"], "MS-CV": uuid.uuid4().hex.upper() + ".0"})
            items = data.get("items") or []
            out += items
            token = data.get("continuationToken")
            if not token or not items:
                break
        return out

    @staticmethod
    def titles(auth):
        """Every game in your Xbox title history, with achievements and Game Pass flags."""
        h = {"Authorization": auth["header"], "x-xbl-contract-version": "2", "Accept-Language": "en-US"}
        base = f"https://titlehub.xboxlive.com/users/xuid({auth['xuid']})/titles/titlehistory/decoration/"
        for fields in ("achievement,image,productId,gamePass?maxItems=1000", "achievement,image"):
            try:
                return _req(base + fields, headers=h, timeout=40).get("titles") or []
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise
                continue
        return []

    @staticmethod
    def minutes(auth, title_ids):
        """{title id: minutes played}, from Xbox's own play-time stat (consoles and the Xbox app on PC)."""
        out = {}
        ids = [str(t) for t in title_ids if t]
        h = {"Authorization": auth["header"], "x-xbl-contract-version": "2"}
        for i in range(0, len(ids), 50):
            try:
                data = _req("https://userstats.xboxlive.com/batch", data={
                    "arrangebyfield": "xuid", "xuids": [auth["xuid"]],
                    "stats": [{"name": "MinutesPlayed", "titleid": t} for t in ids[i:i + 50]]}, headers=h, timeout=30)
            except Exception:
                continue
            for coll in data.get("statlistscollection") or []:
                for s in coll.get("stats") or []:
                    try:
                        out[str(s.get("titleid"))] = int(float(s.get("value") or 0))
                    except (TypeError, ValueError):
                        pass
            time.sleep(0.3)
        return out


def title_platform(devices):
    """Where a game from your Xbox history is played. Masterlog runs on Windows and the Steam Deck, so a game the
    Xbox app on PC can run counts as Xbox PC; console-only games go to their newest console."""
    d = set(devices or [])
    if d & {"PC", "Win32"}:
        return PC
    if "XboxSeries" in d:
        return SERIES
    if "XboxOne" in d:
        return ONE
    if "Xbox360" in d:
        return X360
    return SERIES


def clean_name(n):
    return re.sub(r"\s*(?:for )?(?:\(?(?:xbox series x\|s|xbox one|windows 10|windows|pc)\)?\s*(?:edition|version)?)\s*$|[™®]", "", n or "", flags=re.I).strip()


def parse_titles(titles, minutes=None):
    """Your Xbox history as Masterlog's account entries (games only, no apps)."""
    out = []
    for t in titles or []:
        if (t.get("type") or "Game") != "Game" or not t.get("name"):
            continue
        a = t.get("achievement") or {}
        done, total = int(a.get("currentAchievements") or 0), int(a.get("totalAchievements") or 0)
        gs, gs_total = int(a.get("currentGamerscore") or 0), int(a.get("totalGamerscore") or 0)
        tid = str(t.get("titleId") or "")
        mins = (minutes or {}).get(tid, 0)
        pid = t.get("productId") or next((p.get("productId") for p in t.get("products") or [] if p.get("productId")), None)
        out.append({"id": f"xbox:{tid}", "name": clean_name(t["name"]), "platform": title_platform(t.get("devices")),
                    "minutes": mins, "last_played": ((t.get("titleHistory") or {}).get("lastTimePlayed") or "")[:19] or None,
                    "title_id": tid, "product_id": pid, "art": _https(t.get("displayImage")),
                    "achievements": {"done": done, "total": total, "gamerscore": gs, "gamerscore_total": gs_total} if total else None,
                    "gamepass": bool((t.get("gamePass") or {}).get("isGamePass")),
                    "complete": bool(total and done >= total)})
    return out


def owned_ids(licenses, now=None):
    """{product ID: {"gamepass": bool}} for the games your account holds a current license for. Add-ons, apps,
    trials and revoked or expired licenses are left out."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now or time.time()))
    out = {}
    for it in licenses or []:
        pid = it.get("productId") or it.get("ProductId")
        kind = str(it.get("productKind") or "").lower()
        if not pid or (kind and kind != "game") or it.get("isTrial"):
            continue
        if str(it.get("status") or "Active").lower() != "active":
            continue
        end = str(it.get("endDate") or "")
        if end[:4].isdigit() and int(end[:4]) < 9000 and end[:19] < stamp:
            continue
        how = " ".join(str(it.get(k) or "") for k in ("acquisitionType", "skuType", "licenseType")).lower()
        gp = "subscri" in how or "pass" in how
        if pid in out:
            out[pid]["gamepass"] = out[pid]["gamepass"] and gp     # bought as well as on Game Pass: it's yours
        else:
            out[pid] = {"gamepass": gp}
    return out


def library(licenses, catalog, titles=None, minutes=None):
    """Your Xbox library: one entry per game you hold a license for, with hours and achievements from your
    title history where you've played it. Games you only launched elsewhere (Steam, other launchers) aren't
    licensed to your Microsoft account, so they never show up."""
    owned = owned_ids(licenses)
    cat = {p["id"]: p for p in catalog or []}
    by_pid, by_name = {}, {}
    for h in parse_titles(titles, minutes):
        if h.get("product_id"):
            by_pid.setdefault(h["product_id"], h)
        by_name.setdefault(_norm(h["name"]), h)
    out, names = [], set()
    for pid, lic in owned.items():
        p = cat.get(pid)
        if not p or not p.get("title") or p.get("kind") not in (None, "Game") or NOT_A_GAME.search(p["title"]):
            continue
        name = re.sub(r"\s+standard edition$", "", clean_name(p["title"]), flags=re.I)
        if _norm(name) in names:
            continue
        names.add(_norm(name))
        h = by_pid.get(pid) or by_name.get(_norm(name)) or {}
        plats = p.get("platforms") or []
        platform = next((x for x in (PC, SERIES, ONE) if x in plats), SERIES)
        out.append({"id": f"xbox:{pid}", "name": name, "platform": platform, "minutes": h.get("minutes") or 0,
                    "last_played": h.get("last_played"), "title_id": p.get("title_id") or h.get("title_id"), "product_id": pid,
                    "art": p.get("poster") or h.get("art"), "achievements": h.get("achievements"), "gamepass": lic["gamepass"],
                    "complete": bool(h.get("complete")), "licensed": True})
    return out
