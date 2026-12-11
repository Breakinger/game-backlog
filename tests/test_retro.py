"""2.4 Retro Bay back end: reading PS2/PS1 disc images, putting games on an OPL drive with covers, OPL per-game GSM and
widescreen settings, the ESR patch, POPStarter's VCD header, save backups, and the outside lists (PCSX2 names, Redump,
Steam Deck tests). All on synthetic images in a temp folder."""
import io
import json
import os
import struct
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import retro  # noqa: E402

S = 2048


def _dirrec(name, lba, size, is_dir=False):
    n = name.encode()
    ln = 33 + len(n) + (len(n) + 1) % 2
    r = bytearray(ln)
    r[0] = ln
    struct.pack_into("<I", r, 2, lba)
    struct.pack_into(">I", r, 6, lba)
    struct.pack_into("<I", r, 10, size)
    struct.pack_into(">I", r, 14, size)
    r[25] = 2 if is_dir else 0
    r[32] = len(n)
    r[33:33 + len(n)] = n
    return bytes(r)


def make_iso(path, cnf, sectors=200, udf=True, label="SLUS_203.12"):
    """A tiny ISO 9660 image with SYSTEM.CNF in its root, and the UDF marker a PS2 DVD has."""
    img = bytearray(sectors * S)
    pvd = bytearray(S)
    pvd[0], pvd[1:6], pvd[6] = 1, b"CD001", 1
    pvd[40:72] = label.ljust(32).encode()
    struct.pack_into("<I", pvd, 80, sectors)
    root = _dirrec("\x00", 18, S, True)
    pvd[156:156 + len(root)] = root
    img[16 * S:17 * S] = pvd
    img[17 * S:17 * S + 6] = b"\xffCD001"
    if udf:
        img[19 * S:19 * S + 6] = b"\x00NSR02"
        # the UDF descriptors ESR copies (34, 50): a tag with a CRC length
        for n in (34, 50):
            img[n * S:n * S + 2] = b"\x06\x00"
            img[n * S + 10:n * S + 12] = struct.pack("<H", 400)
            img[n * S + 24:n * S + 31] = b"\x00+NSR02"          # a Partition Descriptor's contents ID, as on real discs
            img[n * S + 200:n * S + 210] = b"descriptor"
    data = cnf.encode()
    d = _dirrec("\x00", 18, S, True) + _dirrec("\x01", 18, S, True) + _dirrec("SYSTEM.CNF;1", 20, len(data))
    img[18 * S:18 * S + len(d)] = d
    img[20 * S:20 * S + len(data)] = data
    with open(path, "wb") as f:
        f.write(img)
    return path


PS2_CNF = "BOOT2 = cdrom0:\\SLUS_203.12;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n"


@pytest.fixture
def drive(tmp_path, monkeypatch):
    root = str(tmp_path / "ps2") + os.sep
    os.makedirs(root)
    monkeypatch.setattr(retro, "volumes", lambda: [{"root": root, "letter": "", "optical": False, "system": False, "removable": True,
                                                    "label": "PS2", "fs": "EXFAT", "ready": True}])
    return root


def test_reads_a_ps2_dvd_image(tmp_path):
    p = make_iso(str(tmp_path / "dmc.iso"), PS2_CNF)
    info = retro.inspect(p)
    assert info["kind"] == "ps2" and info["startup"] == "SLUS_203.12" and info["serial"] == "SLUS-20312"
    assert info["udf"] and info["media"] == "DVD" and not info["patched"]


def test_cd_games_have_no_udf(tmp_path):
    p = make_iso(str(tmp_path / "cd.iso"), PS2_CNF, udf=False)
    info = retro.inspect(p)
    assert info["media"] == "CD" and not info["udf"]


def test_ps1_images_are_told_apart(tmp_path):
    p = make_iso(str(tmp_path / "ps1.iso"), "BOOT = cdrom:\\SCUS_944.26;1\r\nTCB = 4\r\n", udf=False)
    info = retro.inspect(p)
    assert info["kind"] == "ps1" and info["serial"] == "SCUS-94426"


def test_not_a_disc_image_says_so(tmp_path):
    p = tmp_path / "x.iso"
    p.write_bytes(b"\x00" * 40000)
    with pytest.raises(retro.RetroError):
        retro.inspect(str(p))


