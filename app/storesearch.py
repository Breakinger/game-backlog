"""Find a game in the stores and put it on your wishlist without typing its details.

Steam's public store search (no key) finds PC games, including ones only announced ("Coming soon"). The Microsoft
Store's search (no key either) finds Xbox games and the Xbox app's PC games, with their systems. IGDB, when
you've added its free key, covers PlayStation, Nintendo and every other platform, announced games included.
Nothing here is stored except what you choose to add to your sheet."""
import json
import re
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Masterlog/1.0"
# IGDB platform names and abbreviations → the platforms Masterlog knows (the rest still show, for information)
PLATFORM_MAP = [(r"playstation 5|\bps5\b", "PS5"), (r"playstation 4|\bps4\b", "PS4"), (r"playstation 3|\bps3\b", "PS3"),
                (r"playstation 2|\bps2\b", "PS2"), (r"^playstation$|playstation 1|\bps1\b|\bpsx\b|\bps one\b", "PS1"),
                (r"switch 2", "Switch 2"), (r"nintendo switch|\bswitch\b", "Switch"),
                (r"wii u|\bwiiu\b", "Wii U"), (r"\bwii\b", "Wii"), (r"gamecube|\bngc\b|\bgcn\b", "GameCube"),
                (r"xbox series", "Xbox Series"), (r"xbox one|\bxone\b", "Xbox One"), (r"xbox 360|\bx360\b", "Xbox 360"),
                (r"\bpc\b|windows|\bwin\b", "Steam")]
# IGDB kinds that aren't a game you'd buy on its own: DLC, expansion, bundle, mod, episode, season, fork, pack, update
IGDB_SKIP = {1, 2, 3, 5, 6, 7, 12, 13, 14}


def _json(url, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"[™®©]", "", (s or "").lower())).strip()


def map_platform(name):
    n = (name or "").lower()
    for rx, plat in PLATFORM_MAP:
        if re.search(rx, n):
            return plat
    return ""


def steam(q, limit=8):
    items = (_json("https://store.steampowered.com/api/storesearch/?l=english&cc=US&term=" + urllib.parse.quote(q)).get("items") or [])[:limit]
    out = []
    for it in items:
        appid = it.get("id")
        if not appid or not it.get("name"):
            continue
        entry = {"name": it["name"], "source": "Steam", "appid": appid, "platforms": ["Steam"],
                 "image": f"https://shared.cloudflare.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg",
                 "link": f"https://store.steampowered.com/app/{appid}/", "release": "", "coming": False}
        try:
            d = (_json(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=US&l=english&filters=basic,release_date").get(str(appid)) or {}).get("data") or {}
            if d.get("type") and d["type"] != "game":
                continue   # DLC, soundtracks, demos, tools
            rd = d.get("release_date") or {}
            entry["release"] = rd.get("date") or ""
            entry["coming"] = bool(rd.get("coming_soon"))
        except Exception:
            pass
        out.append(entry)
        time.sleep(0.15)
    return out


def igdb(client, q, limit=12):
    if not client or not client.configured():
        return []
    safe = q.replace('"', "")
    rows = client._query("games", f'search "{safe}"; fields name,first_release_date,platforms.name,platforms.abbreviation,'
                                  f'cover.image_id,url,category; limit {limit};')
    out = []
    now = time.time()
    for r in rows or []:
        if r.get("category") in IGDB_SKIP:
            continue
        plats = []
        for p in r.get("platforms") or []:
            m = map_platform(p.get("name") or "") or map_platform(p.get("abbreviation") or "")
            if m and m not in plats:
                plats.append(m)
        ts = r.get("first_release_date")
        out.append({"name": r.get("name") or "", "source": "IGDB", "platforms": plats,
                    "image": f"https://images.igdb.com/igdb/image/upload/t_cover_big/{r['cover']['image_id']}.jpg" if (r.get("cover") or {}).get("image_id") else "",
                    "link": r.get("url") or "", "release": time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else "",
                    "coming": not ts or ts > now, "ts": ts or 0})
    return [o for o in out if o["name"]]


def merge(steam_rows, igdb_rows):
    """One entry per game: Steam's link and art, IGDB's platforms and date."""
    out, index = [], {}
    for r in steam_rows + igdb_rows:
        k = _norm(r["name"])
        if k in index:
            e = index[k]
            for p in r["platforms"]:
                if p not in e["platforms"]:
                    e["platforms"].append(p)
            if not e.get("release") and r.get("release"):
                e["release"], e["coming"] = r["release"], r.get("coming")
            if r["source"] not in e["sources"]:
                e["sources"].append(r["source"])
            if r.get("xbox_id") and not e.get("xbox_id"):
                e["xbox_id"] = r["xbox_id"]
            continue
        e = dict(r, sources=[r["source"]])
        index[k] = e
        out.append(e)
    return out[:16]


def msstore(q, market="US"):
    import xbox
    return xbox.store_search(q, market)


def search(q, igdb_client=None, xbox_market="US"):
    q = (q or "").strip()[:80]
    if len(q) < 2:
        return {"items": []}
    errors, s_rows, i_rows = [], [], []
    try:
        s_rows = steam(q)
    except Exception as e:
        errors.append(f"Steam: {str(e)[:80]}")
    try:
        i_rows = igdb(igdb_client, q)
    except Exception as e:
        errors.append(f"IGDB: {str(e)[:80]}")
    x_rows = []
    try:
        x_rows = msstore(q, xbox_market)
    except Exception as e:
        errors.append(f"Microsoft Store: {str(e)[:80]}")
    return {"items": merge(s_rows + x_rows, i_rows), "igdb": bool(igdb_client and igdb_client.configured()), "errors": errors}
