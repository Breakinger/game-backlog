"""EmuDeck (2.2): your emulated games, found on this PC or Steam Deck, matched to your library and started in the
right emulator.

Masterlog only reads what EmuDeck already set up. It never downloads, copies or changes a ROM, a BIOS or an
emulator, and it only starts files that sit in your own Emulation/roms folder.

  Where      EmuDeck's own settings (settings.ps1 on Windows, settings.sh on SteamOS) name the Emulation folder;
             otherwise the usual places (~/Emulation, X:\\Emulation, the SD card), or the folder you pick in Settings.
  What       Emulation/roms/<system>/ : one game per file (a .m3u or .cue stands for its discs), or per folder for
             systems whose games are folders (PS3, Wii U, Switch updates, Xbox 360).
  Matching   a ROM's name without its region and disc tags, against your library; the game on the ROM's own
             platform wins (a PS2 ROM goes to your PS2 copy).
  Starting   EmuDeck's launcher script on SteamOS, else the emulator itself (its .exe on Windows, AppImage or
             Flatpak on Linux), with the ROM as an argument. No shell, so a file name can't run anything.
  Playtime   Masterlog waits for the emulator to close and notes how long the session was.
"""
import glob
import hashlib
import os
import re
import string
import subprocess
import sys
import threading
import time

from art import _norm

WIN = sys.platform == "win32"
HOME = os.path.expanduser("~")

# rom folder → (Masterlog platform or None, name shown, emulators in the order tried)
SYSTEMS = {
    "psx": ("PS1", "PlayStation", ["duckstation", "retroarch:swanstation"]),
    "ps1": ("PS1", "PlayStation", ["duckstation", "retroarch:swanstation"]),
    "ps2": ("PS2", "PlayStation 2", ["pcsx2"]),
    "ps3": ("PS3", "PlayStation 3", ["rpcs3"]),
    "psp": (None, "PSP", ["ppsspp"]),
    "gc": ("GameCube", "GameCube", ["dolphin"]),
    "gamecube": ("GameCube", "GameCube", ["dolphin"]),
    "wii": ("Wii", "Wii", ["dolphin"]),
    "wiiu": ("Wii U", "Wii U", ["cemu"]),
    "switch": ("Switch", "Switch", ["ryujinx", "citron", "eden", "yuzu"]),
    "xbox360": ("Xbox 360", "Xbox 360", ["xenia"]),
    "xbox": (None, "Xbox", ["xemu"]),
    "n3ds": (None, "3DS", ["azahar", "lime3ds", "citra"]),
    "3ds": (None, "3DS", ["azahar", "lime3ds", "citra"]),
    "nds": (None, "DS", ["melonds"]),
    "gba": (None, "Game Boy Advance", ["retroarch:mgba"]),
    "gbc": (None, "Game Boy Color", ["retroarch:gambatte"]),
    "gb": (None, "Game Boy", ["retroarch:gambatte"]),
    "snes": (None, "SNES", ["retroarch:snes9x"]),
    "nes": (None, "NES", ["retroarch:mesen"]),
    "n64": (None, "Nintendo 64", ["retroarch:mupen64plus_next"]),
    "genesis": (None, "Mega Drive", ["retroarch:genesis_plus_gx"]),
    "megadrive": (None, "Mega Drive", ["retroarch:genesis_plus_gx"]),
    "dreamcast": (None, "Dreamcast", ["retroarch:flycast"]),
}
# systems whose games are often folders, not files
FOLDER_GAMES = {"ps3", "wiiu", "xbox360", "switch"}
ROM_EXT = {".iso", ".chd", ".cso", ".zso", ".cue", ".m3u", ".pbp", ".gcz", ".rvz", ".wbfs", ".wia", ".ciso", ".gcm", ".wud", ".wux",
           ".wua", ".rpx", ".nsp", ".xci", ".nsz", ".xex", ".zar", ".3ds", ".cci", ".cxi", ".3dsx", ".nds", ".gba", ".gb", ".gbc",
           ".sfc", ".smc", ".nes", ".n64", ".z64", ".v64", ".md", ".gen", ".smd", ".bin", ".img", ".zip", ".7z", ".gdi", ".cdi", ".elf"}
