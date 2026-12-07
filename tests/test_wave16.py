"""2.2 (Wave 16): finding EmuDeck and its games, matching ROMs to your library, building the emulator's command (no shell,
only files inside the roms folder), the play log that feeds the Play timeline and how it syncs, start dates, and the
tray's Now playing line."""
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import emu  # noqa: E402
import store  # noqa: E402
import tray  # noqa: E402


def touch(p, text=""):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    return p


def test_settings_files_name_the_emulation_folder():
    assert emu.path_from_settings('emulationPath="/run/media/mmcblk0p1/Emulation"\nromsPath=x') == "/run/media/mmcblk0p1/Emulation"
    assert emu.path_from_settings("$emulationPath='D:\\Emulation'").endswith("Emulation")
    assert emu.path_from_settings("emulationPath=$HOME/Emulation") == os.path.join(emu.HOME, "Emulation")
    assert emu.path_from_settings("nothing here") is None


def test_rom_names_lose_their_tags():
    assert emu.clean_name("Shadow of the Colossus (USA) [!]") == "Shadow of the Colossus"
    assert emu.clean_name("Metal Gear Solid (USA) (Disc 1) (v1.1)") == "Metal Gear Solid"
    assert emu.clean_name("Legend of Dragoon, The (Europe)") == "The Legend of Dragoon"
    assert emu.clean_name("SLUS-20946.Shadow of the Colossus") == "Shadow of the Colossus"
    assert emu.clean_name("Ratchet_&_Clank") == "Ratchet & Clank"


def test_folder_and_root_detection(tmp_path):
    root = tmp_path / "Emulation"
    (root / "roms").mkdir(parents=True)
    assert emu.as_root(str(root)) == str(root)
    assert emu.as_root(str(root / "roms")) == str(root)
    assert emu.as_root(str(tmp_path)) is None
    assert emu.find_root(str(tmp_path))["error"]
    assert emu.find_root(str(root))["root"] == str(root)


def test_scan_counts_each_game_once(tmp_path):
    roms = tmp_path / "Emulation" / "roms"
    ps1 = roms / "psx"
    touch(str(ps1 / "Metal Gear Solid (USA) (Disc 1).chd"))
    touch(str(ps1 / "Metal Gear Solid (USA) (Disc 2).chd"))
    touch(str(ps1 / "Metal Gear Solid (USA).m3u"), "Metal Gear Solid (USA) (Disc 1).chd\nMetal Gear Solid (USA) (Disc 2).chd\n")
    touch(str(ps1 / "Crash Bandicoot (USA).cue"))
    touch(str(ps1 / "Crash Bandicoot (USA).bin"))
    touch(str(roms / "ps2" / "Shadow of the Colossus (USA).iso"))
    touch(str(roms / "ps2" / "Shadow of the Colossus (USA).chd"))      # a second copy of the same game: one entry
    touch(str(roms / "ps2" / "media" / "box" / "Ico.iso"))              # ES-DE's pictures folder isn't games
    touch(str(roms / "ps3" / "Demon's Souls (USA)" / "PS3_GAME" / "USRDIR" / "EBOOT.BIN"))
    touch(str(roms / "ps3" / "Demon's Souls (USA)" / "PS3_GAME" / "USRDIR" / "data.bin"))
    touch(str(roms / "unknownsystem" / "x.iso"))
    touch(str(roms / "psx" / "readme.txt"))
    got = {(r["system"], r["name"]): r for r in emu.scan_root(str(tmp_path / "Emulation"))}
    assert set(got) == {("psx", "Metal Gear Solid"), ("psx", "Crash Bandicoot"), ("ps2", "Shadow of the Colossus"), ("ps3", "Demon's Souls")}
    assert got[("psx", "Metal Gear Solid")]["rom"].endswith(".m3u")
    assert got[("psx", "Crash Bandicoot")]["rom"].endswith(".cue")
    assert got[("ps2", "Shadow of the Colossus")]["rom"].endswith(".chd")
    assert got[("ps3", "Demon's Souls")]["rom"].endswith("EBOOT.BIN")
    assert got[("psx", "Metal Gear Solid")]["platform"] == "PS1"


