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
    assert storesearch.map_platform("PC (Microsoft Windows)") == "Steam" and storesearch.map_platform("Xbox Series X|S") == "Xbox Series"
    assert storesearch.map_platform("Xbox One") == "Xbox One" and storesearch.map_platform("Xbox 360") == "Xbox 360"
    m = storesearch.merge([{"name": "Hades II", "source": "Steam", "platforms": ["Steam"], "release": "", "coming": True}],
                          [{"name": "Hades II", "source": "IGDB", "platforms": ["Switch", "Steam"], "release": "2025-09-25", "coming": False}])
    assert len(m) == 1 and m[0]["platforms"] == ["Steam", "Switch"] and m[0]["sources"] == ["Steam", "IGDB"] and m[0]["release"] == "2025-09-25"
    assert storesearch.search("a") == {"items": []}


def edge(a, b_, label, game=False, gone="", new="", newLabel=""):
    d = dict(a=E + a, b=E + b_, bLabel=label, bGame="true" if game else "false")
    if gone:
        d["bGone"] = gone
    if new:
        d.update(bNew=E + new, bNewLabel=newLabel)
    return d


def test_publisher_chain_stops_at_the_games_arm_and_is_current():
    # what Wikidata may still say: Bethesda Softworks › ZeniMax Media › Microsoft Gaming › Microsoft (› BlackRock as owner)
    up = related.parse_parents([b(**edge("Q310", "Q500", "ZeniMax Media", True)), b(**edge("Q500", "Q600", "Microsoft Gaming", True)),
                                b(**edge("Q600", "Q2283", "Microsoft")), b(**edge("Q2283", "Q900", "BlackRock"))])
    chain = related.chain_from("Q310", "Bethesda Softworks", up)
    assert [c["label"] for c in chain] == ["Xbox"]          # ZeniMax folded into Bethesda; Microsoft Gaming is Xbox again; no Microsoft


def test_chain_follows_wikidatas_own_replacements_and_skips_conglomerates():
    up = related.parse_parents([b(**edge("Q1", "Q2", "Old Studio Group", True, gone="2025-01-01T00:00:00Z", new="Q3", newLabel="Embracer Group")),
                                b(**edge("Q2", "Q4", "Sony Group Corporation"))])
    assert [c["label"] for c in related.chain_from("Q1", "Some Publisher", up)] == ["Embracer Group"]
    up = related.parse_parents([b(**edge("Q10", "Q11", "Sony Interactive Entertainment", True)), b(**edge("Q11", "Q12", "Sony Group Corporation"))])
    assert [c["label"] for c in related.chain_from("Q10", "Santa Monica Studio", up)] == ["Sony Interactive Entertainment"]


def test_regional_publishers_and_deprecated_statements_drop_out():
    P = "http://www.wikidata.org/ontology#"
    rows = [b(prop="P123", v=E + "Q310", vLabel="Bethesda Softworks", rank=P + "NormalRank", regional="false"),
            b(prop="P123", v=E + "Q11", vLabel="1C Company", rank=P + "NormalRank", regional="true"),
            b(prop="P178", v=E + "Q309", vLabel="Bethesda Game Studios", rank=P + "NormalRank", regional="false"),
            b(prop="P178", v=E + "Q12", vLabel="Wrong Studio", rank=P + "DeprecatedRank", regional="false")]
    out = related.parse_about(rows)
    assert [p["label"] for p in out["publishers"]] == ["Bethesda Softworks"]
    assert [d["label"] for d in out["developers"]] == ["Bethesda Game Studios"]
