"""2.5.1: games you buy on Steam show up on the next sync. Luka's report (2026-12-30): "I bought games on Steam, but
Masterlog doesn't seem to pick them up". Steam was only asked every 30 minutes, the answer waited for every
achievement check, small new games were left out by Steam, and a bought wishlist game stayed on the wishlist."""
import os
import sys
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "..", "app"))
import accounts  # noqa: E402

OLD = {"appid": 10, "name": "Hades", "playtime_forever": 600, "has_community_visible_stats": True, "rtime_last_played": 1}
NEW = {"appid": 20, "name": "Hollow Knight: Silksong", "playtime_forever": 0}


class Vault(dict):
    def has(self, k):
        return bool(self.get(k))

    def set(self, k, v):
        self[k] = v


@pytest.fixture
def acc(tmp_path, monkeypatch):
    a = accounts.Accounts(str(tmp_path), Vault(steam={"key": "K", "sid": "1"}), {})
    a.owned = [OLD]
    monkeypatch.setattr(accounts.Steam, "owned", staticmethod(lambda key, sid: list(a.owned)))
    monkeypatch.setattr(accounts.Steam, "types", staticmethod(lambda ids: {i: 0 for i in ids}))
    monkeypatch.setattr(accounts.Steam, "achievements", staticmethod(lambda key, sid, appid: {"done": 1, "total": 4}))
    monkeypatch.setattr(accounts.Steam, "wishlist", staticmethod(lambda key, sid: []))
    monkeypatch.setattr(accounts.time, "sleep", lambda s: None)
    a.sync()
    a.mark_seen()
    return a


def names(items):
    return [i["name"] for i in items]


def row(name, status="Library", platform="Steam", n=2):
    return {"name": name, "status": status, "platform": platform, "row": n}


def test_steam_is_asked_for_small_new_games_too(monkeypatch):
    asked = []
    monkeypatch.setattr(accounts, "_http", lambda url, **k: asked.append(url) or {"response": {"games": []}})
    accounts.Steam.owned("K", "1")
    assert "skip_unvetted_apps=false" in asked[0]   # without it Steam leaves out games it's still "learning about"


def test_a_quick_check_finds_a_purchase(acc):
    acc.owned = [OLD, NEW]
    assert names(acc.match([row("Hades")])["new"]) == []
    assert acc.check_steam(gap=0) is True
    m = acc.match([row("Hades")])
    assert names(m["new"]) == ["Hollow Knight: Silksong"]
    assert m["facts"]["Hades"]["achievements"] == {"done": 1, "total": 4}   # what was known stays


def test_a_quick_check_rests_between_checks_and_survives_an_error(acc, monkeypatch):
    acc.owned = [OLD, NEW]
    assert acc.check_steam(gap=60) is False       # the full sync asked a moment ago
    assert acc.check_steam(gap=0) is True
    assert acc.check_steam(gap=0) is False        # nothing changed: nothing to redraw

    def down(key, sid):
        raise OSError("no internet")
    monkeypatch.setattr(accounts.Steam, "owned", staticmethod(down))
    assert acc.check_steam(gap=0) is False
    assert len(acc.state["sources"]["steam"]["games"]) == 2


def test_a_purchase_shows_before_the_achievement_checks_finish(acc, monkeypatch):
    acc.owned = [OLD, NEW]
    acc.state["ach"] = {}
    started, go = threading.Event(), threading.Event()

    def slow(key, sid, appid):
        started.set()
        go.wait(10)
        return {"done": 2, "total": 4}
    monkeypatch.setattr(accounts.Steam, "achievements", staticmethod(slow))
    t = threading.Thread(target=acc.sync)
    t.start()
    try:
        assert started.wait(10)
        assert names(acc.match([row("Hades")])["new"]) == ["Hollow Knight: Silksong"]
        # bought while the achievements were still being checked: the end of the sync doesn't lose it
        acc.owned = [OLD, NEW, {"appid": 30, "name": "Celeste", "playtime_forever": 0}]
        assert acc.check_steam(gap=0) is True
    finally:
        go.set()
        t.join(10)
    m = acc.match([row("Hades")])
    assert sorted(names(m["new"])) == ["Celeste", "Hollow Knight: Silksong"]
    assert m["facts"]["Hades"]["achievements"]["done"] == 2


def test_a_bought_wishlist_game_is_reported(acc):
    acc.owned = [OLD, NEW]
    acc.check_steam(gap=0)
    lib = [row("Hades"), row("Hollow Knight: Silksong", "Wishlist", "Steam", 3)]
    b = acc.match(lib)["bought"]
    assert [(x["game"], x["row"], x["move"]) for x in b] == [("Hollow Knight: Silksong", 3, True)]
    acc.mark_seen()      # also when you clicked past it before this update
    assert len(acc.match(lib)["bought"]) == 1
    lib[1] = row("Hollow Knight: Silksong", "Library", "Steam", 3)
    assert acc.match(lib)["bought"] == []        # moved: the answer isn't an old one


def test_wishlisted_for_another_platform_asks_and_only_when_it_is_new(acc):
    acc.owned = [OLD, NEW]
    acc.check_steam(gap=0)
    lib = [row("Hollow Knight: Silksong", "Wishlist", "PS5", 3), row("Hades", "Wishlist", "PS5", 4)]
    b = acc.match(lib)["bought"]
    assert [(x["game"], x["move"], x["platform"]) for x in b] == [("Hollow Knight: Silksong", False, "Steam")]


def test_an_edition_you_still_want_stays_on_the_wishlist(acc):
    # owning Hades for years doesn't mean you bought the edition you wish for
    assert acc.match([row("Hades Deluxe", "Wishlist")])["bought"] == []


def test_played_or_rented_is_not_bought(acc):
    acc.vault.set("psn", {"access": "x"})
    acc.vault.set("xbox", {"access": "x"})
    acc.state["sources"]["psn"] = {"games": [{"id": "psn:1", "name": "Stray", "platform": "PS5"}], "synced": 1}
    acc.state["sources"]["xbox"] = {"games": [{"id": "xbox:1", "name": "Starfield", "platform": "Xbox Series", "gamepass": True}], "synced": 1}
    assert acc.match([row("Stray", "Wishlist", "PS5"), row("Starfield", "Wishlist", "Xbox Series", 3)])["bought"] == []


def test_a_bought_game_leaves_the_steam_wishlist_suggestions(acc):
    acc.state["sources"]["steam"]["wishlist"] = [{"id": "steamwish:20", "appid": 20, "name": NEW["name"], "platform": "Steam"}]
    acc.owned = [OLD, NEW]
    acc.check_steam(gap=0)
    m = acc.match([row("Hades")])
    assert m["wishlist"] == [] and [n["id"] for n in m["new"]] == ["steam:20"]


def test_the_sync_button_checks_steam_first_then_every_account(monkeypatch):
    import main
    ran = threading.Event()
    calls = []
    fake = types.SimpleNamespace(check_steam=lambda gap: calls.append(gap) or True, sync=ran.set, running=False, full_t=0)
    api = types.SimpleNamespace(_accounts=fake, _facts_cache=(time.time(), {}))
    assert main.Api.accounts_nudge(api) is True
    assert calls == [60] and not ran.is_set() and api._facts_cache is None     # back in front: Steam only
    assert main.Api.accounts_nudge(api, True) is True
    assert ran.wait(5)
    ran.clear()
    fake.full_t = time.time()
    main.Api.accounts_nudge(api, True)
    assert not ran.wait(0.3)                                                    # every account was just checked
