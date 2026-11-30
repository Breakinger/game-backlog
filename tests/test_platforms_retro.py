"""PS1, PS3, GameCube, Wii and Wii U: how the back end treats them (PSN trophy lists, store search, covers, links,
used-disc prices). Nothing goes online."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import accounts, art, deals, info, storesearch


def test_psn_trophy_platform():
    p = accounts._ps_trophy_platform
    assert p("PS3") == "PS3" and p("PS3,PSVITA") == "PS3"
    assert p("PS4") == "PS4" and p("PS4,PS5") == "PS5" and p("PS5") == "PS5"
    assert p("PSVITA") == "PS4" and p("") == "PS4"   # as before
    assert accounts._clean_ps_name("Demon's Souls (PS3)") == "Demon's Souls"
    assert accounts._clean_ps_name("Ratchet & Clank PS3 Trophies") == "Ratchet & Clank"


class Vault(dict):
    def has(self, k): return bool(self.get(k))
    def set(self, k, v): self[k] = v


def test_psn_brings_in_ps3_games():
    a = accounts.Accounts(tempfile.mkdtemp(), Vault(psn={"refresh": "r", "refresh_until": time.time() + 3600}), {})
    a.state["sources"]["psn"] = {"who": "Player", "synced": time.time(), "games": [
        {"id": "psn:NPWR1", "name": "Uncharted 2: Among Thieves", "platform": "PS3", "minutes": 0,
         "trophies": {"progress": 40, "platinum": False, "has_platinum": True}},
        {"id": "psn:NPWR2", "name": "Demon's Souls", "platform": "PS3", "minutes": 0}]}
    m = a.match([{"name": "Uncharted 2: Among Thieves", "platform": "PS3"}])
    assert m["facts"]["Uncharted 2: Among Thieves"]["copies"][0]["platform"] == "PS3"
    assert m["facts"]["Uncharted 2: Among Thieves"]["trophies"]["progress"] == 40
    assert [(c["name"], c["platform"]) for c in m["candidates"]] == [("Demon's Souls", "PS3")]


def test_store_search_platforms():
    m = storesearch.map_platform
    assert m("PlayStation 3") == "PS3" and m("PlayStation") == "PS1" and m("PlayStation 2") == "PS2"
    assert m("Wii U") == "Wii U" and m("Wii") == "Wii" and m("Nintendo GameCube") == "GameCube"
    assert m("PlayStation 4") == "PS4" and m("Nintendo Switch") == "Switch"


def test_covers_and_links():
    assert art.plat_group("PS3") == "ps" and art.plat_group("PS1") == "ps"
    assert all(art.plat_group(p) == "nin" for p in ("Wii U", "Wii", "GameCube"))
    for plat in ("PS3", "PS1"):
        links = art.links_for({"name": "Ape Escape", "platform": plat, "status": "Library"})
        assert links[0]["label"] == f"PlayStation Store ({plat} Classics)" and links[0]["primary"]
    assert [l["label"] for l in art.links_for({"name": "Metroid Prime", "platform": "GameCube", "status": "Library"})] == ["HowLongToBeat"]


def test_used_discs_and_scores():
    for plat in ("PS3", "PS1", "Wii U", "Wii", "GameCube"):
        assert deals.PHYSICAL_LABEL[plat] and plat in deals.RETRO
        assert deals.physical_links("Metroid Prime", plat)
    assert info.MC_PLATFORM["PS1"] == "PlayStation" and info.MC_PLATFORM["GameCube"] == "GameCube"
