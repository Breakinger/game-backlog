"""Franchise and studio links (Wikidata) and the store search, with Wikidata's and the stores' answers stood in."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import related, storesearch

E = "http://www.wikidata.org/entity/"


def b(**kw):
    return {k: {"type": "uri" if v.startswith("http") else "literal", "value": v} for k, v in kw.items()}


def test_parse_about():
    rows = [b(p=E.replace("entity", "prop/direct") + "P8345", v=E + "Q1170", vLabel="The Elder Scrolls"),
            b(p=E.replace("entity", "prop/direct") + "P178", v=E + "Q309", vLabel="Bethesda Game Studios"),
            b(p=E.replace("entity", "prop/direct") + "P123", v=E + "Q310", vLabel="Bethesda Softworks"),
            b(p=E.replace("entity", "prop/direct") + "P123", v=E + "Q999", vLabel="Q999"),     # no English name: left out
            b(p=E.replace("entity", "prop/direct") + "P178", v=E + "Q309", vLabel="Bethesda Game Studios")]  # repeated
    out = related.parse_about(rows)
    assert out["franchise"] == [{"id": "Q1170", "label": "The Elder Scrolls"}]
    assert [d["label"] for d in out["developers"]] == ["Bethesda Game Studios"]
    assert [p["label"] for p in out["publishers"]] == ["Bethesda Softworks"]


def test_parse_members():
    out = related.parse_members([b(g=E + "Q1", gLabel="The Elder Scrolls V: Skyrim", alt="Skyrim"), b(g=E + "Q2", gLabel="Q2"),
                                 b(c=E + "Q3", cLabel="id Software")])
    assert out["names"] == ["The Elder Scrolls V: Skyrim", "Skyrim"] and out["companies"] == ["id Software"]


def test_bad_ids_never_reach_a_query():
    assert related.members("franchise", "Q1 } DELETE") == {"names": [], "companies": []}
    assert related.about("x") == {}


def test_store_platforms_and_merge():
    assert storesearch.map_platform("PlayStation 5") == "PS5" and storesearch.map_platform("Nintendo Switch 2") == "Switch 2"
    assert storesearch.map_platform("PC (Microsoft Windows)") == "Steam" and storesearch.map_platform("Xbox Series X|S") == ""
    m = storesearch.merge([{"name": "Hades II", "source": "Steam", "platforms": ["Steam"], "release": "", "coming": True}],
                          [{"name": "Hades II", "source": "IGDB", "platforms": ["Switch", "Steam"], "release": "2025-09-25", "coming": False}])
    assert len(m) == 1 and m[0]["platforms"] == ["Steam", "Switch"] and m[0]["sources"] == ["Steam", "IGDB"] and m[0]["release"] == "2025-09-25"
    assert storesearch.search("a") == {"items": []}