# when one game has several files, the one that stands for it all
EXT_RANK = {".m3u": 0, ".cue": 1, ".gdi": 1, ".chd": 2, ".iso": 3, ".rvz": 3, ".wua": 3, ".xci": 3, ".nsp": 4}

# how each emulator is found and started; {rom} is the game, {core} RetroArch's core
EMULATORS = {
    "pcsx2": {"name": "PCSX2", "script": ["pcsx2-qt", "pcsx2"], "win": ["PCSX2-Qt/pcsx2-qt*.exe", "PCSX2/pcsx2*.exe"],
              "appimage": ["pcsx2-Qt*.AppImage", "pcsx2*.AppImage"], "flatpak": "net.pcsx2.PCSX2", "args": ["-batch", "-fullscreen", "--", "{rom}"]},
    "duckstation": {"name": "DuckStation", "script": ["duckstation"], "win": ["duckstation/duckstation-qt*.exe", "DuckStation/duckstation-qt*.exe"],
                    "appimage": ["DuckStation*.AppImage"], "flatpak": "org.duckstation.DuckStation", "args": ["-batch", "-fullscreen", "--", "{rom}"]},
    "rpcs3": {"name": "RPCS3", "script": ["rpcs3"], "win": ["RPCS3/rpcs3.exe"], "appimage": ["rpcs3*.AppImage"], "flatpak": "net.rpcs3.RPCS3",
              "args": ["--no-gui", "{rom}"]},
    "dolphin": {"name": "Dolphin", "script": ["dolphin-emu", "dolphin"], "win": ["Dolphin-x64/Dolphin.exe", "Dolphin/Dolphin.exe"],
                "appimage": ["Dolphin*.AppImage"], "flatpak": "org.DolphinEmu.dolphin-emu", "args": ["-b", "-e", "{rom}"]},
    "cemu": {"name": "Cemu", "script": ["cemu"], "win": ["cemu/Cemu.exe", "Cemu/Cemu.exe"], "appimage": ["Cemu*.AppImage"], "flatpak": "info.cemu.Cemu",
             "args": ["-f", "-g", "{rom}"]},
    "ryujinx": {"name": "Ryujinx", "script": ["ryujinx"], "win": ["Ryujinx/Ryujinx.exe", "Ryujinx/publish/Ryujinx.exe"],
                "appimage": ["Ryujinx*.AppImage", "publish/Ryujinx"], "args": ["--fullscreen", "{rom}"]},
    "citron": {"name": "Citron", "script": ["citron"], "win": ["citron/citron.exe"], "appimage": ["citron*.AppImage"], "args": ["-f", "-g", "{rom}"]},
    "eden": {"name": "Eden", "script": ["eden"], "win": ["eden/eden.exe"], "appimage": ["eden*.AppImage"], "args": ["-f", "-g", "{rom}"]},
    "yuzu": {"name": "yuzu", "script": ["yuzu"], "win": ["yuzu/yuzu-windows-msvc/yuzu.exe", "yuzu/yuzu.exe"], "appimage": ["yuzu*.AppImage"],
             "args": ["-f", "-g", "{rom}"]},
    "xenia": {"name": "Xenia", "script": ["xenia"], "win": ["xenia/xenia_canary.exe", "xenia/xenia.exe"], "args": ["{rom}"]},
    "xemu": {"name": "xemu", "script": ["xemu-emu", "xemu"], "win": ["xemu/xemu.exe"], "appimage": ["xemu*.AppImage"], "flatpak": "app.xemu.xemu",
             "args": ["-full-screen", "-dvd_path", "{rom}"]},
    "ppsspp": {"name": "PPSSPP", "script": ["ppsspp"], "win": ["PPSSPP/PPSSPPWindows64.exe"], "appimage": ["PPSSPP*.AppImage"],
               "flatpak": "org.ppsspp.PPSSPP", "args": ["--fullscreen", "{rom}"]},
    "melonds": {"name": "melonDS", "script": ["melonds"], "win": ["melonDS/melonDS.exe"], "appimage": ["melonDS*.AppImage"],
                "flatpak": "net.kuribo64.melonDS", "args": ["-f", "{rom}"]},
    "azahar": {"name": "Azahar", "script": ["azahar"], "win": ["azahar/azahar.exe", "Azahar/azahar.exe"], "appimage": ["azahar*.AppImage"],
               "flatpak": "org.azahar_emu.Azahar", "args": ["{rom}"]},
    "lime3ds": {"name": "Lime3DS", "script": ["lime3ds"], "win": ["lime3ds/lime3ds*.exe"], "appimage": ["lime3ds*.AppImage"], "args": ["{rom}"]},
    "citra": {"name": "Citra", "script": ["citra"], "win": ["citra/citra-qt.exe"], "appimage": ["citra*.AppImage"], "args": ["{rom}"]},
    "retroarch": {"name": "RetroArch", "script": ["retroarch"], "win": ["RetroArch/retroarch.exe", "RetroArch-Win64/retroarch.exe"],
                  "flatpak": "org.libretro.RetroArch", "args": ["-f", "-L", "{core}", "{rom}"]},
}
MAX_FILES = 20000

