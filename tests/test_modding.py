"""2.3 Modding back end: finding mod managers, Play modded commands (Mod Organizer, Vortex, r2modman, Prism), site
icons, name matching, and the popular modpack lists (with stand-in answers, nothing fetched)."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import modding  # noqa: E402


MO2_INI = r"""[General]
gameName=Skyrim Special Edition
selected_executable=1

[customExecutables]
size=3
1\title=SKSE
1\binary=C:/Games/Skyrim/skse64_loader.exe
2\title=LOOT
2\binary=C:/Tools/LOOT/LOOT.exe
3\title=Skyrim Special Edition
3\binary=C:/Games/Skyrim/SkyrimSE.exe
"""


def test_mo2_executables_and_pick():
    exes = modding.mo2_executables(MO2_INI)
    assert [e["title"] for e in exes] == ["SKSE", "LOOT", "Skyrim Special Edition"]
    assert modding.mo2_pick(MO2_INI) == "LOOT"                 # the one picked in Mod Organizer (0-based)
    assert modding.mo2_pick(MO2_INI.replace("selected_executable=1\n", "")) == "SKSE"   # else the script extender
    assert modding.mo2_pick("[General]\n") is None


def test_mo2_command_portable_and_global(tmp_path):
    inst = tmp_path / "Lorerim"
    (inst / "profiles" / "Lorerim").mkdir(parents=True)
    (inst / "ModOrganizer.ini").write_text(MO2_INI.replace("selected_executable=1\n", ""))
    (inst / "ModOrganizer.exe").write_text("x")
    cmd, label = modding.mo2_command(str(inst / "profiles" / "Lorerim"))
    assert cmd == [str(inst / "ModOrganizer.exe"), "-p", "Lorerim", "moshortcut://:SKSE"] and label == "SKSE"
    os.remove(inst / "ModOrganizer.exe")
    exe = tmp_path / "MO2" / "ModOrganizer.exe"
    exe.parent.mkdir()
    exe.write_text("x")
    cmd, _ = modding.mo2_command(str(inst / "profiles" / "Lorerim"), str(exe))
    assert cmd == [str(exe), "-p", "Lorerim", "moshortcut://Lorerim:SKSE"]
    cmd, why = modding.mo2_command(str(inst / "profiles" / "Lorerim"), None)
    assert cmd is None and "couldn't find Mod Organizer" in why


def test_vortex_starter_primary_tool_then_loader(tmp_path):
    game = tmp_path / "Skyrim"
    game.mkdir()
    (game / "skse64_loader.exe").write_text("x")
    (game / "SkyrimSE.exe").write_text("x")
    state = {"settings": {"gameMode": {"discovered": {"skyrimse": {"path": str(game), "tools": {"skse64": {"path": str(game / "skse64_loader.exe"), "name": "SKSE64"}}}}},
                          "interface": {"primaryTool": {"skyrimse": "skse64"}}}}
    assert modding.vortex_starter(state, "skyrimse") == (str(game / "skse64_loader.exe"), "SKSE64")
    state["settings"]["interface"]["primaryTool"] = {}
    assert modding.vortex_starter(state, "skyrimse") == (str(game / "skse64_loader.exe"), "SKSE")
    assert modding.vortex_starter({}, "skyrimse") == (None, None)
    assert modding.loader_in(str(game)) == (str(game / "skse64_loader.exe"), "SKSE")


def test_bepinex_args(tmp_path):
    prof = tmp_path / "LethalCompany" / "profiles" / "Friends"
    assert modding.bepinex_args(str(prof)) is None
    (prof / "BepInEx" / "core").mkdir(parents=True)
    (prof / "BepInEx" / "core" / "BepInEx.Preloader.dll").write_text("x")
    args = modding.bepinex_args(str(prof))
    assert args[:4] == ["--doorstop-enable", "true", "--doorstop-target", str(prof / "BepInEx" / "core" / "BepInEx.Preloader.dll")]
    assert "--doorstop-target-assembly" in args


def test_exe_from_command():
    assert modding.exe_from_command('"C:\\Program Files\\Vortex\\Vortex.exe" -d "%1"') == "C:\\Program Files\\Vortex\\Vortex.exe"
    assert modding.exe_from_command("C:\\MO2\\nxmhandler.exe %1") == "C:\\MO2\\nxmhandler.exe"
    assert modding.exe_from_command("") == ""


def test_portable_hits(tmp_path):
    (tmp_path / "Lorerim").mkdir()
    (tmp_path / "Lorerim" / "ModOrganizer.exe").write_text("x")
    (tmp_path / "Modding" / "Nolvus").mkdir(parents=True)
    (tmp_path / "Modding" / "Nolvus" / "ModOrganizer.exe").write_text("x")
    (tmp_path / "Windows" / "x").mkdir(parents=True)
    (tmp_path / "Windows" / "x" / "ModOrganizer.exe").write_text("x")      # system folders are skipped
    hits = modding.portable_hits(("ModOrganizer.exe",), [str(tmp_path)])
    assert sorted(os.path.relpath(h, tmp_path) for h in hits) == sorted([os.path.join("Lorerim", "ModOrganizer.exe"), os.path.join("Modding", "Nolvus", "ModOrganizer.exe")])


def test_portable_mo2_profiles(tmp_path):
    inst = tmp_path / "Lorerim"
    (inst / "profiles" / "Lorerim").mkdir(parents=True)
    (inst / "ModOrganizer.ini").write_text(MO2_INI)
    (inst / "profiles" / "Lorerim" / "modlist.txt").write_text("+A\n+B\n-C\n*D\n")
    out = modding.portable_mo2([str(inst / "ModOrganizer.exe")])
    assert out[0]["game"] == "Skyrim Special Edition" and out[0]["mods"] == 2 and out[0]["manager"] == "Mod Organizer 2"


def test_owned_match():
    owned = ["The Elder Scrolls V: Skyrim Special Edition", "Fallout 4", "The Witcher 3: Wild Hunt – Complete Edition", "Lethal Company"]
    assert modding.owned_match("Skyrim Special Edition", owned) == owned[0]
    assert modding.owned_match("The Witcher 3: Wild Hunt", owned) == owned[2]
    assert modding.owned_match("Fallout: New Vegas", owned) is None
    assert modding.owned_match("", owned) is None


def test_site_links():
    links = modding.site_links("Lethal Company", appid="1966720", thunder="lethal-company")
    ids = [x["id"] for x in links]
    assert ids[:3] == ["nexus", "workshop", "thunderstore"] and "gamebanana" in ids and "modio" in ids
    assert links[1]["url"] == "https://steamcommunity.com/app/1966720/workshop/"
    assert "modrinth" in [x["id"] for x in modding.site_links("Minecraft")]


def test_page_icon_urls_biggest_first():
    page = '<link rel="icon" href="/fav-32.png" sizes="32x32"><link rel="apple-touch-icon" href="/touch.png"><link rel="mask-icon" href="/m.svg"><link rel="icon" sizes="192x192" href="https://cdn.x/192.png">'
    assert modding.page_icon_urls(page, "https://site.example/a/") == ["https://cdn.x/192.png", "https://site.example/touch.png", "https://site.example/fav-32.png"]


def test_icons_cache(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(modding, "fetch_icon", lambda src: calls.append(src) or "data:image/png;base64,AA==")
    ic = modding.Icons(str(tmp_path))
    assert ic.get("tool:vortex", "https://x") == "data:image/png;base64,AA=="
    assert ic.get("tool:vortex", "https://x") == "data:image/png;base64,AA=="
    assert calls == ["https://x"]


def test_wabbajack_lists_skip_nsfw_and_utility():
    repos = {"wj-utility": "https://u", "main": "https://m"}
    lists = {"https://m": [{"title": "Lorerim", "game": "SkyrimSpecialEdition", "description": "RPG", "author": "Ognimrod", "nsfw": False,
                            "links": {"image": "https://img", "readme": "https://readme"}, "download_metadata": {"SizeOfInstalledFiles": 9e10, "NumberOfArchives": 4000}},
                           {"title": "Spicy", "game": "SkyrimSpecialEdition", "nsfw": True}, {"title": "Tool", "game": "SkyrimSpecialEdition", "utility_list": True}]}
    out = modding.wabbajack_lists(repos, fetch=lambda u, *a, **k: lists[u])
    assert [x["name"] for x in out] == ["Lorerim"] and out[0]["game_id"] == "skyrimspecialedition" and out[0]["mods"] == 4000


def test_nexus_thunderstore_modrinth_parsers():
    nx = {"data": {"collectionsV2": {"nodes": [{"name": "Gate To Sovngarde", "slug": "qdurkx", "summary": "Big", "endorsements": 19994, "tileImage": {"url": "https://t"},
                                                "user": {"name": "x"}, "latestPublishedRevision": {"modCount": 1970, "totalSize": "1000"}, "game": {"name": "Skyrim Special Edition"}}]}}}
    sent = []
    out = modding.nexus_collections("skyrimspecialedition", fetch=lambda u, data=None, headers=None: sent.append(json.loads(data)) or nx)
    assert out[0]["url"] == "https://www.nexusmods.com/games/skyrimspecialedition/collections/qdurkx" and out[0]["mods"] == 1970
    assert sent[0]["variables"] == {"d": "skyrimspecialedition"} and "adultContent" in sent[0]["query"]

    def ts(u, *a, **k):
        if u.endswith("/filters/"):
            return {"package_categories": [{"id": "658", "slug": "mods"}, {"id": "659", "slug": "modpacks"}]}
        assert "included_categories=659" in u
        return {"results": [{"name": "Friends_Pack", "namespace": "me", "description": "d", "icon_url": "https://i", "download_count": 5, "is_nsfw": False}]}
    out = modding.thunderstore_packs("lethal-company", "Lethal Company", fetch=ts)
    assert out[0]["name"] == "Friends Pack" and out[0]["url"] == "https://thunderstore.io/c/lethal-company/p/me/Friends_Pack/"
    mr = modding.modrinth_packs(fetch=lambda u, *a, **k: {"hits": [{"title": "Fabulously Optimized", "slug": "fabulously-optimized", "downloads": 9}]})
    assert mr[0]["url"] == "https://modrinth.com/modpack/fabulously-optimized"


def test_emulator_catalog_covers_emudeck():
    keys = [e[0] for e in modding.EMUDECK]
    assert len(keys) == 25 and len(set(keys)) == 25
    for k in keys:
        assert k in modding.emu.EMULATORS or k in modding.EXTRA, k
    assert all("installed" in x for x in modding.emulators(None))


def test_tools_for_this_os():
    out = modding.scan_tools({}, [{"id": "c1", "name": "Deadlock Mod Manager", "path": "/nope/dmm.exe", "games": ["Deadlock"]}])
    ids = [t["id"] for t in out["tools"]]
    if not modding.WIN:
        assert "vortex" not in ids and "prism" in ids
    mine = out["tools"][-1]
    assert mine["custom"] and not mine["installed"] and mine["games"] == ["Deadlock"]


def test_icon_falls_back_to_favicon_service_when_a_site_turns_apps_away(monkeypatch):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    asked = []

    def fake_get(url, accept="*/*", limit=0, timeout=0):
        asked.append(url)
        if "nexusmods.com" in url and "google" not in url:
            raise modding.urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
        return png, "image/png", url
    monkeypatch.setattr(modding, "_get", fake_get)
    uri = modding.fetch_icon("https://www.nexusmods.com")
    assert uri and uri.startswith("data:image/png")
    assert "domain=www.nexusmods.com" in asked[-1] and asked[-1].startswith("https://www.google.com/s2/favicons?")
    assert modding.icon_source("emudeck", None).endswith("/EmuDeck?s=256")      # EmuDeck's own logo, not a person's
