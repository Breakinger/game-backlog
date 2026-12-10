"""2.3.7: which posts count as a major update or expansion (Steam's own types; never supporter or cosmetic packs)."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import info  # noqa: E402


def test_steam_types_decide_and_packs_never_count():
    cases = [("Warframe: Tau - Free Update Available Now", 14, "Major update"),
             ("Kullervo Prime Access", 28, None),
             ("Update 2.2 is live!", 13, None),                       # Steam calls it a regular update
             ("ELDEN RING Shadow of the Erdtree is available now", 15, "Major expansion"),
             ("ELDEN RING - Tarnished Pack DLC is available now", 15, None),
             ("Supporter Pack out now", 14, None),
             ("Official Soundtrack available now", 15, None),
             ("Expansion Pack: The Frozen Wilds", 15, "Major expansion"),
             ("Season 3 Major Expansion is live", 14, "Major expansion")]
    for title, etype, want in cases:
        assert info.major_label({"title": title, "etype": etype}) == want, title
    assert info.major_label({"title": "Big update", "etype": 14, "upcoming": True}) is None       # not out yet
    # the older Steam news feed carries no types: only the developer's own post saying so
    assert info.major_label({"title": "Major Update 5 is here", "source": "Steam", "patch": True}) == "Major update"
    assert info.major_label({"title": "Major Update 5 is here", "source": "IGN", "patch": True}) is None


def test_a_major_update_wins_over_the_hotfixes_after_it(tmp_path):
    i = info.Info.__new__(info.Info)

    class Cache:
        data = {}

        def put(self, kind, key, v):
            self.data.setdefault(kind, {})[key] = {"t": time.time(), "v": v}
    i.cache = Cache()
    i._key = lambda g: g["name"]
    now = time.time()
    items = [{"title": "Hotfix 41.0.3", "date": now - 3600, "url": "a", "patch": True, "kind": "minor", "major": None},
             {"title": "Warframe: Tau - Free Update Available Now", "date": now - 86400, "url": "b", "patch": True, "kind": "major", "major": "Major update"}]
    i._remember_update({"name": "Warframe"}, items)
    v = i.cache.data["updated2"]["Warframe"]["v"]
    assert (v["major"], v["url"]) == ("Major update", "b")
    i._remember_update({"name": "Other"}, items[:1])
    assert i.cache.data["updated2"]["Other"]["v"]["major"] is None