def test_matching_prefers_the_roms_own_platform():
    roms = [{"system": "ps2", "platform": "PS2", "label": "PlayStation 2", "name": "Shadow of the Colossus", "rom": "/r/a.iso"},
            {"system": "psx", "platform": "PS1", "label": "PlayStation", "name": "Ape Escape", "rom": "/r/b.chd"}]
    games = [{"name": "Shadow of the Colossus", "platform": "PS4", "status": "Completed"},
             {"name": "Shadow of the Colossus ", "platform": "PS2", "status": "Library"}]
    found, loose = emu.match(roms, games)
    assert list(found) == ["Shadow of the Colossus "]
    assert [r["name"] for r in loose] == ["Ape Escape"]
    # a wishlist entry only matches when nothing you own does
    found, _ = emu.match(roms[:1], [{"name": "Shadow of the Colossus", "platform": "PS2", "status": "Wishlist"},
                                    {"name": "Shadow of the Colossus", "platform": "Steam", "status": "Library"}])
    assert found["Shadow of the Colossus"][0]["system"] == "ps2"


def test_command_runs_emudeck_launcher_without_a_shell(tmp_path, monkeypatch):
    if emu.WIN:
        return
    monkeypatch.setattr(emu, "HOME", str(tmp_path))
    root = tmp_path / "Emulation"
    rom = touch(str(root / "roms" / "ps2" / "Ratchet & Clank; rm -rf ~ (USA).iso"))
    launcher = touch(str(tmp_path / ".config" / "EmuDeck" / "backend" / "tools" / "launchers" / "pcsx2-qt.sh"), "#!/bin/bash\n")
    os.chmod(launcher, os.stat(launcher).st_mode | stat.S_IXUSR)
    cmd, name = emu.command({"rom": rom, "system": "ps2", "label": "PlayStation 2"}, str(root))
    assert name == "PCSX2"
    assert cmd == ["/bin/bash", launcher, "-batch", "-fullscreen", "--", rom]      # the file name is one argument, never parsed
    # nothing outside the roms folder is ever started
    outside = touch(str(tmp_path / "evil.iso"))
    cmd, why = emu.command({"rom": outside, "system": "ps2"}, str(root))
    assert cmd is None and "Emulation folder" in why
    # no emulator set up: say so
    cmd, why = emu.command({"rom": touch(str(root / "roms" / "psp" / "x.iso")), "system": "psp", "label": "PSP"}, str(root))
    assert cmd is None and "No emulator for PSP" in why


def test_retroarch_needs_its_core(tmp_path, monkeypatch):
    if emu.WIN:
        return
    monkeypatch.setattr(emu, "HOME", str(tmp_path))
    root = tmp_path / "Emulation"
    rom = touch(str(root / "roms" / "gba" / "Golden Sun.gba"))
    touch(str(tmp_path / ".config" / "EmuDeck" / "backend" / "tools" / "launchers" / "retroarch.sh"))
    assert emu.command({"rom": rom, "system": "gba", "label": "Game Boy Advance"}, str(root))[0] is None
    core = touch(str(tmp_path / ".var" / "app" / "org.libretro.RetroArch" / "config" / "retroarch" / "cores" / "mgba_libretro.so"))
    cmd, _ = emu.command({"rom": rom, "system": "gba"}, str(root))
    assert cmd[-4:] == ["-f", "-L", core, rom]


