"""Xbox: the Microsoft Store catalog, Game Pass lists, the Xbox account's title history, and how they reach the
rest of Masterlog (matching, links, deals). Microsoft's answers are stood in; nothing goes online."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import accounts, art, deals, xbox


def sku(actions, price, msrp, end="9998-12-30T00:00:00.0000000Z", upsell=False, platforms=("Windows.Desktop", "Windows.Xbox")):
    return {"Actions": actions, "Remediations": [{"Type": "Upsell"}] if upsell else None,
            "OrderManagementData": {"Price": {"ListPrice": price, "MSRP": msrp, "CurrencyCode": "USD"}},
            "Conditions": {"EndDate": end, "ClientConditions": {"AllowedPlatforms": [{"PlatformName": p} for p in platforms]}}}


PRODUCT = {
    "ProductId": "9NKX70BBCDRN", "ProductType": "Game",
    "LocalizedProperties": [{"ProductTitle": "Forza Horizon 5 Standard Edition", "DeveloperName": "Playground Games", "PublisherName": "Xbox Game Studios",
                             "Images": [{"ImagePurpose": "Poster", "Uri": "//store-images.s-microsoft.com/image/poster"},
                                        {"ImagePurpose": "BoxArt", "Uri": "//store-images.s-microsoft.com/image/box"}]}],
    "MarketProperties": [{"OriginalReleaseDate": "2021-11-09T00:00:00.0000000Z",
                          "UsageData": [{"AggregateTimeSpan": "7Days", "AverageRating": 4.9, "RatingCount": 10},
                                        {"AggregateTimeSpan": "AllTime", "AverageRating": 4.66, "RatingCount": 120345}]}],
    "Properties": {"XboxConsoleGenCompatible": ["ConsoleGen8", "ConsoleGen9"]},
    "AlternateIds": [{"IdType": "XboxTitleId", "Value": "2030093255"}],
    "DisplaySkuAvailabilities": [{"Availabilities": [
        sku(["Details", "Purchase"], 0.0, 0.0, upsell=True),                               # the Game Pass member price: not the store's
        sku(["Details", "Purchase", "Browse"], 29.99, 59.99, end="2026-12-03T09:59:59.0000000Z")]}],
}


def test_store_product():
    p = xbox.parse_product(PRODUCT)
    assert p["title"] == "Forza Horizon 5 Standard Edition" and p["poster"] == "https://store-images.s-microsoft.com/image/poster"
    assert p["platforms"] == [xbox.SERIES, xbox.ONE, xbox.PC]
    assert p["price"]["final"] == 29.99 and p["price"]["initial"] == 59.99 and p["price"]["discount"] == 50 and p["price"]["ends"]
    assert p["rating"]["stars"] == 4.66 and p["rating"]["count"] == 120345
    assert p["release"] == "2021-11-09" and p["title_id"] == "2030093255"
    assert p["url"] == "https://www.xbox.com/en-US/games/store/x/9NKX70BBCDRN"
    full = dict(PRODUCT, DisplaySkuAvailabilities=[{"Availabilities": [sku(["Purchase"], 59.99, 59.99, platforms=("Windows.Desktop",))]}],
                Properties={})
    q = xbox.parse_product(full)
    assert q["price"]["discount"] == 0 and q["price"]["ends"] is None and q["platforms"] == [xbox.PC]


def test_find_prefers_the_exact_title_you_can_buy(monkeypatch):
    items = [dict(xbox.parse_product(PRODUCT), id="A", title="Forza Horizon 5", price=None),
             dict(xbox.parse_product(PRODUCT), id="B", title="Forza Horizon 5 Premium Edition"),
             dict(xbox.parse_product(PRODUCT), id="C", title="Forza Horizon 5 Deluxe Edition")]
    monkeypatch.setattr(xbox, "suggest", lambda q, market="US", limit=8: ["A", "B", "C"])
    monkeypatch.setattr(xbox, "products", lambda ids, market="US": items)
    assert xbox.find("Forza Horizon 5")["id"] == "C"              # the exact one isn't for sale: the plainest edition that is
    items[0]["price"] = {"initial": 59.99, "final": 59.99}
    assert xbox.find("Forza Horizon 5")["id"] == "A"
    assert xbox.find("Halo Infinite") is None


def test_title_history():
    titles = [
        {"titleId": 1, "name": "Halo Infinite", "type": "Game", "devices": ["XboxSeries", "XboxOne", "PC"], "productId": "9PP5G1F0C2B6",
         "displayImage": "//store-images.s-microsoft.com/x", "titleHistory": {"lastTimePlayed": "2026-11-20T10:00:00.000Z"},
         "achievement": {"currentAchievements": 119, "totalAchievements": 119, "currentGamerscore": 1600, "totalGamerscore": 1600},
         "gamePass": {"isGamePass": True}},
        {"titleId": 2, "name": "Fable II", "type": "Game", "devices": ["Xbox360"], "achievement": {"currentAchievements": 10, "totalAchievements": 50}},
        {"titleId": 3, "name": "Netflix", "type": "App", "devices": ["XboxOne"]},
        {"titleId": 4, "name": "Gears 5 for Windows 10", "type": "Game", "devices": ["XboxSeries"]},
    ]
    out = xbox.parse_titles(titles, {"1": 3000})
    assert [o["name"] for o in out] == ["Halo Infinite", "Fable II", "Gears 5"]          # apps left out, store suffixes cleaned
    h = out[0]
    assert h["platform"] == xbox.PC and h["minutes"] == 3000 and h["complete"] and h["gamepass"] and h["product_id"] == "9PP5G1F0C2B6"
    assert h["achievements"] == {"done": 119, "total": 119, "gamerscore": 1600, "gamerscore_total": 1600}
    assert out[1]["platform"] == xbox.X360 and not out[1]["complete"] and out[2]["platform"] == xbox.SERIES and out[2]["achievements"] is None


def test_game_pass_lookup():
    data = {"games": {"forza horizon 5 standard edition": {"id": "X", "title": "Forza Horizon 5 Standard Edition", "console": True, "pc": True, "leaving": False},
                      "hades": {"id": "Y", "title": "Hades", "console": True, "pc": False, "leaving": True}}}
    assert xbox.GamePass.lookup(data, "Hades")["leaving"]
    assert xbox.GamePass.lookup(data, "Forza Horizon 5", art.same_title)["id"] == "X"
    assert xbox.GamePass.lookup(data, "Hades II", art.same_title) is None and xbox.GamePass.lookup(None, "Hades") is None


class Vault(dict):
    def has(self, k): return bool(self.get(k))
    def set(self, k, v): self[k] = v


def test_xbox_account_matches_your_rows():
    d = tempfile.mkdtemp()
    a = accounts.Accounts(d, Vault(xbox={"refresh": "r"}), {})
    a.state["sources"]["xbox"] = {"who": "Gamer", "synced": time.time(), "games": xbox.parse_titles([
        {"titleId": 1, "name": "Halo Infinite", "type": "Game", "devices": ["XboxSeries", "PC"], "productId": "9PP5G1F0C2B6",
         "achievement": {"currentAchievements": 5, "totalAchievements": 119, "currentGamerscore": 90, "totalGamerscore": 1600}},
        {"titleId": 2, "name": "Pentiment", "type": "Game", "devices": ["XboxSeries", "PC"]}])}
    m = a.match([{"name": "Halo Infinite", "platform": "Xbox Series"}, {"name": "Halo Infinite", "platform": "Steam"}])
    f = m["facts"]["Halo Infinite"]
    assert f["sources"] == ["xbox"] and f["xbox_id"] == "9PP5G1F0C2B6" and f["achievements"]["gamerscore"] == 90
    assert [c["name"] for c in m["candidates"]] == ["Pentiment"] and m["candidates"][0]["platform"] == xbox.PC
    assert a.status()["xbox"]["linked"] and not a.status()["xbox"]["pending"]


def test_links_and_deal_labels():
    owned = art.links_for({"name": "Halo Infinite", "platform": "Xbox PC", "status": "Library"}, xbox_id="9PP5G1F0C2B6",
                          gamepass={"console": True, "pc": True, "leaving": True, "id": "9PP5G1F0C2B6"})
    assert owned[0]["label"] == "Play in the Xbox app" and owned[0]["primary"] and owned[0]["url"].startswith("msxbox://")
    assert any(l["label"] == "On Game Pass (console and PC), leaving soon" for l in owned)
    wish = art.links_for({"name": "Fable", "platform": "Xbox Series", "status": "Wishlist"})
    assert wish[0]["label"] == "Xbox store page" and "search/results/games?q=Fable" in wish[0]["url"] and wish[0]["primary"]
    assert deals.physical_links("Fable", "Xbox Series")[0]["url"].endswith("Fable+Xbox+Series+X")
    assert art.plat_group("Xbox One") == art.plat_group("Xbox PC") == "xbox"


def test_sign_in_errors_are_plain_english(monkeypatch):
    monkeypatch.setattr(xbox.XboxLive, "_form", classmethod(lambda cls, url, form: {"error": "authorization_pending"}))
    assert xbox.XboxLive.poll("dev") is None
    monkeypatch.setattr(xbox.XboxLive, "_form", classmethod(lambda cls, url, form: {"error": "expired_token"}))
    try:
        xbox.XboxLive.poll("dev")
        assert False
    except xbox.XboxLive.SignInError as e:
        assert "ran out of time" in str(e)
