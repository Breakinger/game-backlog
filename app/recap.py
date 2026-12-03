"""Books: "previously on…" when you come back to a book after a while. Free sources only: Wikipedia's plot summary, cut
off before the page you bookmarked so it never spoils what's next, and the plots of the earlier books in the series that
you've read. When Wikipedia has no plot summary (many tie-in novels), the recap says so and shows only your own notes.

How far to read: the summary is split by its own parts (Book One, Part II…) when Wikipedia has them, otherwise by
paragraph and sentence, and only the share you've read so far is shown, minus a safety margin."""
import functools
import re
import urllib.parse

from lore import WP_API, _json, wikipedia

PLOT = re.compile(r"^(plot|plot summary|synopsis|summary|story|plot overview|narrative)$", re.I)
MARGIN = 0.85      # show at most this share of what you've read, so a summary that runs ahead of the book doesn't spoil


@functools.lru_cache(maxsize=64)   # errors aren't cached, so a hiccup is tried again
def plot(title):
    """Wikipedia's plot section for an article title: [(part title or "", text)], or []."""
    d = _json(WP_API + "action=query&prop=extracts&explaintext=1&exsectionformat=wiki&titles=" + urllib.parse.quote(title))
    text = (((d.get("query") or {}).get("pages") or [{}])[0]).get("extract") or ""
    parts = re.split(r"^(={2,6})\s*(.+?)\s*\1\s*$", text, flags=re.M)
    out, inside, depth = [], False, 0
    for i in range(1, len(parts) - 2, 3):
        level, head, body = len(parts[i]), parts[i + 1].strip(), parts[i + 2].strip()
        if level == 2:
            inside, depth = bool(PLOT.match(head)), level
            if inside and body:
                out.append(("", body))
        elif inside and level > depth and body:
            out.append((head, body))
    return [(h, re.sub(r"\n{3,}", "\n\n", b).strip()) for h, b in out if len(b) > 60]


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'“])", text.replace("\n\n", " ¶ ")) if s.strip()]


def cut(parts, share):
    """The opening share (0–1) of the plot, by length, never more; whole parts first, then whole sentences."""
    total = sum(len(b) for _, b in parts) or 1
    budget, out = total * max(0.0, min(1.0, share)), []
    for head, body in parts:
        if budget <= 0:
            break
        if len(body) <= budget:
            out.append({"title": head, "text": body})
            budget -= len(body)
            continue
        keep = []
        for s in _sentences(body):
            if len(s) > budget:
                break
            keep.append(s)
            budget -= len(s)
        if keep:
            out.append({"title": head, "text": " ".join(keep).replace(" ¶ ", "\n\n").replace("¶", "").strip(), "partial": True})
        break
    return out


BOOKISH = re.compile(r"novel|book|fiction|novella|memoir|series", re.I)


@functools.lru_cache(maxsize=128)
def find(title, author=""):
    """The book's own Wikipedia article: "Title (novel)" or "Title" when it's about a book, else the best search hit
    that Wikipedia itself describes as a book (so Dune finds the novel, not the film or the miniseries)."""
    last = (author or "").split()[-1] if author else ""
    tries = [f"{title} (novel)", f"{title} ({last} novel)" if last else None, title]
    tries = [t for t in tries if t]
    d = _json(WP_API + "action=query&prop=description|pageprops&ppprop=disambiguation&titles=" + urllib.parse.quote("|".join(tries)))
    pages = {p.get("title"): p for p in (d.get("query") or {}).get("pages") or [] if not p.get("missing")}
    norm = {n.get("from"): n.get("to") for n in ((d.get("query") or {}).get("redirects") or []) + ((d.get("query") or {}).get("normalized") or [])}
    for t in tries:
        p = pages.get(norm.get(t, t))
        if p and "disambiguation" not in (p.get("pageprops") or {}) and BOOKISH.search(p.get("description") or ""):
            return {"title": p["title"], "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_"))}
    w = wikipedia(f"{title} {author}".strip(), "novel")
    if w and w.get("title") and BOOKISH.search(f"{w.get('description') or ''} {(w.get('extract') or '')[:200]}"):
        return w
    return None


def recap(book, page, pages, earlier=()):
    """book: {name, author}; page: where you are; pages: the book's length; earlier: books before it in the series
    that you've read ({name, author}). Returns parts to show and where they came from."""
    out = {"book": book.get("name"), "page": page, "pages": pages, "parts": [], "previously": [], "source": None, "url": None}
    share = (page / pages) if page and pages else 0
    out["share"] = round(share, 3)
    try:
        w = find(book.get("name", ""), book.get("author", ""))
    except Exception as e:     # offline: say so, nothing is remembered
        out["error"] = str(e) or "offline"
        return out
    if w:
        out["source"], out["url"] = "Wikipedia", w.get("url")
        try:
            parts = plot(w["title"])
        except Exception:
            parts = []
        if not parts:
            out["none"] = "Wikipedia has an article for this book but no plot summary, so there's no free recap to show past your own notes."
        elif not share:
            out["none"] = "Add the page you're on (and the book's page count) to see what happened so far."
        else:
            out["parts"] = cut(parts, share * MARGIN)
            out["split"] = "parts" if any(h for h, _ in parts) else "length"
    else:
        out["none"] = "Wikipedia has no article for this book, so there's no free recap past your own notes. That's common for tie-in novels (Halo, The Elder Scrolls)."
    for b in list(earlier)[-2:]:
        try:
            ew = find(b.get("name", ""), b.get("author", ""))
            ep = plot(ew["title"]) if ew else []
        except Exception:
            ep = []
        if ep:
            text = " ".join(t for _, t in ep)
            out["previously"].append({"book": b.get("name"), "text": text[:1400].rsplit(". ", 1)[0] + ".", "url": ew.get("url")})
    return out