_cache = {"t": 0, "key": None, "out": None}
_lock = threading.Lock()


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(256 * 1024)
    except OSError:
        return ""


# ---------------- where EmuDeck is ----------------

def _settings_files():
    if WIN:
        bases = [HOME, os.environ.get("APPDATA") or "", os.environ.get("LOCALAPPDATA") or ""]
        return [os.path.join(b, d, "settings.ps1") for b in bases if b for d in ("EmuDeck", "emudeck")]
    return [os.path.join(HOME, ".config", "EmuDeck", "settings.sh"), os.path.join(HOME, "emudeck", "settings.sh")]


def path_from_settings(text):
    """The Emulation folder EmuDeck's settings file names ($emulationPath= on Windows, emulationPath= on SteamOS)."""
    m = re.search(r'^\s*\$?emulationPath\s*=\s*["\']?([^"\'\r\n]+?)["\']?\s*$', text or "", re.M | re.I)
    if not m:
        return None
    p = m.group(1).strip().replace("$HOME", HOME).replace("$env:USERPROFILE", HOME)
    return os.path.normpath(os.path.expanduser(p))


def _usual_places():
    out = [os.path.join(HOME, "Emulation")]
    if WIN:
        out += [f"{d}:\\Emulation" for d in string.ascii_uppercase]
    else:
        out += glob.glob("/run/media/*/Emulation") + glob.glob("/run/media/*/*/Emulation") + glob.glob("/media/*/Emulation")
    return out


def as_root(path):
    """An Emulation folder (the one holding roms), from that folder or its roms folder; None when it isn't one."""
    if not path:
        return None
    p = os.path.normpath(os.path.expanduser(str(path)))
    if os.path.basename(p).lower() == "roms" and os.path.isdir(p):
        return os.path.dirname(p)
    return p if os.path.isdir(os.path.join(p, "roms")) else None


def find_root(custom=None):
    """{"root", "how"}: the folder you picked wins, then EmuDeck's own settings, then the usual places."""
    if custom:
        r = as_root(custom)
        return {"root": r, "how": "folder"} if r else {"root": None, "how": "folder", "error": "That folder has no roms folder in it."}
    for f in _settings_files():
        r = as_root(path_from_settings(_read(f)))
        if r:
            return {"root": r, "how": "emudeck"}
    for p in _usual_places():
        r = as_root(p)
        if r:
            return {"root": r, "how": "found"}
    return {"root": None, "how": None}


# ---------------- names ----------------

