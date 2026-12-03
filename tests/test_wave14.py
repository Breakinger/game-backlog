"""Masterlog 2.0 (Wave 14): price alerts, reading recaps, launchers, versioning."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import alerts  # noqa: E402


def test_alert_hits_at_or_under_target_in_any_currency():
    games = {"A": {"steam": {"final": 30.0, "currency": "EUR"}, "stores": {"deals": [{"store": "GOG", "price": 19.99}]}},
             "B": {"steam": {"final": 50.0, "currency": "USD"}}}
    rates = {"USD": 2.7, "EUR": 3.0}
    hits, out = alerts.check({"A": {"price": 20, "cur": "USD"}, "B": {"price": 40, "cur": "USD"}}, games, rates, now=1000)
    assert [h["name"] for h in hits] == ["A"]
    assert hits[0]["store"] == "GOG" and hits[0]["new"]
    assert out["A"]["said"]["t"] == 1000
    # told once: the same price doesn't speak again the next hour, a lower one does
    again, _ = alerts.check(out, games, rates, now=4600)
    assert not again[0]["new"]
    games["A"]["stores"]["deals"][0]["price"] = 15.0
    lower, _ = alerts.check(out, games, rates, now=4700)
    assert lower[0]["new"]


def test_alert_in_gel_and_playstation_price_text():
    games = {"C": {"ps": {"final": "€24,99"}}}
    hits, _ = alerts.check({"C": {"price": 80, "cur": "GEL"}}, games, {"EUR": 3.0}, ps_cur="EUR")
    assert hits and hits[0]["price"] == 24.99 and hits[0]["store"] == "PlayStation Store"


def test_friends_view_matches_your_games_and_orders_online_first(tmp_path):
    import friends
    f = friends.Friends(str(tmp_path))
    f.data["steam"]["list"] = [{"id": "steam:1", "src": "steam", "name": "Zed", "state": "offline", "game": "", "seen": 1},
                               {"id": "steam:2", "src": "steam", "name": "Ana", "state": "playing", "game": "Hades", "seen": 2}]
    f.data["psn"]["list"] = [{"id": "psn:3", "src": "psn", "name": "Bo", "state": "online", "game": "", "seen": 0}]
    f.data["games"] = {"steam:1": {"names": ["HADES™", "Celeste"], "t": 1}, "psn:3": {"names": ["Hades"], "t": 1}, "steam:9": {"names": ["Hades"], "t": 1}}
    v = f.view(["Hades", "Doom"])
    assert [p["name"] for p in v["list"]] == ["Ana", "Bo", "Zed"]
    assert v["owners"] == {"Hades": [{"name": "Zed", "src": "steam", "how": "owns"}, {"name": "Bo", "src": "psn", "how": "played"}]}
    assert "games" not in f.data["steam"]["list"][0]      # the view doesn't change what's stored


def test_backup_writes_csv_and_json_and_keeps_eight(tmp_path):
    import zipfile, backup
    data = {"games": [{"name": "Hades", "status": "Completed", "beaten_on": ["PC"]}], "books": [{"name": "Dune", "author": "Frank Herbert"}]}
    for day in range(10):
        b = backup.make(str(tmp_path), data, {"goals": {}}, now=1_780_000_000 + day * 86400)
    assert len(backup.listing(str(tmp_path))) == 8
    with zipfile.ZipFile(b["path"]) as z:
        assert sorted(z.namelist()) == ["Books.csv", "Games.csv", "masterlog.json"]
        assert "Hades" in z.read("Games.csv").decode("utf-8-sig")
    assert not backup.due(str(tmp_path), now=1_780_000_000 + 10 * 86400)