def test_install_puts_the_game_and_cover_where_opl_looks(tmp_path, drive):
    from PIL import Image
    src = make_iso(str(tmp_path / "Devil May Cry 2 (USA) (Disc 1).iso"), PS2_CNF)
    names = {"SLUS-20312": {"name": "Devil May Cry 2 [Disc 1 of 2]", "region": "NTSC-U", "compat": 5}}
    plan = retro.install_plan(src, drive, names)
    assert plan["file"] == "SLUS_203.12.Devil May Cry 2.iso" and plan["media"] == "DVD"
    job = retro.Job("install", plan["title"])
    buf = io.BytesIO()
    Image.new("RGB", (600, 900), (200, 30, 30)).save(buf, "PNG")
    retro.install(job, drive, plan, buf.getvalue())
    assert os.path.exists(os.path.join(drive, "DVD", plan["file"]))
    cov = os.path.join(drive, "ART", "SLUS_203.12_COV.png")
    assert Image.open(cov).size == (140, 200)
    scan = retro.scan_drive(drive, names, ["Devil May Cry 2"])
    g = scan["games"][0]
    assert g["title"] == "Devil May Cry 2" and g["library"] == "Devil May Cry 2" and g["cover"] and g["media"] == "DVD"


def test_fat32_refuses_files_over_4gb(tmp_path, drive, monkeypatch):
    src = make_iso(str(tmp_path / "big.iso"), PS2_CNF)
    monkeypatch.setattr(retro, "volumes", lambda: [{"root": drive, "fs": "FAT32", "optical": False, "system": False, "ready": True}])
    real = retro.inspect
    monkeypatch.setattr(retro, "inspect", lambda p: {**real(p), "size": 5 * retro.GB})
    monkeypatch.setattr(retro, "space", lambda r: {"total": 100 * retro.GB, "free": 90 * retro.GB})
    with pytest.raises(retro.RetroError, match="exFAT"):
        retro.install_plan(src, drive, {})


def test_not_enough_room(tmp_path, drive, monkeypatch):
    src = make_iso(str(tmp_path / "g.iso"), PS2_CNF)
    monkeypatch.setattr(retro, "space", lambda r: {"total": 1, "free": 1000})
    with pytest.raises(retro.RetroError, match="Not enough room"):
        retro.install_plan(src, drive, {})


def test_cancel_leaves_no_half_copy(tmp_path, drive):
    src = make_iso(str(tmp_path / "g.iso"), PS2_CNF)
    job = retro.Job("install", "x")
    job.cancel = True
    with pytest.raises(retro.RetroError):
        retro.copy_with_progress(job, src, os.path.join(drive, "g.iso"))
    assert not os.listdir(drive)


def test_gsm_settings_merge_into_opls_own_config(drive):
    os.makedirs(os.path.join(drive, "CFG"))
    with open(os.path.join(drive, "CFG", "SLUS_203.12.cfg"), "w") as f:
        f.write("$Compatibility=4\r\n$VMC_0=DMC\r\n")
    g = retro.set_gsm(drive, "SLUS_203.12", 8)
    assert g == {"on": True, "mode": 8, "label": "480p", "field_fix": False}
    cfg = retro.read_cfg(drive, "SLUS_203.12")
    assert cfg["$Compatibility"] == "4" and cfg["$VMC_0"] == "DMC"           # kept
    assert cfg["$GSMSource"] == "1" and cfg["$EnableGSM"] == "1" and cfg["$GSMVMode"] == "8"
    assert retro.next_gsm(8) == 9 and retro.next_gsm(10) is None and retro.next_gsm(None) == 8
    off = retro.set_gsm(drive, "SLUS_203.12", None)
    assert not off["on"] and "$GSMVMode" not in retro.read_cfg(drive, "SLUS_203.12")
    assert retro.suggested_gsm("PAL-M5") == 9 and retro.suggested_gsm("NTSC-U") == 8


def test_widescreen_fetches_the_cheat_file(drive):
    got = retro.set_widescreen(drive, "SLES_503.58", True, fetch=lambda u: b"\"Devil May Cry\"\nWidescreen\n20123456 00000001\n")
    assert got["on"] and os.path.exists(os.path.join(drive, "CHT", "SLES_503.58.cht"))
    cfg = retro.read_cfg(drive, "SLES_503.58")
    assert cfg["$EnableCheat"] == "1" and cfg["$CheatsSource"] == "1"
    with pytest.raises(retro.RetroError):
        retro.set_widescreen(drive, "SLUS_999.99", True, fetch=lambda u: (_ for _ in ()).throw(OSError("404")))


