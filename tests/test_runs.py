"""Reruns in the Playthroughs tab, and the filter that keeps non-games out of library imports."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import sheet, accounts

H = ["Game", "Run #", "Platform", "Play on", "Modded", "With DLC", "100% / Plat", "✓ Finished", "Finished on", "Hours", "Notes",
     "Run type", "Run status", "Priority", "Run for"]


def test_runs_with_and_without_the_new_columns():
    rows = [(2, ["Elden Ring", "Run 2", "", "", "FALSE", "FALSE", "FALSE", "TRUE", "✓  2024-03-02", "", "", "", "", "", ""]),
            (3, ["Skyrim", "Run 2", "Steam", "PC", "TRUE", "TRUE", "FALSE", "FALSE", "", "40", "", "", "", "", ""]),
            (4, ["Elden Ring", "Run 3", "Steam", "PC", "FALSE", "TRUE", "FALSE", "FALSE", "", "", "", "Expansion", "Planned", "High", "Shadow of the Erdtree"])]
    p = sheet.parse_playthroughs(H, rows)
    assert (p[0]["kind"], p[0]["state"]) == ("Vanilla", "Finished")     # older row: worked out from its boxes
    assert (p[1]["kind"], p[1]["state"]) == ("Modded", "Playing")
    assert (p[2]["kind"], p[2]["state"], p[2]["priority"], p[2]["run_for"]) == ("Expansion", "Planned", "High", "Shadow of the Erdtree")
    old = sheet.parse_playthroughs(H[:11], [(2, rows[0][1][:11])])      # a sheet without the new columns
    assert old[0]["kind"] == "Vanilla" and old[0]["state"] == "Finished"


def test_fields_map_to_the_new_headers():
    c = sheet.ScriptClient("https://script.google.com/macros/s/x/exec")
    c.headers["plays"] = H
    assert c._to_headers("plays", {"kind": "Modded", "state": "Planned", "priority": "Low", "run_for": "Lorerim"}) == \
        {"Run type": "Modded", "Run status": "Planned", "Priority": "Low", "Run for": "Lorerim"}


def test_only_games_are_imported():
    for n in ["Hades II Original Soundtrack", "Counter-Strike 2 Dedicated Server", "Source SDK", "Skyrim Creation Kit",
              "Cyberpunk 2077 Artbook", "Wallpaper Engine", "Steamworks Common Redistributables", "Cities: Skylines - Season Pass", "Factorio Demo"]:
        assert not accounts.is_game_name(n), n
    for n in ["Elden Ring", "Server Quest", "Tools Up!", "Comix Zone", "No Man's Sky", "Hollow Knight: Silksong"]:
        assert accounts.is_game_name(n), n
