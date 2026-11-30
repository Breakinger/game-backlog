"""Franchises, studios and who owns them, from Wikidata (free, openly licensed): "Part of The Elder Scrolls",
"Made by Bethesda Game Studios", "Published by Bethesda Softworks", and the companies above them
(Bethesda Game Studios › ZeniMax Media › Microsoft). Clicking one lists the games in it, which the page matches
against your library.

Properties used: P179 part of the series, P8345 media franchise, P361 part of, P178 developer, P123 publisher,
P749 parent organization, P127 owned by. A game is found through its English Wikipedia article."""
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


def parse_about(rows):
    """Rows of (?p, ?v, ?vLabel) for one game → franchise, series, developers and publishers."""
    keys = {"P8345": "franchise", "P179": "series", "P178": "developers", "P123": "publishers"}
    out = {"franchise": [], "series": [], "developers": [], "publishers": []}
    seen = set()
    for b in rows:
        prop = _val(b, "p").rsplit("/", 1)[-1]
        k, q, label = keys.get(prop), _qid(_val(b, "v")), _val(b, "vLabel")
        if not k or not q or (k, q) in seen or not label or QID.match(label):
            continue   # an item without an English name isn't worth showing
        seen.add((k, q))
        out[k].append({"id": q, "label": label})
    return out


def about(qid):
    if not QID.match(qid or ""):
        return {}
    rows = sparql(f"""SELECT ?p ?v ?vLabel WHERE {{
      VALUES ?p {{ wdt:P8345 wdt:P179 wdt:P178 wdt:P123 }}
      wd:{qid} ?p ?v .
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}""")
    return parse_about(rows)


def owner_chain(qid, depth=4):
    """The companies above a studio or publisher, nearest first: parent organization, else owner."""
    chain, seen = [], {qid}
    cur = qid
    for _ in range(depth):
        rows = sparql(f"""SELECT ?o ?oLabel ?p WHERE {{
          VALUES ?p {{ wdt:P749 wdt:P127 }}
          wd:{cur} ?p ?o . ?o wdt:P31 ?type .
          FILTER NOT EXISTS {{ ?o wdt:P31 wd:Q5 }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }} }}""")
        # a parent organization beats an owner (owners can be people or funds); one step up at a time
        rows.sort(key=lambda b: 0 if _val(b, "p").endswith("P749") else 1)
        nxt = next(((_qid(_val(b, "o")), _val(b, "oLabel")) for b in rows if _qid(_val(b, "o")) and _qid(_val(b, "o")) not in seen
                    and _val(b, "oLabel") and not QID.match(_val(b, "oLabel"))), None)
        if not nxt:
            break
        chain.append({"id": nxt[0], "label": nxt[1]})
        seen.add(nxt[0])
        cur = nxt[0]
    return chain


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
      ?c (wdt:P749|wdt:P127)* wd:{qid} . ?g (wdt:P178|wdt:P123) ?c . {label} }} LIMIT 5000"""))
    comps = parse_members(sparql(f"""SELECT DISTINCT ?c ?cLabel WHERE {{ ?c (wdt:P749|wdt:P127)* wd:{qid} . {label} }} LIMIT 600"""))
    return {"names": games["names"], "companies": comps["companies"]}


class Related:
    def __init__(self, cache, wiki_title):
        self.cache = cache                # info.Cache: kinds "rel_about" and "rel_members"
        self.wiki_title = wiki_title      # name → English Wikipedia article title (or "")

    def links(self, name):
        hit = self.cache.get("rel_about", name.lower().strip())
        if hit is not None:
            return hit
        out = {}
        try:
            title = self.wiki_title(name)
            q = qid_for_title(title) if title else ""
            if q:
                out = about(q)
                out["id"] = q
                for k in ("developers", "publishers"):
                    for c in out.get(k, [])[:2]:
                        try:
                            c["chain"] = owner_chain(c["id"])
                        except Exception:
                            c["chain"] = []
        except Exception as e:
            return {"error": str(e)[:160]}   # not cached: try again next time
        self.cache.put("rel_about", name.lower().strip(), out)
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