def test_esr_patch_matches_esrtool(tmp_path):
    p = make_iso(str(tmp_path / "e.iso"), PS2_CNF)
    before = open(p, "rb").read()
    assert retro.esr_patch(p) is True
    after = open(p, "rb").read()
    sec = lambda b, n: b[n * S:(n + 1) * S]
    assert sec(after, 14) == sec(before, 34) and sec(after, 15) == sec(before, 50)   # originals kept for unpatching
    s34 = sec(after, 34)
    assert s34[188] == 128 and s34[189] == 0
    assert struct.unpack_from("<H", s34, 8)[0] == retro._crc16(s34[16:16 + 400])
    assert s34[4] == (sum(s34[0:4]) + sum(s34[5:16])) & 0xFF
    assert sec(after, 128)[:4] == retro._esr_blob()[:4] and len(retro._esr_blob()) == 12 * S
    assert after[141 * S:] == before[141 * S:]
    assert retro.esr_patch(p) is False                                                # once only
    cd = make_iso(str(tmp_path / "cd.iso"), PS2_CNF, udf=False)
    with pytest.raises(retro.RetroError, match="CD games"):
        retro.esr_patch(cd)


def test_burn_presets_are_honest():
    pr = retro.presets()
    ps2 = pr["consoles"]["PS2"]["media"]
    assert ps2["DVD-R"]["status"] == "best" and ps2["DVD-R"]["burn"] == "esr"
    assert ps2["DVD-RW"]["status"] == "avoid" and ps2["BD-R"]["status"] == "no"
    assert all(v["status"] == "no" for v in pr["consoles"]["PS3"]["media"].values())
    for c in pr["consoles"].values():
        assert set(c["media"]) == set(retro.MEDIA)                                   # every disc type, every console
    dvd = {"udf": True, "raw": False, "size": 3 * retro.GB}
    assert retro.burn_ok("PS2", "DVD-R", dvd) == "esr"
    with pytest.raises(retro.RetroError, match="CD game"):
        retro.burn_ok("PS2", "DVD-R", {**dvd, "udf": False})
    with pytest.raises(retro.RetroError):
        retro.burn_ok("PS2", "DVD-RW", dvd)
    with pytest.raises(retro.RetroError, match="too big"):
        retro.burn_ok("PS2", "CD-R", {**dvd, "udf": False})


def test_burn_reads_windows_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(retro, "WIN", True)
    img = tmp_path / "x.iso"
    img.write_bytes(b"\x00" * (S * 100))

    class P:
        def __init__(self, args, **k):
            self.args = args
            self.stdout = iter(["M 18 2295104", "S 1385", "P 4 50 0 100 60", "P 5 100 0 100 0", "D"])
            self.returncode = 0

        def wait(self):
            return 0
    job = retro.Job("burn", "x")
    assert retro.burn(job, str(img), "E:\\", popen=P) == {"burned": True}
    assert job.done == job.total == 100

    class Bad(P):
        def __init__(self, args, **k):
            super().__init__(args)
            self.stdout = iter(["E NOTBLANK"])
            self.returncode = 5
    with pytest.raises(retro.RetroError, match="isn't blank"):
        retro.burn(retro.Job("burn", "x"), str(img), "E:\\", popen=Bad)


CUE = """FILE "Game.bin" BINARY
  TRACK 01 MODE2/2352
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    INDEX 00 01:00:00
    INDEX 01 01:02:00
"""


def test_vcd_header_is_cue2pops_shaped(tmp_path):
    tracks, pre, post = retro.parse_cue(CUE)
    assert [t["mode"] for t in tracks] == ["MODE2/2352", "AUDIO"]
    size = 6000 * retro.RAW
    h, cdrwin = retro.vcd_header(tracks, pre, post, size)
    assert len(h) == 0x100000 and not cdrwin
    assert h[0:3] == b"\x41\x00\xa0" and h[7] == 1 and h[8] == 0x20
    assert h[12] == 0xA1 and h[17] == 0x02 and h[10] == 0x01           # two tracks, the last is audio
    assert h[22] == 0xA2 and bytes(h[27:30]) == bytes(retro._msf(6000 + 150))
    assert h[30] == 0x41 and h[32] == 0x01 and bytes(h[37:40]) == b"\x00\x02\x00"   # track 1 INDEX 01 at 00:02:00
    assert h[40] == 0x01 and h[42] == 0x02 and bytes(h[43:46]) == b"\x01\x02\x00" and bytes(h[47:50]) == b"\x01\x04\x00"
    assert h[1024:1028] == b"\x6b\x48\x6e\x20" and struct.unpack_from("<I", h, 1032)[0] == 6000
    with pytest.raises(retro.RetroError):
        retro.parse_cue(CUE.replace("MODE2/2352", "MODE1/2048"))
    with pytest.raises(retro.RetroError):
        retro.parse_cue(CUE + 'FILE "Game (Track 2).bin" BINARY\n')


