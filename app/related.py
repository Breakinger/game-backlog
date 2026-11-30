"""Franchises, studios and who owns them, from Wikidata (free, openly licensed): "Part of The Elder Scrolls",
"Made by Bethesda Game Studios", "Published by Bethesda Softworks", and the companies above them
(Bethesda Softworks › Xbox). Clicking one lists the games in it, which the page matches
against your library.

Properties used: P179 part of the series, P8345 media franchise, P361 part of, P178 developer, P123 publisher,
P749 parent organization (never P127 "owned by", which lists shareholders), P576/P1366 dissolved / replaced by.
A game is found through its English Wikipedia article."""
import json
import re
import time
import urllib.parse
import urllib.request

SPARQL = "https://query.wikidata.org/sparql"
WIKI_API = "https://en.wikipedia.org/w/api.php"
UA = "Masterlog/1.0 (personal game library app; https://github.com/Breakinger/game-backlog)"
QID = re.compile(r"^Q\d{1,12}$")


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/sparql-results+json, application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def sparql(query):
    return (_get(SPARQL + "?format=json&query=" + urllib.parse.quote(query)).get("results") or {}).get("bindings") or []


def _qid(uri):
    q = str(uri or "").rsplit("/", 1)[-1]
    return q if QID.match(q) else ""


def _val(b, k):
    return ((b or {}).get(k) or {}).get("value") or ""


def qid_for_title(title):
    """The Wikidata item behind an English Wikipedia article."""
    out = _get(WIKI_API + "?action=query&prop=pageprops&ppprop=wikibase_item&redirects=1&format=json&titles=" + urllib.parse.quote(title))
    for p in ((out.get("query") or {}).get("pages") or {}).values():
        q = (p.get("pageprops") or {}).get("wikibase_item") or ""
        if QID.match(q):
            return q
    return ""


# Recent corporate changes that Wikidata may not have caught up with yet. Checked against the news:
# - April 2026: Microsoft Gaming went back to being called Xbox.
# - 2026: ZeniMax Media was folded into Bethesda Softworks and no longer exists as a separate company.
# Wikidata's own "dissolved" / "replaced by" (P576 / P1366) is followed as well, so later changes show up by themselves.
CHANGES = {"microsoft gaming": {"rename": "Xbox"}, "zenimax media": {"into": "Bethesda Softworks"}}
# where a publisher's chain stops: the games arm of a group, never the conglomerate or its shareholders
GAMING = {"xbox", "microsoft gaming", "xbox game studios", "sony interactive entertainment", "playstation studios", "nintendo",
          "sega", "sega sammy holdings", "bandai namco holdings", "bandai namco entertainment", "square enix holdings", "embracer group",
          "take two interactive", "electronic arts", "ubisoft", "tencent games", "netease games", "krafton", "capcom", "konami group",
          "warner bros games", "activision blizzard", "bethesda softworks", "focus entertainment", "plaion", "thq nordic"}
NOT_GAMING = {"microsoft", "sony group", "sony group corporation", "sony corporation", "sony", "tencent", "tencent holdings", "netease",
              "alphabet", "google", "amazon", "comcast", "the walt disney company", "warner bros discovery", "blackrock",
              "the vanguard group", "vanguard group", "state street corporation", "savvy games group", "public investment fund",
              "softbank group", "kadokawa corporation", "lego group", "hasbro", "mattel"}


def _ck(label):
    return re.sub(r"[^a-z0-9]+", " ", (label or "").lower().replace("&", " and ")).strip()