def clean_name(stem):
    """'Shadow of the Colossus (USA) (Disc 1) [!]' → 'Shadow of the Colossus'; 'Legend of Dragoon, The' → 'The Legend of Dragoon'."""
    s = re.sub(r"^[A-Z]{4}[-_]\d{3}\.?\d{2}[ ._-]+", "", stem)          # a disc serial in front (SLUS-20946.…)
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)
    s = re.sub(r"\b(disc|disk|cd)\s*\d+\b", " ", s, flags=re.I)
    s = re.sub(r"[_]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -._")
    m = re.match(r"^(.*), (The|A|An)(\s*[:-].*)?$", s)
    if m:
        s = f"{m.group(2)} {m.group(1)}{m.group(3) or ''}"
    return s


def _key(name):
    return _norm(name or "")


# ---------------- what's in the roms folder ----------------

def _rom_files(folder, depth=2):
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
    except OSError:
        return
    for e in entries:
        if e.name.startswith("."):
            continue
        try:
            if e.is_file() and os.path.splitext(e.name)[1].lower() in ROM_EXT:
                yield e.path
            elif e.is_dir() and depth > 1 and e.name.lower() not in ("media", "images", "videos", "manuals", "downloaded_media"):
                yield from _rom_files(e.path, depth - 1)
        except OSError:
            continue


def _folder_game(path):
    """A folder that is one game (an extracted PS3 or Wii U game, …): the file to start, or the folder itself."""
    for rel in ("PS3_GAME/USRDIR/EBOOT.BIN", "USRDIR/EBOOT.BIN", "code/*.rpx", "default.xex"):
        hit = glob.glob(os.path.join(path, rel))
        if hit:
            return hit[0]
    return None


def scan_root(root):
    """[{system, platform, label, name, rom}] for every game in root/roms."""
    out, seen_files = [], 0
    roms = os.path.join(root, "roms")
    try:
        systems = sorted(e for e in os.listdir(roms) if os.path.isdir(os.path.join(roms, e)))
    except OSError:
        return out
    for sysdir in systems:
        key = sysdir.lower()
        if key not in SYSTEMS:
            continue
        plat, label, _ = SYSTEMS[key]
        folder = os.path.join(roms, sysdir)
        best, taken = {}, []     # cleaned name → (rank, path); folders that are one game each
        if key in FOLDER_GAMES:
            try:
                for e in os.scandir(folder):
                    if e.is_dir() and not e.name.startswith(".") and e.name.lower() not in ("media", "images", "videos"):
                        start = _folder_game(e.path)
                        if start:
                            taken.append(e.path)
                            best.setdefault(clean_name(e.name.removesuffix(".ps3")), (0, start))
            except OSError:
                pass
        files = [p for p in _rom_files(folder) if not any(p.startswith(t + os.sep) for t in taken)]
        stems = {os.path.splitext(p)[0].lower() for p in files if p.lower().endswith((".cue", ".gdi"))}
        listed = set()
        for p in files:
            if p.lower().endswith(".m3u"):
                for line in _read(p).splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        listed.add(os.path.normcase(os.path.normpath(os.path.join(os.path.dirname(p), line))))
        for p in files:
            seen_files += 1
            if seen_files > MAX_FILES:
                break
            stem, ext = os.path.splitext(p)
            ext = ext.lower()
            if ext in (".bin", ".img") and stem.lower() in stems:
                continue            # the .cue next to it stands for it
            if ext != ".m3u" and os.path.normcase(os.path.normpath(p)) in listed:
                continue            # a disc of a multi-disc game: its .m3u stands for it
            name = clean_name(os.path.basename(stem))
            if not name:
                continue
            rank = EXT_RANK.get(ext, 5)
            if name not in best or rank < best[name][0]:
                best[name] = (rank, p)
        for name, (_, path) in sorted(best.items()):
            out.append({"system": key, "platform": plat, "label": label, "name": name, "rom": path})
    return out