def test_cue_to_vcd_and_pops_layout(tmp_path, drive):
    (tmp_path / "Game.bin").write_bytes(b"\x01" * (retro.RAW * 300))
    cue = tmp_path / "Game.cue"
    cue.write_text(CUE.replace("01:00:00", "00:03:00").replace("01:02:00", "00:03:10"))
    with pytest.raises(retro.RetroError, match="POPStarter"):
        retro.install_ps1(retro.Job("ps1", "x"), str(cue), drive, "Ape Escape")
    elf, pak = tmp_path / "POPSTARTER.ELF", tmp_path / "POPS_IOX.PAK"
    elf.write_bytes(b"\x7fELF" + b"\x00" * 100)
    pak.write_bytes(b"pak")
    retro.pops_setup(drive, str(elf), str(pak))
    r = retro.install_ps1(retro.Job("ps1", "x"), str(cue), drive, "Ape Escape")
    vcd = os.path.join(drive, "POPS", "APE ESCAPE.VCD")
    assert r["file"] == "APE ESCAPE.VCD" and os.path.getsize(vcd) == 0x100000 + retro.RAW * 300
    assert os.path.isdir(os.path.join(drive, "POPS", "APE ESCAPE"))
    app = os.path.join(drive, "APPS", "PS1 APE ESCAPE")
    assert open(os.path.join(app, "title.cfg")).read() == "title=Ape Escape\nboot=XX.APE ESCAPE.ELF\n"
    assert os.path.exists(os.path.join(app, "XX.APE ESCAPE.ELF"))
    scan = retro.scan_drive(drive, {}, ["Ape Escape"])
    assert scan["pops_ready"] and scan["ps1"][0]["library"] == "Ape Escape"


def test_save_backups_only_when_something_changed(tmp_path, drive):
    os.makedirs(os.path.join(drive, "VMC"))
    with open(os.path.join(drive, "VMC", "DMC.bin"), "wb") as f:
        f.write(b"save" * 1000)
    data = str(tmp_path / "data")
    a = retro.backup_saves(drive, data)
    assert a["made"] and a["files"] == 1
    b = retro.backup_saves(drive, data)
    assert not b["made"] and len(b["backups"]) == 1
    os.remove(os.path.join(drive, "VMC", "DMC.bin"))
    retro.restore_saves(a["backups"][0]["path"], drive)
    assert open(os.path.join(drive, "VMC", "DMC.bin"), "rb").read() == b"save" * 1000


def test_restore_never_writes_outside_the_drive(tmp_path, drive):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../../evil.txt", "x")
        f.writestr("VMC/../../evil2.txt", "x")
        f.writestr("Windows/x.txt", "x")
    retro.restore_saves(str(z), drive)
    assert not (tmp_path / "evil.txt").exists() and not os.path.exists(os.path.join(drive, "Windows"))


def test_names_from_pcsx2s_game_index():
    y = 'SLES-50358:\n  name: "Devil May Cry"\n  region: "PAL-M5"\n  compat: 5\n  gameFixes:\n    - X\nSLPM-12345:\n  name: "デビル"\n  name-en: "Devil May Cry 3"\n  region: "NTSC-J"\n'
    m = retro.parse_gameindex(y)
    assert m["SLES-50358"] == {"name": "Devil May Cry", "region": "PAL-M5", "compat": 5}
    assert m["SLPM-12345"]["name"] == "Devil May Cry 3"
    assert retro.clean_title("Devil May Cry 2 [Disc 1 of 2]") == "Devil May Cry 2"
    assert retro.clean_title("Sonic Heroes (Europe) (En,Fr,De)") == "Sonic Heroes"
    assert retro.safe_name("Ratchet & Clank: Up Your Arsenal") == "Ratchet & Clank - Up Your Arsena"