def parse_about(rows):
    """Statement rows (?prop, ?v, ?vLabel, ?rank, ?regional) for one game → franchise, series, developers, publishers.
    Deprecated statements are dropped; a publisher for one country only (a regional publisher) is left out when the
    game has a main one."""
    keys = {"P8345": "franchise", "P179": "series", "P178": "developers", "P123": "publishers"}
    found = {k: [] for k in keys.values()}
    seen = set()
    for b in rows:
        prop = (_val(b, "prop") or _val(b, "p")).rsplit("/", 1)[-1]
        k, q, label = keys.get(prop), _qid(_val(b, "v")), _val(b, "vLabel")
        rank = _val(b, "rank").rsplit("#", 1)[-1]
        if not k or not q or not label or QID.match(label) or rank == "DeprecatedRank" or (k, q) in seen:
            continue   # an item without an English name isn't worth showing
        seen.add((k, q))
        found[k].append({"id": q, "label": label, "regional": _val(b, "regional") == "true", "preferred": rank == "PreferredRank"})
    out = {}
    for k, items in found.items():
        if k == "publishers" and any(not i["regional"] for i in items):
            items = [i for i in items if not i["regional"]]
        if any(i["preferred"] for i in items):
            items = [i for i in items if i["preferred"]] + [i for i in items if not i["preferred"]]
        out[k] = [{"id": i["id"], "label": i["label"]} for i in items][:6 if k == "developers" else 3]
    return out


def about(qid):
    if not QID.match(qid or ""):
        return {}
    rows = sparql(f"""SELECT ?prop ?v ?vLabel ?rank ?regional WHERE {{
      VALUES ?prop {{ "P8345" "P179" "P178" "P123" }}
      BIND(IRI(CONCAT(STR(p:), ?prop)) AS ?pp) BIND(IRI(CONCAT(STR(ps:), ?prop)) AS ?ps)
      wd:{qid} ?pp ?st . ?st ?ps ?v . ?st wikibase:rank ?rank .
      BIND(EXISTS {{ ?st pq:P1001 ?w }} || EXISTS {{ ?st pq:P3005 ?w2 }} AS ?regional)
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}""")
    return parse_about(rows)


def parse_parents(rows):
    """Edges child → parent organization, with whether the parent is a games company and what replaced it."""
    up = {}
    for b in rows:
        a, p = _qid(_val(b, "a")), _qid(_val(b, "b"))
        if not a or not p:
            continue
        up.setdefault(a, [])
        if p not in [x["id"] for x in up[a]]:
            up[a].append({"id": p, "label": _val(b, "bLabel"), "game": _val(b, "bGame") == "true",
                          "gone": bool(_val(b, "bGone")), "new": _qid(_val(b, "bNew")), "newLabel": _val(b, "bNewLabel")})
    return up


def is_gaming(node):
    k = _ck(node.get("label"))
    if k in NOT_GAMING:
        return False
    return k in GAMING or bool(node.get("game"))


def chain_from(start_id, start_label, up, depth=5):
    """The companies above a publisher, nearest first, up to its games arm: Bethesda Softworks › Xbox."""
    chain, seen, cur = [], {start_id}, start_id
    shown = {_ck(start_label)}
    for _ in range(depth):
        parents = sorted(up.get(cur) or [], key=lambda n: (not is_gaming(n), n["label"]))
        nxt = next((n for n in parents if n["id"] not in seen), None)
        if not nxt:
            break
        seen.add(nxt["id"])
        cur = nxt["id"]
        label = nxt["label"]
        change = CHANGES.get(_ck(label), {})
        if change.get("rename"):
            label = change["rename"]
        if change.get("into") or nxt["gone"]:
            into = change.get("into") or nxt.get("newLabel")
            # folded into another company: that company stands in for it (once), then the chain carries on above it
            if into and _ck(into) not in shown and is_gaming({"label": into}):
                chain.append({"id": nxt.get("new") or nxt["id"], "label": into})
                shown.add(_ck(into))
            continue
        if not is_gaming({"label": label, "game": nxt["game"]}) or _ck(label) in shown or QID.match(label or ""):
            break   # past the games business: Microsoft, Sony Group, shareholders
        chain.append({"id": nxt["id"], "label": label})
        shown.add(_ck(label))
    return chain