def rom_id(path):
    return hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8", "replace")).hexdigest()[:16]


def match(roms, games):
    """Pairs each ROM with a game in your library. Returns ({game name: [rom]}, [roms with no game])."""
    by_key = {}
    for g in games:
        k = _key(g.get("name"))
        if k:
            by_key.setdefault(k, []).append(g)
    found, loose = {}, []
    for r in roms:
        pool = by_key.get(_key(r["name"])) or []
        if not pool:
            loose.append(r)
            continue
        owned = [g for g in pool if g.get("status") != "Wishlist"] or pool
        best = next((g for g in owned if r["platform"] and g.get("platform") == r["platform"]),
                    next((g for g in owned if g.get("format") == "Physical"), owned[0]))
        found.setdefault(best["name"], []).append(r)
    return found, loose


# ---------------- emulators ----------------

def _emu_dirs(root):
    """Where EmuDeck for Windows keeps its emulators."""
    bases = [os.path.join(HOME, "emudeck", "EmulationStation-DE", "Emulators"), os.path.join(HOME, "EmuDeck", "Emulators")]
    for env in ("APPDATA", "LOCALAPPDATA"):
        if os.environ.get(env):
            bases += [os.path.join(os.environ[env], "emudeck", "EmulationStation-DE", "Emulators"), os.path.join(os.environ[env], "EmuDeck", "Emulators")]
    return [b for b in dict.fromkeys(bases) if os.path.isdir(b)]


def _launcher_dirs(root):
    dirs = [os.path.join(HOME, ".config", "EmuDeck", "backend", "tools", "launchers")]
    if root:
        dirs.append(os.path.join(root, "tools", "launchers"))
    return [d for d in dirs if os.path.isdir(d)]


def _flatpak_installed(app_id):
    return any(os.path.isdir(os.path.join(b, app_id)) for b in (os.path.join(HOME, ".local", "share", "flatpak", "app"), "/var/lib/flatpak/app"))


def find_emulator(key, root, table=None):
    """The command that starts this emulator: [program, …] (EmuDeck's launcher script first), or None."""
    e = (table if table is not None else EMULATORS).get(key)
    if not e:
        return None
    if WIN:
        for base in _emu_dirs(root):
            for pat in e.get("win", []):
                hit = sorted(glob.glob(os.path.join(base, pat)))
                if hit:
                    return [hit[0]]
        return None
    for d in _launcher_dirs(root):
        for n in e.get("script", []):
            p = os.path.join(d, n + ".sh")
            if os.path.isfile(p):
                return ["/bin/bash", p]
    for pat in e.get("appimage", []):
        hit = sorted(glob.glob(os.path.join(HOME, "Applications", pat)))
        if hit and os.access(hit[0], os.X_OK):
            return [hit[0]]
    if e.get("flatpak") and _flatpak_installed(e["flatpak"]):
        return ["flatpak", "run", e["flatpak"]]
    return None


def _core(name, root):
    """RetroArch's core file for a system (mgba, snes9x…), or None."""
    ext = ".dll" if WIN else ".so"
    dirs = [os.path.join(HOME, ".var", "app", "org.libretro.RetroArch", "config", "retroarch", "cores"),
            os.path.join(HOME, ".config", "retroarch", "cores")]
    dirs += [os.path.join(b, "RetroArch", "cores") for b in _emu_dirs(root)]
    for d in dirs:
        p = os.path.join(d, f"{name}_libretro{ext}")
        if os.path.isfile(p):
            return p
    return None


def pick_emulator(system, root):
    """(emulator key, command, core) for a system: the first of its emulators that's set up here."""
    for want in SYSTEMS.get(system, (None, None, []))[2]:
        key, _, core = want.partition(":")
        cmd = find_emulator(key, root)
        if not cmd:
            continue
        if core:
            path = _core(core, root)
            if not path:
                continue
            return key, cmd, path
        return key, cmd, None
    return None, None, None