def test_redump_list_parse():
    xml = '<datafile><game name="Sonic Heroes (Europe) (En,Fr,De,Es,It)"><rom name="x.iso" size="1" crc="1" md5="0123456789ABCDEF0123456789abcdef"/></game></datafile>'
    assert retro.parse_dat(xml) == {"0123456789abcdef0123456789abcdef": "Sonic Heroes (Europe) (En,Fr,De,Es,It)"}


def test_deck_labels_from_community_tests():
    a = ("Timestamp,Console,Game,Emulator ,Platform,Boots,Playable,Notes\n"
         "1,PS2,Devil May Cry 2,PCSX2,Steam Deck,Yes,Yes,runs perfect\n"
         "2,PS3,inFamous,RPCS3,Steam Deck,Yes,Partial,30fps with drops\n"
         "3,PS3,Killzone 2,RPCS3,Steam Deck,No,No,crashes\n"
         "4,Gamecube,Luigi's Mansion,Dolphin,Steam Deck,Yes,Yes,\n"
         "5,PS2,Black,PCSX2,Windows,Yes,Yes,\n")
    x = "Game,Status,Evidence,Comment,Playable on SteamOS through other means,Reporter,Source\nAfro Samurai,Playable,x,Perfect,No,a,b\nAce Combat 6,Not playable,x,Does not work,No,a,b\n"
    m = retro.parse_deck(a, x)
    look = lambda p, n: m.get(f"{p}|{retro._norm(n)}", {}).get("label")
    assert look("PS2", "Devil May Cry 2") == "great"
    assert look("PS3", "inFamous") == "rough" and look("PS3", "Killzone 2") == "no"
    assert look("GameCube", "Luigi's Mansion") == "playable"
    assert look("PS2", "Black") is None                      # only Steam Deck tests count
    assert look("Xbox 360", "Afro Samurai") == "playable" and look("Xbox 360", "Ace Combat 6") == "no"


def test_catalog_is_well_formed():
    import retro_catalog as c
    assert len(c.CATALOG) > 120
    plats = {x["platform"] for x in c.CATALOG}
    assert plats == {"PS2", "Xbox 360", "PS3", "Wii", "Wii U", "GameCube", "PS1"}
    assert sum(x["platform"] == "PS2" for x in c.CATALOG) >= 50
    for x in c.CATALOG:
        assert x["kind"] in ("", "remake", "remaster", "port", "hd"), x
        assert bool(x["kind"]) == bool(x["again"]), x["name"]
        assert x["why"] and len(x["why"]) < 120 and x["hours"] > 0
    assert len({(x["name"], x["platform"]) for x in c.CATALOG}) == len(c.CATALOG)


def test_disc_ids_cannot_leave_the_drive_folders(tmp_path):
    root = str(tmp_path)
    for bad in ("../evil", "..\\evil", "a/b", "", "SLUS_203.12/../../x"):
        with pytest.raises(retro.RetroError):
            retro.set_gsm(root, bad, 8)
    with pytest.raises(retro.RetroError):
        retro.set_gsm(root, "SLUS_203.12", 99)
    assert retro.set_gsm(root, "SLUS_203.12", 9)["mode"] == 9


def test_ps1_picture_settings_keep_other_cheats(tmp_path):
    root = str(tmp_path)
    pd = tmp_path / "POPS"
    (pd / "Spyro").mkdir(parents=True)
    (pd / "Spyro.VCD").write_bytes(b"\0" * 16)
    (pd / "Spyro" / "CHEATS.TXT").write_text("$NOPAL\r\n", encoding="ascii")
    assert retro.set_ps1_flags(root, "Spyro", {"$SMOOTH": True, "$480p": True}) == ["$480p", "$SMOOTH"]
    text = (pd / "Spyro" / "CHEATS.TXT").read_text(encoding="ascii")
    assert "$NOPAL" in text and "$SMOOTH" in text
    assert retro.next_ps1_fix(retro.ps1_flags(root, "Spyro")) == {"$480p": False}
    retro.set_ps1_flags(root, "Spyro", {"$480p": False})
    assert retro.next_ps1_fix(retro.ps1_flags(root, "Spyro")) == {"$HDTVFIX": True}
    with pytest.raises(retro.RetroError):
        retro.set_ps1_flags(root, "../x", {"$SMOOTH": True})
    with pytest.raises(retro.RetroError):
        retro.set_ps1_flags(root, "Spyro", {"$EVIL": True})
    retro.set_ps1_flags(root, "Spyro", {"$SMOOTH": False})
    assert (pd / "Spyro" / "CHEATS.TXT").read_text(encoding="ascii").strip() == "$NOPAL"