def chains(companies):
    """One query for every publisher's chain at once."""
    ids = [c["id"] for c in companies if QID.match(c.get("id") or "")]
    if not ids:
        return {}
    rows = sparql(f"""SELECT ?a ?b ?bLabel ?bGame ?bGone ?bNew ?bNewLabel WHERE {{
      VALUES ?start {{ {" ".join("wd:" + i for i in ids)} }}
      ?start wdt:P749* ?a . ?a wdt:P749 ?b .
      BIND(EXISTS {{ ?b wdt:P452 wd:Q941594 }} || EXISTS {{ ?b wdt:P31 wd:Q1137109 }} || EXISTS {{ ?b wdt:P31 wd:Q210167 }} AS ?bGame)
      OPTIONAL {{ ?b wdt:P576 ?bGone }} OPTIONAL {{ ?b wdt:P1366 ?bNew }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }} LIMIT 300""")
    up = parse_parents(rows)
    return {c["id"]: chain_from(c["id"], c["label"], up) for c in companies if c.get("id") in ids}


def parse_members(rows):
    names, companies = [], []
    for b in rows:
        for k, bucket in (("gLabel", names), ("alt", names), ("cLabel", companies)):
            v = _val(b, k)
            if v and not QID.match(v) and v not in bucket:
                bucket.append(v)
    return {"names": names[:4000], "companies": companies[:600]}


def members(kind, qid):
    """Game names (and, for a company, the companies under it) in a franchise, a studio's games, a publisher's, or
    everything made or published under a parent company."""
    if not QID.match(qid or "") or kind not in ("franchise", "series", "developer", "publisher", "owner"):
        return {"names": [], "companies": []}
    alt = 'OPTIONAL { ?g skos:altLabel ?alt FILTER(LANG(?alt) = "en") }'
    label = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }'
    if kind in ("franchise", "series"):
        q = f"""SELECT DISTINCT ?g ?gLabel ?alt WHERE {{
          ?g (wdt:P179|wdt:P8345|wdt:P361)+ wd:{qid} . ?g wdt:P31 ?t . {alt} {label} }} LIMIT 3000"""
        return parse_members(sparql(q))
    if kind in ("developer", "publisher"):
        prop = "P178" if kind == "developer" else "P123"
        return parse_members(sparql(f"""SELECT DISTINCT ?g ?gLabel ?alt WHERE {{ ?g wdt:{prop} wd:{qid} . {alt} {label} }} LIMIT 3000"""))
    # a parent company: its own games, and those of every company under it
    games = parse_members(sparql(f"""SELECT DISTINCT ?g ?gLabel WHERE {{
      ?c wdt:P749* wd:{qid} . ?g (wdt:P178|wdt:P123) ?c . {label} }} LIMIT 5000"""))
    comps = parse_members(sparql(f"""SELECT DISTINCT ?c ?cLabel WHERE {{ ?c wdt:P749* wd:{qid} . {label} }} LIMIT 600"""))
    return {"names": games["names"], "companies": comps["companies"]}


class Related:
    def __init__(self, cache, wiki_title):
        self.cache = cache                # info.Cache: kinds "rel_about" and "rel_members"
        self.wiki_title = wiki_title      # name → English Wikipedia article title (or "")

    def links(self, name):
        hit = self.cache.get("rel_about2", name.lower().strip())
        if hit is not None:
            return hit
        out = {}
        try:
            title = self.wiki_title(name)
            q = qid_for_title(title) if title else ""
            if q:
                out = about(q)
                out["id"] = q
                # only publishers get the companies above them, up to the games arm (developers stand alone)
                try:
                    found = chains(out.get("publishers") or [])
                except Exception:
                    found = {}
                for c in out.get("publishers") or []:
                    c["chain"] = found.get(c["id"], [])
                # a studio or publisher that has been folded into another, or renamed, shows as it is now
                for k in ("developers", "publishers"):
                    for c in out.get(k) or []:
                        ch = CHANGES.get(_ck(c["label"]), {})
                        c["label"] = ch.get("rename") or ch.get("into") or c["label"]
        except Exception as e:
            return {"error": str(e)[:160]}   # not cached: try again next time
        self.cache.put("rel_about2", name.lower().strip(), out)
        return out

    def members(self, kind, qid):
        key = f"{kind}|{qid}"
        hit = self.cache.get("rel_members", key)
        if hit is not None:
            return hit
        out = members(kind, qid)
        out["t"] = time.time()
        self.cache.put("rel_members", key, out)
        return out