def emulator_name(system, root=None):
    key, _, _ = pick_emulator(system, root)
    if key:
        return EMULATORS[key]["name"]
    first = SYSTEMS.get(system, (None, None, [""]))[2][0].partition(":")[0]
    return EMULATORS.get(first, {}).get("name", "")


# ---------------- everything together ----------------

def scan(games, custom=None, force=False):
    """{"root", "how", "items": [{store: "emu", id, name, game, system, label, platform, emulator, rom}], "loose": [...],
    "systems": {system: {label, count, emulator, ready}}}. Kept for five minutes."""
    key = (custom or "", len(games))
    with _lock:
        if not force and _cache["out"] is not None and _cache["key"] == key and time.time() - _cache["t"] < 300:
            return _cache["out"]
        where = find_root(custom)
        root = where.get("root")
        roms = scan_root(root) if root else []
        found, loose = match(roms, games)
        systems, emus = {}, {}
        for r in roms:
            if r["system"] not in emus:
                k, _, _ = pick_emulator(r["system"], root)
                emus[r["system"]] = (EMULATORS[k]["name"] if k else emulator_name(r["system"], root), bool(k))
            s = systems.setdefault(r["system"], {"label": r["label"], "count": 0, "emulator": emus[r["system"]][0], "ready": emus[r["system"]][1]})
            s["count"] += 1
        items = []
        for game, rs in found.items():
            for r in rs:
                items.append({"store": "emu", "id": rom_id(r["rom"]), "name": r["name"], "game": game, "system": r["system"], "label": r["label"],
                              "platform": r["platform"], "emulator": emus[r["system"]][0], "ready": emus[r["system"]][1], "rom": r["rom"], "via": "emu"})
        out = {"root": root, "how": where.get("how"), "error": where.get("error"), "items": items, "systems": systems,
               "loose": [{"id": rom_id(r["rom"]), "name": r["name"], "system": r["system"], "label": r["label"], "platform": r["platform"]} for r in loose]}
        _cache.update(t=time.time(), key=key, out=out)
        return out


def inside(path, root):
    """True for a file under root/roms (folders linked in from another drive count: EmuDeck links them that way)."""
    try:
        a = os.path.normcase(os.path.abspath(path))
        b = os.path.normcase(os.path.abspath(os.path.join(root, "roms")))
        return os.path.commonpath([a, b]) == b
    except (ValueError, OSError):
        return False


def command(entry, root):
    """The full command that starts this ROM, or (None, reason)."""
    rom = entry.get("rom") or ""
    if not root or not inside(rom, root) or not os.path.exists(rom):
        return None, "That game file isn't in your Emulation folder any more. Scan again in Settings → Emulation."
    key, cmd, core = pick_emulator(entry.get("system"), root)
    if not key:
        return None, f"No emulator for {entry.get('label') or 'this system'} is set up yet. Install it with EmuDeck, then try again."
    args = [a.replace("{rom}", rom).replace("{core}", core or "") for a in EMULATORS[key]["args"]]
    return cmd + args, EMULATORS[key]["name"]


def play(entry, root, on_end=None):
    """Starts a ROM in its emulator. on_end(minutes, started, emulator) runs when the emulator closes.
    Returns (emulator name, None) or (None, reason)."""
    cmd, name = command(entry, root)
    if not cmd:
        return None, name
    try:
        cwd = os.path.dirname(cmd[0]) if os.path.isabs(cmd[0]) and not cmd[0].startswith("/bin/") else None   # emulators look for their files beside them
        proc = subprocess.Popen(cmd, cwd=cwd, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        return None, f"Couldn't start {name}: {e}"
    start = time.time()

    def wait():
        proc.wait()
        secs = time.time() - start
        if on_end and secs >= 20:          # under that, it closed at once (or handed off): not a session
            try:
                on_end(secs / 60.0, start, name)
            except Exception:
                pass
    threading.Thread(target=wait, daemon=True, name="emulator session").start()
    return name, None