def test_scan_reports_systems_and_loose_roms(tmp_path, monkeypatch):
    monkeypatch.setattr(emu, "HOME", str(tmp_path))
    root = tmp_path / "Emulation"
    touch(str(root / "roms" / "psx" / "Metal Gear Solid (USA).chd"))
    touch(str(root / "roms" / "psx" / "Ape Escape (USA).chd"))
    out = emu.scan([{"name": "Metal Gear Solid", "platform": "PS1", "status": "Library"}], str(root), force=True)
    assert out["root"] == str(root) and out["how"] == "folder"
    assert out["systems"]["psx"]["count"] == 2 and out["systems"]["psx"]["ready"] is False
    assert [i["game"] for i in out["items"]] == ["Metal Gear Solid"] and out["items"][0]["store"] == "emu"
    assert [r["name"] for r in out["loose"]] == ["Ape Escape"]


def test_play_log_syncs_per_device_and_rejects_junk():
    a, b = store.Store(tempfile.mkdtemp(), "pc"), store.Store(tempfile.mkdtemp(), "deck")
    a.log_add("2026-12-06", "Hades", 42.25, "PCSX2", 1796500000)
    b.log_add("2026-12-06", "Ico", 30, "PCSX2", 1796500000)
    a.merge(b.snapshot())
    b.merge(a.snapshot())
    assert sorted(e[1] for e in a.log()) == sorted(e[1] for e in b.log()) == ["Hades", "Ico"]
    # another device can't overwrite this device's own log, and junk is refused
    snap = b.snapshot()
    snap["meta"]["log:pc"] = {"v": [], "t": 10 ** 15, "d": "deck"}
    snap["meta"]["log:evil"] = {"v": [["not a day", "x", 5, "", 0]], "t": 10 ** 15, "d": "evil"}
    a.merge(snap)
    assert [e[1] for e in a.shared("log:pc")] == ["Hades"]
    assert a.shared("log:evil") is None
    assert store.valid_meta("log:x", [["2026-12-06", "Hades", 30, "You", 0]])
    assert not store.valid_meta("log:x", [["2026-12-06", "Hades", 99999, "You", 0]])
    assert not store.valid_meta("log:x", [["2026-12-06", "", 3, "You", 0]])


def test_start_date_stamps_on_playing_and_can_be_set():
    s = store.Store(tempfile.mkdtemp(), "pc")
    s.set_meta("imported", {"t": 1}, local=True)
    s.add("games", {"game": "Hades", "status": "Library"})
    row = s.read()["games"][0]
    assert row["started"] is None
    s.update("games", row["row"], "Hades", {"status": "Playing"})
    g = s.read()["games"][0]
    assert g["started"] == store.today()
    s.update("games", g["row"], "Hades", {"status": "Completed"})
    assert s.read()["games"][0]["started"] == store.today()        # finishing doesn't move the start
    s.update("games", g["row"], "Hades", {"started": "2025-01-02"}, force=["started"])
    assert s.read()["games"][0]["started"] == "2025-01-02"
    s.update("games", g["row"], "Hades", {"status": "Playing"})
    assert s.read()["games"][0]["started"] == "2025-01-02"         # a start you set stays
    assert "started" not in [h.lower() for h in s.headers["games"]]  # kept out of the sheet's columns


def test_tray_now_playing_line():
    assert tray.now_text({"game": "Ico", "since": 1000, "via": "PCSX2"}, t=1000 + 42 * 60) == "Ico · 42 min in PCSX2"
    assert tray.now_text({"game": "Hades", "since": 1, "via": "Steam"}, t=1 + 125 * 60) == "Hades · 2 h 05 min"
    assert tray.now_text(None, {"game": "Ico", "minutes": 95, "t": 0}, t=60) == "Last played Ico · 1 h 35 min"
    assert tray.now_text(None, {"game": "Ico", "minutes": 95, "t": 0}, t=7200) == ""


def test_qr_codes_are_images_a_page_can_draw():
    import main
    uri = main._qr("otpauth://totp/Masterlog?secret=ABCDEFGH")
    assert uri.startswith("data:image/svg+xml")
    import urllib.parse
    assert "xmlns" in urllib.parse.unquote(uri)       # without it, an <img> shows a broken picture (2.1)
