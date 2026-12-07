"""Modding (2.3): the mod managers on this PC, your own mod apps, the mod sites, Play modded, popular modpacks for the
games you own, and every emulator EmuDeck supports.

Finding the apps only reads this PC: the Windows Uninstall list, the web links each app registers (nxm://, ror2mm://,
curseforge://, modrinth://, wabbajack://, prismlauncher://), their usual folders, and on Linux the PATH, AppImages
and Flatpaks. Nothing is installed or downloaded: "Get it" opens the app's own download page.
Logos: no logo ships with Masterlog. The icon comes from the site (its own touch icon) or the app's own .exe, once,
and is kept on this PC."""
import base64
import glob
import hashlib
import html
import json
import os
import re
import shutil
import string
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import emu
import health
import launch
import modpacks

WIN = sys.platform == "win32"
HOME = os.path.expanduser("~")
UA = "Masterlog/2.3 (personal game library app; https://github.com/Breakinger/game-backlog)"

# ---------------------------------------------------------------- the well-known mod managers
# id → what it is, where it's usually installed, and where to get it. "os" says where it runs.
TOOLS = {
    "vortex": {"name": "Vortex", "by": "Nexus Mods", "os": ("win",), "color": "#C9742E",
               "about": "Skyrim, Fallout, Cyberpunk, Baldur's Gate 3 and thousands more",
               "get": "https://www.nexusmods.com/site/mods/1", "site": "https://www.nexusmods.com/about/vortex", "icon": "https://www.nexusmods.com",
               "uninstall": r"^Vortex\b", "exe": ("Vortex.exe",), "proto": ("nxm",),
               "win": (r"%ProgramFiles%\Black Tree Gaming Ltd\Vortex\Vortex.exe", r"%LOCALAPPDATA%\Programs\vortex\Vortex.exe")},
    "mo2": {"name": "Mod Organizer 2", "os": ("win",), "color": "#3B5BA8",
            "about": "Big Bethesda mod lists, each mod in its own folder",
            "get": "https://github.com/ModOrganizer2/modorganizer/releases/latest", "site": "https://www.modorganizer.org",
            "icon": "https://avatars.githubusercontent.com/ModOrganizer2?s=256",
            "uninstall": r"^Mod Organizer", "exe": ("ModOrganizer.exe",), "proto": ("nxm",),
            "win": (r"%ProgramFiles%\Mod Organizer 2\ModOrganizer.exe", r"%ProgramFiles%\Mod Organizer\ModOrganizer.exe")},
    "wabbajack": {"name": "Wabbajack", "os": ("win",), "color": "#4A5578",
                  "about": "Installs huge curated mod lists in one go",
                  "get": "https://www.wabbajack.org", "site": "https://www.wabbajack.org", "icon": "https://avatars.githubusercontent.com/wabbajack-tools?s=256",
                  "uninstall": r"^Wabbajack", "exe": ("Wabbajack.exe",), "proto": ("wabbajack",),
                  "win": (r"%LOCALAPPDATA%\Wabbajack\Wabbajack.exe",)},
    "r2modman": {"name": "r2modman", "os": ("win", "linux"), "color": "#1F5FBF",
                 "about": "Thunderstore mods for Lethal Company, Valheim, Risk of Rain 2 and more",
                 "get": "https://thunderstore.io/package/ebkr/r2modman/", "site": "https://thunderstore.io/package/ebkr/r2modman/",
                 "icon": "https://avatars.githubusercontent.com/thunderstore-io?s=256",
                 "uninstall": r"^r2modman", "exe": ("r2modman.exe",), "proto": ("ror2mm",),
                 "win": (r"%LOCALAPPDATA%\Programs\r2modman\r2modman.exe",),
                 "bin": ("r2modman",), "appimage": ("r2modman*.AppImage",)},
    "curseforge": {"name": "CurseForge", "os": ("win", "linux"), "color": "#D9542B",
                   "about": "Minecraft, World of Warcraft, The Sims 4 and Stardew modpacks",
                   "get": "https://www.curseforge.com/download/app", "site": "https://www.curseforge.com", "icon": "https://www.curseforge.com",
                   "uninstall": r"^CurseForge", "exe": ("CurseForge.exe",), "proto": ("curseforge",),
                   "win": (r"%LOCALAPPDATA%\Programs\CurseForge Windows\CurseForge.exe", r"%LOCALAPPDATA%\Programs\CurseForge\CurseForge.exe"),
                   "appimage": ("CurseForge*.AppImage", "curseforge*.AppImage")},
    "modrinth": {"name": "Modrinth App", "os": ("win", "linux"), "color": "#1BAA5C",
                 "about": "Open-source Minecraft launcher with Modrinth modpacks",
                 "get": "https://modrinth.com/app", "site": "https://modrinth.com/app", "icon": "https://avatars.githubusercontent.com/modrinth?s=256",
                 "uninstall": r"^Modrinth", "exe": ("Modrinth App.exe",), "proto": ("modrinth",),
                 "win": (r"%ProgramFiles%\Modrinth App\Modrinth App.exe", r"%LOCALAPPDATA%\Modrinth App\Modrinth App.exe"),
                 "bin": ("modrinth-app", "ModrinthApp"), "appimage": ("Modrinth*.AppImage",), "flatpak": "com.modrinth.ModrinthApp"},
    "prism": {"name": "Prism Launcher", "os": ("win", "linux"), "color": "#6E7F33",
              "about": "Minecraft instances, works with CurseForge and Modrinth packs",
              "get": "https://prismlauncher.org/download/", "site": "https://prismlauncher.org", "icon": "https://avatars.githubusercontent.com/PrismLauncher?s=256",
              "uninstall": r"^Prism Launcher", "exe": ("prismlauncher.exe",), "proto": ("prismlauncher",),
              "win": (r"%LOCALAPPDATA%\Programs\PrismLauncher\prismlauncher.exe",),
              "bin": ("prismlauncher",), "appimage": ("PrismLauncher*.AppImage",), "flatpak": "org.prismlauncher.PrismLauncher"},
}
ORDER = ("vortex", "mo2", "wabbajack", "r2modman", "curseforge", "modrinth", "prism")

# ---------------------------------------------------------------- mod sites
SITES = [
    {"id": "nexus", "name": "Nexus Mods", "color": "#D98F40", "about": "Skyrim, Fallout, Baldur's Gate 3, Cyberpunk", "url": "https://www.nexusmods.com", "icon": "https://www.nexusmods.com"},
    {"id": "modrinth", "name": "Modrinth", "color": "#1BAA5C", "about": "Minecraft mods and modpacks", "url": "https://modrinth.com", "icon": "https://avatars.githubusercontent.com/modrinth?s=256"},
    {"id": "curseforge", "name": "CurseForge", "color": "#F16436", "about": "Minecraft, WoW, The Sims 4", "url": "https://www.curseforge.com", "icon": "https://www.curseforge.com"},
    {"id": "moddb", "name": "ModDB", "color": "#C62828", "about": "Total conversions, classic PC games", "url": "https://www.moddb.com", "icon": "https://www.moddb.com"},
    {"id": "thunderstore", "name": "Thunderstore", "color": "#1E88E5", "about": "Lethal Company, Valheim, Risk of Rain 2", "url": "https://thunderstore.io", "icon": "https://avatars.githubusercontent.com/thunderstore-io?s=256"},
    {"id": "gamebanana", "name": "GameBanana", "color": "#E8B500", "about": "Skins, maps, Smash, Source games", "url": "https://gamebanana.com", "icon": "https://gamebanana.com"},
    {"id": "modio", "name": "mod.io", "color": "#07C1D8", "about": "Mods built into games", "url": "https://mod.io", "icon": "https://mod.io"},
    {"id": "workshop", "name": "Steam Workshop", "color": "#2A475E", "about": "Workshop items for your Steam games", "url": "https://steamcommunity.com/workshop/", "icon": "https://steamcommunity.com"},
]


def _q(s):
    return urllib.parse.quote(s or "")


def site_links(name, appid=None, nexus_key=None, thunder=None):
    """Where to find mods for one game: the sites that have a page for it first, then searches on the rest."""
    out = [{"id": "nexus", "name": "Nexus Mods", "url": modpacks.nexus_link(name, nexus_key)}]
    if appid:
        out.append({"id": "workshop", "name": "Steam Workshop", "url": f"https://steamcommunity.com/app/{appid}/workshop/"})
    if thunder:
        out.append({"id": "thunderstore", "name": "Thunderstore", "url": f"https://thunderstore.io/c/{thunder}/"})
    if re.search(r"\bminecraft\b", name or "", re.I):
        out += [{"id": "modrinth", "name": "Modrinth", "url": "https://modrinth.com/modpacks"},
                {"id": "curseforge", "name": "CurseForge", "url": "https://www.curseforge.com/minecraft"}]
    else:
        out.append({"id": "curseforge", "name": "CurseForge", "url": "https://www.curseforge.com/search?search=" + _q(name)})
    out += [{"id": "moddb", "name": "ModDB", "url": "https://www.moddb.com/search?q=" + _q(name)},
            {"id": "gamebanana", "name": "GameBanana", "url": "https://gamebanana.com/search?_sSearchString=" + _q(name)},
            {"id": "modio", "name": "mod.io", "url": "https://mod.io/search/games?q=" + _q(name)}]
    return out


# ---------------------------------------------------------------- finding apps on this PC
def _expand(p):
    return os.path.expandvars(p.replace("%LOCALAPPDATA%", os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local"))
                              .replace("%APPDATA%", os.environ.get("APPDATA") or os.path.join(HOME, "AppData", "Roaming"))
                              .replace("%ProgramFiles%", os.environ.get("ProgramFiles") or r"C:\Program Files"))


def exe_from_command(cmd):
    """'"C:\\x\\Vortex.exe" -d "%1"' → C:\\x\\Vortex.exe"""
    cmd = str(cmd or "").strip()
    if not cmd:
        return ""
    if cmd.startswith('"'):
        return cmd[1:].split('"', 1)[0]
    m = re.match(r"(.+?\.exe)\b", cmd, re.I)
    return m.group(1) if m else cmd.split(" ")[0]


def _proto_exe(scheme):
    if not WIN:
        return ""
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        v = launch._reg_value(root, rf"Software\Classes\{scheme}\shell\open\command", "")
        if v:
            return exe_from_command(v)
    return ""


def _drives():
    if not WIN:
        return []
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")]


SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "users", "$recycle.bin", "system volume information",
             "recovery", "perflogs", "msocache", "$windows.~bt", "$windows.~ws", "intel", "amd", "nvidia", "drivers", "steamlibrary", "xboxgames"}


def portable_hits(exe_names, roots=None):
    """Portable copies (every Wabbajack list puts its own Mod Organizer in the list's folder): one or two folders deep
    under each drive (C:\\Lorerim\\ModOrganizer.exe, D:\\Modding\\Nolvus\\ModOrganizer.exe), skipping system folders."""
    want = {n.lower() for n in exe_names}
    out = []

    def look(folder):
        try:
            with os.scandir(folder) as it:
                return [e for e in it]
        except OSError:
            return []
    for r in roots if roots is not None else _drives():
        for a in look(r):
            if not a.is_dir() or a.name.lower() in SKIP_DIRS or a.name.startswith("."):
                continue
            for b in look(a.path):
                if b.is_file() and b.name.lower() in want:
                    out.append(b.path)
                elif b.is_dir() and not b.name.startswith("."):
                    for n in exe_names:
                        p = os.path.join(b.path, n)
                        if os.path.isfile(p):
                            out.append(p)
    return sorted(dict.fromkeys(os.path.normpath(p) for p in out))


def _uninstall_hits(rx, exe_names, entries):
    out = []
    for _, v in entries:
        if not re.search(rx, str(v.get("DisplayName") or ""), re.I):
            continue
        icon = exe_from_command(str(v.get("DisplayIcon") or "").split(",")[0])
        if icon and icon.lower().endswith(".exe") and os.path.isfile(icon):
            out.append(icon)
        loc = v.get("InstallLocation")
        for n in exe_names:
            if loc and os.path.isfile(os.path.join(loc, n)):
                out.append(os.path.join(loc, n))
    return out


def _linux_cmd(t):
    for b in t.get("bin", ()):
        p = shutil.which(b)
        if p:
            return [p]
    for pat in t.get("appimage", ()):
        for d in (os.path.join(HOME, "Applications"), os.path.join(HOME, ".local", "bin"), os.path.join(HOME, "AppImages")):
            hit = sorted(glob.glob(os.path.join(d, pat)))
            if hit and os.access(hit[-1], os.X_OK):
                return [hit[-1]]
    if t.get("flatpak") and emu._flatpak_installed(t["flatpak"]):
        return ["flatpak", "run", t["flatpak"]]
    return None


def find_tool(tid, override=None, entries=None, portable=None):
    """The command that starts this tool on this PC, or None."""
    t = TOOLS[tid]
    if override and os.path.isfile(override):
        return [override]
    if not WIN:
        return _linux_cmd(t) if "linux" in t["os"] else None
    names = tuple(n.lower() for n in t["exe"])
    cands = [_expand(p) for p in t.get("win", ())]
    for s in t.get("proto", ()):
        p = _proto_exe(s)
        if p and os.path.basename(p).lower() in names:
            cands.insert(0, p)
        elif p and tid == "mo2" and os.path.basename(p).lower() == "nxmhandler.exe":
            cands.insert(0, os.path.join(os.path.dirname(p), "ModOrganizer.exe"))
    cands += _uninstall_hits(t["uninstall"], t["exe"], entries if entries is not None else launch._uninstall_entries())
    if tid in ("mo2", "wabbajack"):
        cands += [p for p in (portable or []) if os.path.basename(p).lower() in names]
    for c in cands:
        if c and os.path.isfile(c):
            return [c]
    return None


def scan_tools(overrides=None, custom=None):
    """Every well-known tool (installed or not, for this OS) plus your own apps."""
    overrides = overrides or {}
    entries = launch._uninstall_entries() if WIN else []
    portable = portable_hits(("ModOrganizer.exe", "Wabbajack.exe")) if WIN else []
    here = "win" if WIN else "linux"
    out = []
    for tid in ORDER:
        t = TOOLS[tid]
        if here not in t["os"]:
            continue
        try:
            cmd = find_tool(tid, overrides.get(tid), entries, portable)
        except Exception:
            cmd = None
        out.append({"id": tid, "name": t["name"], "by": t.get("by", ""), "about": t["about"], "color": t["color"], "get": t["get"], "site": t["site"],
                    "installed": bool(cmd), "path": cmd[0] if cmd and cmd[0] != "flatpak" else (" ".join(cmd) if cmd else ""),
                    "set_by_you": bool(overrides.get(tid) and cmd and cmd[0] == overrides.get(tid))})
    for c in custom or []:
        ok = bool(c.get("path")) and os.path.isfile(c["path"])
        out.append({"id": c["id"], "name": c.get("name") or os.path.splitext(os.path.basename(c.get("path") or ""))[0], "by": "", "about": "Added by you",
                    "color": "#8A6A3A", "get": c.get("url") or "", "site": c.get("url") or "", "installed": ok, "path": c.get("path") or "",
                    "custom": True, "games": c.get("games") or [], "args": c.get("args") or ""})
    return {"tools": out, "portable_mo2": [p for p in portable if os.path.basename(p).lower() == "modorganizer.exe"], "t": time.time()}


def tool_command(tool):
    """[program, …] for a tool from scan_tools(), or None."""
    p = (tool or {}).get("path") or ""
    if not p:
        return None
    if p.startswith("flatpak run "):
        return p.split(" ")
    if not os.path.isfile(p):
        return None
    return [p] + _split_args(tool.get("args"))


def _split_args(a):
    a = str(a or "").strip()
    if not a:
        return []
    import shlex
    try:
        return shlex.split(a, posix=not WIN)
    except ValueError:
        return a.split()


def start(cmd, on_end=None, name=""):
    """Starts a program; on_end(minutes, started, name) runs when it closes (only after 20 s or more: a quick close
    means it handed over to something else). Returns None or a reason it couldn't start."""
    if not cmd:
        return "Masterlog couldn't find that app on this PC."
    if WIN and cmd[0].lower().endswith((".lnk", ".url")):
        try:
            os.startfile(cmd[0])          # a shortcut opens the way Windows would open it
        except OSError as e:
            return f"Couldn't start {name or 'it'}: {e}"
        return None
    if not WIN and cmd[0].endswith(".sh") and not os.access(cmd[0], os.X_OK):
        cmd = ["/bin/bash"] + list(cmd)
    try:
        cwd = os.path.dirname(cmd[0]) if os.path.isabs(cmd[0]) else None
        flags = 0x00000008 if WIN else 0        # DETACHED_PROCESS: closing Masterlog doesn't close it
        proc = subprocess.Popen(cmd, cwd=cwd, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **({"creationflags": flags} if WIN else {}))
    except Exception as e:
        return f"Couldn't start {name or 'it'}: {e}"
    began = time.time()

    def wait():
        proc.wait()
        secs = time.time() - began
        if on_end and secs >= 20:
            try:
                on_end(secs / 60.0, began, name)
            except Exception:
                pass
    threading.Thread(target=wait, daemon=True, name="mod app session").start()
    return None


# ---------------------------------------------------------------- profiles found on this PC
def portable_mo2(exe_paths):
    """Mod Organizer folders that keep their own profiles (portable copies, like every Wabbajack list)."""
    out = []
    for exe in exe_paths or []:
        inst = os.path.dirname(exe)
        ini = os.path.join(inst, "ModOrganizer.ini")
        if not os.path.isfile(ini):
            continue
        game = _ini_value(_read(ini), "gameName") or os.path.basename(inst)
        for prof in glob.glob(os.path.join(inst, "profiles", "*")):
            mods = 0
            try:
                with open(os.path.join(prof, "modlist.txt"), encoding="utf-8", errors="ignore") as fh:
                    mods = sum(1 for line in fh if line.startswith("+"))
            except OSError:
                pass
            out.append({"id": f"mo2:{prof}", "manager": "Mod Organizer 2", "game": game, "profile": f"{os.path.basename(inst)} · {os.path.basename(prof)}",
                        "mods": mods, "detail": "enabled mods" if mods else "", "path": prof, "last": modpacks._mtime(prof)})
    return out


def prism_instances():
    roots = [os.path.join(os.environ.get("APPDATA") or "", "PrismLauncher", "instances")] if WIN else \
        [os.path.join(HOME, ".local", "share", "PrismLauncher", "instances"), os.path.join(HOME, ".var", "app", "org.prismlauncher.PrismLauncher", "data", "PrismLauncher", "instances")]
    out = []
    for r in roots:
        for cfg in glob.glob(os.path.join(r, "*", "instance.cfg")):
            d = os.path.dirname(cfg)
            name = _ini_value(_read(cfg), "name") or os.path.basename(d)
            mods = len(glob.glob(os.path.join(d, ".minecraft", "mods", "*.jar"))) + len(glob.glob(os.path.join(d, "minecraft", "mods", "*.jar")))
            out.append({"id": f"prism:{d}", "manager": "Prism Launcher", "game": "Minecraft", "profile": name, "mods": mods, "detail": "",
                        "path": d, "last": modpacks._mtime(cfg)})
    return out


def scan_profiles(nexus_key=None, portable=None):
    found = modpacks.scan(nexus_key)
    items = found["items"]
    have = {p["id"] for p in items}
    for p in portable_mo2(portable) + prism_instances():
        if p["id"] not in have:
            items.append(p)
    items.sort(key=lambda p: -(p.get("last") or 0))
    return items


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def _ini_value(text, key):
    m = re.search(rf"^{re.escape(key)}\s*=\s*(.*)$", text or "", re.M)
    if not m:
        return ""
    v = m.group(1).strip()
    if v.startswith("@ByteArray(") and v.endswith(")"):
        v = v[11:-1]
    return v


# ---------------------------------------------------------------- Play modded
LOADERS = {   # script extenders, by the game's own folder: the usual way to start a modded Bethesda game
    "skse64_loader.exe": "SKSE", "skse_loader.exe": "SKSE", "sksevr_loader.exe": "SKSE VR", "f4se_loader.exe": "F4SE", "f4sevr_loader.exe": "F4SE VR",
    "nvse_loader.exe": "NVSE", "fose_loader.exe": "FOSE", "obse_loader.exe": "OBSE", "obse64_loader.exe": "OBSE64", "sfse_loader.exe": "SFSE", "mwse-update.exe": "",
}


def mo2_executables(ini_text):
    """The programs set up in Mod Organizer ([customExecutables]: 1\\title=SKSE, 1\\binary=…), in order."""
    sec = re.search(r"^\[customExecutables\]\s*$(.*?)(?=^\[|\Z)", ini_text or "", re.M | re.S)
    rows = {}
    for m in re.finditer(r"^(\d+)\\(\w+)\s*=\s*(.*)$", sec.group(1) if sec else "", re.M):
        rows.setdefault(int(m.group(1)), {})[m.group(2)] = m.group(3).strip()
    return [rows[k] for k in sorted(rows) if rows[k].get("title")]


def mo2_pick(ini_text):
    """The program Play modded starts: the one picked in Mod Organizer, else a script extender, else the first."""
    exes = mo2_executables(ini_text)
    if not exes:
        return None
    sel = _ini_value(ini_text, "selected_executable")
    if sel.isdigit() and 0 <= int(sel) < len(exes):
        return exes[int(sel)]["title"]
    for e in exes:
        if os.path.basename(e.get("binary", "")).lower() in LOADERS or re.search(r"\b(SKSE|F4SE|NVSE|OBSE|SFSE)\b", e["title"], re.I):
            return e["title"]
    return exes[0]["title"]


def mo2_command(profile_path, mo2_exe=None):
    """Mod Organizer's own way to start a program with a profile, without its window:
    ModOrganizer.exe -p <profile> "moshortcut://<instance>:<program>"."""
    inst = os.path.dirname(os.path.dirname(profile_path))
    ini = _read(os.path.join(inst, "ModOrganizer.ini"))
    title = mo2_pick(ini)
    if not title:
        return None, "Mod Organizer has no program set up for this profile. Add one in Mod Organizer, then try again."
    portable_exe = os.path.join(inst, "ModOrganizer.exe")
    if os.path.isfile(portable_exe):
        exe, inst_name = portable_exe, ""
    else:
        exe, inst_name = mo2_exe, os.path.basename(inst)
    if not exe or not os.path.isfile(exe):
        return None, "Masterlog couldn't find Mod Organizer 2. Point to it in Modding → Mod managers."
    return [exe, "-p", os.path.basename(profile_path), f"moshortcut://{inst_name}:{title}"], title


def vortex_starter(state, game_id):
    """The program Vortex starts this game with (its primary tool, e.g. SKSE), or the game itself: (path, label)."""
    st = (state or {}).get("settings") or {}
    disc = ((st.get("gameMode") or {}).get("discovered") or {}).get(game_id) or {}
    prim = ((st.get("interface") or {}).get("primaryTool") or {}).get(game_id)
    tools = disc.get("tools") or {}
    if prim and isinstance(tools.get(prim), dict):
        t = tools[prim]
        p = t.get("path") or ""
        if p and os.path.isfile(p):
            return p, t.get("name") or os.path.splitext(os.path.basename(p))[0]
    gp = disc.get("path") or ""
    if gp:
        for f in sorted(os.listdir(gp)) if os.path.isdir(gp) else []:
            if f.lower() in LOADERS and LOADERS[f.lower()]:
                return os.path.join(gp, f), LOADERS[f.lower()]
    return None, None


def loader_in(folder):
    """A script extender in a game's folder: (path, label) or (None, None)."""
    if folder and os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            if LOADERS.get(f.lower()):
                return os.path.join(folder, f), LOADERS[f.lower()]
    return None, None


def bepinex_args(profile_path):
    """Thunderstore (r2modman) profiles start the game with BepInEx's Doorstop pointed at the profile, the same
    launch options r2modman passes (both Doorstop 3 and 4 spellings; the game ignores the one it doesn't use)."""
    pre = os.path.join(profile_path, "BepInEx", "core", "BepInEx.Preloader.dll")
    if not os.path.isfile(pre):
        return None
    return ["--doorstop-enable", "true", "--doorstop-target", pre, "--doorstop-enabled", "true", "--doorstop-target-assembly", pre]


def thunder_game_dir(profile_path):
    """r2modman keeps profiles at <data>/<Game>/profiles/<name>."""
    return os.path.basename(os.path.dirname(os.path.dirname(profile_path)))


def prism_command(prism_cmd, instance_dir):
    return (prism_cmd or []) + ["-l", os.path.basename(instance_dir)] if prism_cmd else None


# ---------------------------------------------------------------- every emulator EmuDeck supports
# key, name, systems, group, and where EmuDeck puts it. Keys that are in emu.EMULATORS use its paths.
EMUDECK = [
    ("pcsx2", "PCSX2", "PS2", "Sony", "https://pcsx2.net"),
    ("duckstation", "DuckStation", "PS1", "Sony", "https://www.duckstation.org"),
    ("rpcs3", "RPCS3", "PS3", "Sony", "https://rpcs3.net"),
    ("ppsspp", "PPSSPP", "PSP", "Sony", "https://www.ppsspp.org"),
    ("vita3k", "Vita3K", "PS Vita", "Sony", "https://avatars.githubusercontent.com/Vita3K?s=256"),
    ("shadps4", "ShadPS4", "PS4", "Sony", "https://avatars.githubusercontent.com/shadps4-emu?s=256"),
    ("dolphin", "Dolphin", "GameCube · Wii", "Nintendo", "https://avatars.githubusercontent.com/dolphin-emu?s=256"),
    ("primehack", "PrimeHack", "Metroid Prime", "Nintendo", ""),
    ("cemu", "Cemu", "Wii U", "Nintendo", "https://avatars.githubusercontent.com/cemu-project?s=256"),
    ("ryujinx", "Ryujinx", "Switch", "Nintendo", "https://avatars.githubusercontent.com/Ryubing?s=256"),
    ("eden", "Eden", "Switch", "Nintendo", "https://avatars.githubusercontent.com/eden-emulator?s=256"),
    ("citron", "Citron", "Switch", "Nintendo", "https://avatars.githubusercontent.com/citron-emu?s=256"),
    ("azahar", "Azahar", "3DS", "Nintendo", "https://avatars.githubusercontent.com/azahar-emu?s=256"),
    ("melonds", "melonDS", "DS", "Nintendo", "https://avatars.githubusercontent.com/melonDS-emu?s=256"),
    ("mgba", "mGBA", "GB · GBC · GBA", "Nintendo", "https://avatars.githubusercontent.com/mgba-emu?s=256"),
    ("rmg", "Rosalie's Mupen GUI", "N64", "Nintendo", "https://rmg.app"),
    ("xemu", "xemu", "Xbox", "Microsoft", "https://avatars.githubusercontent.com/xemu-project?s=256"),
    ("xenia", "Xenia", "Xbox 360", "Microsoft", "https://avatars.githubusercontent.com/xenia-project?s=256"),
    ("flycast", "Flycast", "Dreamcast", "Sega and arcade", ""),
    ("supermodel", "Supermodel", "Model 3", "Sega and arcade", ""),
    ("model2", "Model 2", "Model 2", "Sega and arcade", ""),
    ("mame", "MAME", "Arcade", "Sega and arcade", "https://avatars.githubusercontent.com/mamedev?s=256"),
    ("retroarch", "RetroArch", "Many retro systems", "Everything else", "https://avatars.githubusercontent.com/libretro?s=256"),
    ("scummvm", "ScummVM", "Point and click", "Everything else", "https://avatars.githubusercontent.com/scummvm?s=256"),
    ("bigpemu", "BigPEmu", "Atari Jaguar", "Everything else", ""),
]
# where EmuDeck puts the ones Masterlog doesn't start games in (yet); same shape as emu.EMULATORS
EXTRA = {
    "vita3k": {"name": "Vita3K", "script": ["vita3k"], "win": ["Vita3K/Vita3K.exe"], "appimage": ["Vita3K*.AppImage"]},
    "shadps4": {"name": "ShadPS4", "script": ["shadps4"], "win": ["ShadPS4/shadPS4*.exe", "shadps4/shadPS4*.exe"], "appimage": ["Shadps4*.AppImage", "shadPS4*.AppImage"]},
    "primehack": {"name": "PrimeHack", "script": ["primehack"], "win": ["primehack/Dolphin.exe", "PrimeHack/Dolphin.exe"], "appimage": ["PrimeHack*.AppImage"],
                  "flatpak": "io.github.shiiion.primehack"},
    "mgba": {"name": "mGBA", "script": ["mgba"], "win": ["mgba/mGBA.exe", "mGBA/mGBA.exe"], "appimage": ["mGBA*.AppImage"], "flatpak": "io.mgba.mGBA"},
    "rmg": {"name": "Rosalie's Mupen GUI", "script": ["rosaliesmupengui", "rmg"], "win": ["RMG/RMG.exe"], "appimage": ["RMG*.AppImage"],
            "flatpak": "com.github.Rosalie241.RMG"},
    "flycast": {"name": "Flycast", "script": ["flycast"], "win": ["flycast/flycast.exe", "Flycast/flycast.exe"], "appimage": ["flycast*.AppImage"],
                "flatpak": "org.flycast.Flycast"},
    "supermodel": {"name": "Supermodel", "script": ["supermodel"], "win": ["Supermodel/Supermodel.exe", "supermodel/Supermodel.exe"],
                   "flatpak": "com.supermodel3.Supermodel"},
    "model2": {"name": "Model 2", "script": ["model-2-emulator", "model2"], "win": ["model2/emulator_multicpu.exe", "Model2/emulator_multicpu.exe"]},
    "mame": {"name": "MAME", "script": ["mame"], "win": ["mame/mame.exe", "MAME/mame.exe"], "flatpak": "org.mamedev.MAME"},
    "scummvm": {"name": "ScummVM", "script": ["scummvm"], "win": ["scummvm/scummvm.exe", "ScummVM/scummvm.exe"], "appimage": ["ScummVM*.AppImage"],
                "flatpak": "org.scummvm.ScummVM"},
    "bigpemu": {"name": "BigPEmu", "script": ["bigpemu"], "win": ["BigPEmu/BigPEmu.exe"], "appimage": ["BigPEmu*.AppImage", "bigpemu*"]},
}


def emulator_command(key, root):
    if key in emu.EMULATORS:
        return emu.find_emulator(key, root)
    return emu.find_emulator(key, root, EXTRA)


def emudeck_command():
    """EmuDeck itself (to install, update and set up emulators)."""
    if WIN:
        for p in (_expand(r"%LOCALAPPDATA%\Programs\EmuDeck\EmuDeck.exe"), _expand(r"%ProgramFiles%\EmuDeck\EmuDeck.exe")):
            if os.path.isfile(p):
                return [p]
        for p in _uninstall_hits(r"^EmuDeck", ("EmuDeck.exe",), launch._uninstall_entries()):
            return [p]
        return None
    for pat in ("EmuDeck*.AppImage",):
        for d in (os.path.join(HOME, "Applications"), os.path.join(HOME, "Desktop"), os.path.join(HOME, "Downloads")):
            hit = sorted(glob.glob(os.path.join(d, pat)))
            if hit:
                return [hit[-1]]
    return None


def emulators(root):
    out = []
    for key, name, systems, group, icon in EMUDECK:
        try:
            cmd = emulator_command(key, root)
        except Exception:
            cmd = None
        out.append({"id": key, "name": name, "systems": systems, "group": group, "installed": bool(cmd)})
    return out


# ---------------------------------------------------------------- icons (fetched once, kept on this PC)
_gates = {}
_gates_lock = threading.Lock()


def gate(url, gap=0.3):
    """One polite gate per site: a site that turns Masterlog away rests on its own, not every other site with it."""
    host = urllib.parse.urlsplit(url).hostname or ""
    with _gates_lock:
        if host not in _gates:
            _gates[host] = health.Gate(host, gap=gap)
        return _gates[host]


def safe_url(u):
    """Only web links leave Masterlog (a list from the internet can't make it open a file or a program)."""
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s/]+\.[^\s]*$", u, re.I) else ""


def _get(url, accept="*/*", limit=2_000_000, timeout=12):
    if not safe_url(url):
        raise ValueError("not a web link")
    g = gate(url)
    g.wait()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(limit), r.headers.get("Content-Type") or "", r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 503):
            g.refused()
        raise


def page_icon_urls(page_html, base):
    """Icon links in a page's <head>, biggest first (apple-touch-icon, then sized icons, then the rest)."""
    found = []
    for tag in re.findall(r"<link\b[^>]*>", page_html or "", re.I):
        rel = (re.search(r'\brel\s*=\s*["\']([^"\']+)', tag, re.I) or [None, ""])[1].lower()
        href = (re.search(r'\bhref\s*=\s*["\']([^"\']+)', tag, re.I) or [None, ""])[1]
        if not href or "icon" not in rel or "mask" in rel:
            continue
        size = max([int(x) for x in re.findall(r"(\d+)x\d+", (re.search(r'\bsizes\s*=\s*["\']([^"\']+)', tag, re.I) or [None, ""])[1])] or [0])
        score = size or (180 if "apple" in rel else 32)
        if href.lower().endswith(".svg"):
            score = max(score, 160)
        found.append((score, urllib.parse.urljoin(base, html.unescape(href))))
    found.sort(key=lambda x: -x[0])
    return [u for _, u in found]


def _is_image(data, ctype):
    return ctype.startswith("image/") or data[:4] in (b"\x89PNG", b"GIF8", b"RIFF") or data[:2] == b"\xff\xd8" or data[:4] == b"\x00\x00\x01\x00" \
        or data.lstrip()[:4] == b"<svg" or b"<svg" in data[:300]


def _data_uri(data, ctype):
    if not ctype.startswith("image/"):
        ctype = "image/svg+xml" if b"<svg" in data[:300] else "image/png" if data[:4] == b"\x89PNG" else "image/x-icon" if data[:4] == b"\x00\x00\x01\x00" else "image/jpeg"
    return f"data:{ctype.split(';')[0]};base64," + base64.b64encode(data).decode()


def fetch_icon(src):
    """An icon as a data: URI from an image link, or from a site's own icon links. None when there isn't one."""
    if not src:
        return None
    if re.search(r"avatars\.githubusercontent\.com|\.(png|jpe?g|webp|svg|ico)(\?|$)", src, re.I):
        data, ctype, _ = _get(src, "image/*")
        return _data_uri(data, ctype) if _is_image(data, ctype) else None
    try:
        page, _, final = _get(src, "text/html", 600_000)
        for u in page_icon_urls(page.decode("utf-8", "ignore"), final)[:3] + [urllib.parse.urljoin(final, "/apple-touch-icon.png"), urllib.parse.urljoin(final, "/favicon.ico")]:
            try:
                data, ctype, _ = _get(u, "image/*")
            except Exception:
                continue
            if data and _is_image(data, ctype):
                return _data_uri(data, ctype)
    except Exception:
        pass
    return favicon_service(src)


def favicon_service(src):
    """Sites behind a bot check (Nexus Mods, CurseForge, RPCS3) turn every app away, even an honest one.
    Google's public favicon service has their icon; it answers 404 when it doesn't."""
    host = urllib.parse.urlsplit(src).hostname
    if not host:
        return None
    try:
        data, ctype, _ = _get("https://www.google.com/s2/favicons?" + urllib.parse.urlencode({"domain": host, "sz": 128}), "image/*")
    except Exception:
        return None
    return _data_uri(data, ctype) if _is_image(data, ctype) else None


def exe_icon(path, out_png):
    """The icon inside a Windows program (for your own apps), saved as a PNG. Windows only."""
    if not WIN or not os.path.isfile(path):
        return False
    ps = ("Add-Type -AssemblyName System.Drawing; $i=[System.Drawing.Icon]::ExtractAssociatedIcon($env:ML_EXE); "
          "if($i){$i.ToBitmap().Save($env:ML_OUT,[System.Drawing.Imaging.ImageFormat]::Png)}")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env={**os.environ, "ML_EXE": path, "ML_OUT": out_png},
                       timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception:
        return False
    return os.path.isfile(out_png) and os.path.getsize(out_png) > 0


class Icons:
    """Keeps fetched icons in <data>/modicons, a month at a time; a miss is remembered for a day."""

    def __init__(self, folder):
        self.dir = os.path.join(folder, "modicons")
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()

    def _path(self, key):
        return os.path.join(self.dir, hashlib.sha1(key.encode()).hexdigest()[:16] + ".json")

    def get(self, key, src=None, exe=None):
        p = self._path(key)
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if time.time() - d["t"] < (30 * 86400 if d.get("uri") else 86400):
                return d.get("uri")
        except Exception:
            pass
        uri = None
        if exe:
            png = p[:-5] + ".png"
            if exe_icon(exe, png):
                with open(png, "rb") as f:
                    uri = _data_uri(f.read(), "image/png")
                os.remove(png)
        if not uri and src:
            try:
                uri = fetch_icon(src)
            except Exception:
                uri = None
        with self.lock, open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"t": time.time(), "uri": uri}, f)
        os.replace(p + ".tmp", p)
        return uri


def icon_source(kind, key):
    if kind == "tool" and key in TOOLS:
        return TOOLS[key]["icon"]
    if kind == "site":
        return next((s["icon"] for s in SITES if s["id"] == key), None)
    if kind == "emu":
        return next((e[4] for e in EMUDECK if e[0] == key), None) or None
    if kind == "emudeck":
        return "https://avatars.githubusercontent.com/EmuDeck?s=256"  # EmuDeck's own logo (its GitHub organization)
    return None


# ---------------------------------------------------------------- popular modpacks for the games you own
WJ_REPOS = "https://raw.githubusercontent.com/wabbajack-tools/mod-lists/master/repositories.json"
WJ_GAMES = {  # Wabbajack game ids → names in your library
    "skyrimspecialedition": "The Elder Scrolls V: Skyrim Special Edition", "skyrim": "The Elder Scrolls V: Skyrim", "skyrimvr": "Skyrim VR",
    "fallout4": "Fallout 4", "fallout4vr": "Fallout 4 VR", "falloutnewvegas": "Fallout: New Vegas", "fallout3": "Fallout 3",
    "oblivion": "The Elder Scrolls IV: Oblivion", "oblivionremastered": "The Elder Scrolls IV: Oblivion Remastered", "morrowind": "The Elder Scrolls III: Morrowind",
    "enderal": "Enderal: Forgotten Stories", "enderalspecialedition": "Enderal: Forgotten Stories (Special Edition)", "starfield": "Starfield",
    "cyberpunk2077": "Cyberpunk 2077", "baldursgate3": "Baldur's Gate 3", "witcher3": "The Witcher 3: Wild Hunt", "stardewvalley": "Stardew Valley",
    "dragonage": "Dragon Age: Origins", "darksouls": "Dark Souls", "darksoulsremastered": "Dark Souls Remastered", "kingdomcomedeliverance": "Kingdom Come: Deliverance",
    "mechwarrior5mercenaries": "MechWarrior 5: Mercenaries", "nomanssky": "No Man's Sky", "7daystodie": "7 Days to Die", "valheim": "Valheim",
}


def _getj(url, data=None, headers=None, timeout=20):
    g = gate(url, 0.5)
    g.wait()
    h = {"User-Agent": UA, "Accept": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 503):
            g.refused()
        raise


def norm(s):
    s = re.sub(r"[™®©:'’\-–—!?.,&]", " ", (s or "").lower())
    s = re.sub(r"\b(the|of|game of the year|goty)\b", " ", s)
    return re.sub(r"\s+", "", s)


def owned_match(name, owned):
    """The game in your library with this name, matched loosely ('Skyrim Special Edition' = 'The Elder Scrolls V: Skyrim
    Special Edition')."""
    n = norm(name)
    if not n:
        return None
    for g in owned:
        m = norm(g)
        if m == n or len(n) >= 6 and (m.endswith(n) or m.startswith(n)) or len(m) >= 6 and (n.endswith(m) or n.startswith(m)):
            return g
    return None


def wabbajack_lists(repos=None, fetch=None):
    """Every official Wabbajack list (not utility, not NSFW): title, game, size, image."""
    fetch = fetch or _getj
    repos = repos if repos is not None else fetch(WJ_REPOS)
    out = []
    for key, url in (repos or {}).items():
        if key in ("wj-utility", "wj-unlisted") or not str(url).startswith("https://"):
            continue
        try:
            lists = fetch(url)
        except Exception:
            continue
        for m in lists if isinstance(lists, list) else []:
            if not isinstance(m, dict) or m.get("nsfw") or m.get("utility_list") or m.get("force_down"):
                continue
            meta = m.get("download_metadata") or {}
            links = m.get("links") or {}
            out.append({"source": "wabbajack", "via": "wabbajack", "name": m.get("title") or "", "game_id": str(m.get("game") or "").lower(),
                        "about": (m.get("description") or "").strip(), "by": m.get("author") or "", "version": m.get("version") or "",
                        "image": safe_url(links.get("image")), "url": safe_url(links.get("readme")) or "https://www.wabbajack.org/gallery",
                        "size": meta.get("SizeOfInstalledFiles") or 0, "mods": meta.get("NumberOfArchives") or 0})
    return out


NEXUS_GQL = "https://api.nexusmods.com/v2/graphql"
NEXUS_Q = ("query($d:String!){collectionsV2(filter:{gameDomain:[{value:$d,op:EQUALS}],adultContent:[{value:false,op:EQUALS}]},"
           "sort:[{endorsements:{direction:DESC}}],count:4){nodes{name slug summary endorsements tileImage{url} user{name} "
           "latestPublishedRevision{modCount totalSize} game{domainName name}}}}")


def nexus_collections(domain, fetch=None):
    fetch = fetch or _getj
    d = fetch(NEXUS_GQL, json.dumps({"query": NEXUS_Q, "variables": {"d": domain}}).encode(), {"Content-Type": "application/json", "Application-Name": "Masterlog"})
    out = []
    for c in (((d or {}).get("data") or {}).get("collectionsV2") or {}).get("nodes") or []:
        rev = c.get("latestPublishedRevision") or {}
        out.append({"source": "nexus", "via": "vortex", "name": c.get("name") or "", "game": (c.get("game") or {}).get("name") or "",
                    "about": (c.get("summary") or "").strip(), "by": (c.get("user") or {}).get("name") or "", "image": safe_url((c.get("tileImage") or {}).get("url")),
                    "url": f"https://www.nexusmods.com/games/{_q(domain)}/collections/{_q(str(c.get('slug') or ''))}", "mods": rev.get("modCount") or 0,
                    "size": int(rev.get("totalSize") or 0), "likes": c.get("endorsements") or 0})
    return out


TS_COMMUNITIES = "https://thunderstore.io/api/experimental/community/"


def thunderstore_communities(fetch=None, pages=12):
    """{community name: identifier} for every Thunderstore game."""
    fetch = fetch or _getj
    out, url = {}, TS_COMMUNITIES
    for _ in range(pages):
        d = fetch(url)
        for c in d.get("results") or []:
            if c.get("identifier") and c.get("name"):
                out[c["name"]] = c["identifier"]
        url = (d.get("pagination") or {}).get("next_link")
        if not url:
            break
    return out


def thunderstore_packs(ident, game, fetch=None):
    fetch = fetch or _getj
    ident = re.sub(r"[^a-z0-9-]", "", str(ident).lower())
    cats = (fetch(f"https://thunderstore.io/api/cyberstorm/community/{ident}/filters/") or {}).get("package_categories") or []
    cid = next((str(c["id"]) for c in cats if str(c.get("slug")) == "modpacks" and str(c.get("id", "")).isdigit()), None)
    if not cid:
        return []
    d = fetch(f"https://thunderstore.io/api/cyberstorm/listing/{ident}/?ordering=most-downloaded&included_categories={cid}&nsfw=False&deprecated=False&page_size=4")
    out = []
    for p in (d or {}).get("results") or []:
        if p.get("is_nsfw") or p.get("is_deprecated"):
            continue
        out.append({"source": "thunderstore", "via": "r2modman", "name": p.get("name", "").replace("_", " "), "game": game, "about": p.get("description") or "",
                    "by": p.get("namespace") or "", "image": safe_url(p.get("icon_url")), "mods": 0, "size": p.get("size") or 0,
                    "url": f"https://thunderstore.io/c/{_q(ident)}/p/{_q(str(p.get('namespace') or ''))}/{_q(str(p.get('name') or ''))}/", "likes": p.get("rating_count") or 0,
                    "downloads": p.get("download_count") or 0})
    return out[:4]


def modrinth_packs(fetch=None):
    fetch = fetch or _getj
    d = fetch("https://api.modrinth.com/v2/search?facets=" + _q('[["project_type:modpack"]]') + "&index=downloads&limit=4")
    return [{"source": "modrinth", "via": "modrinth", "name": h.get("title") or "", "game": "Minecraft", "about": h.get("description") or "",
             "by": h.get("author") or "", "image": safe_url(h.get("icon_url")), "url": f"https://modrinth.com/modpack/{_q(str(h.get('slug') or ''))}",
             "mods": 0, "size": 0, "downloads": h.get("downloads") or 0} for h in (d or {}).get("hits") or []]


def nexus_domain(name, nexus_names=None):
    """The Nexus Mods domain for a game in your library ('skyrimspecialedition'), or None."""
    pool = {v: k for k, v in modpacks.VORTEX_GAMES.items()}
    pool.update({v: k for k, v in (nexus_names or {}).items()})
    for title, dom in pool.items():
        if owned_match(title, [name]):
            return modpacks.NEXUS_DOMAIN.get(dom, dom)
    return None


def popular_packs(owned, nexus_names=None, cache=None):
    """Popular modpacks for games in your library, from Wabbajack, Nexus Mods collections, Thunderstore and Modrinth.
    owned: your PC game names. Every source is optional: one that fails just leaves its packs out."""
    out = []
    try:
        for w in wabbajack_lists():
            g = owned_match(WJ_GAMES.get(w["game_id"], w["game_id"]), owned)
            if g:
                out.append({**w, "game": g})
    except Exception:
        pass
    domains = {}
    for g in owned:
        d = nexus_domain(g, nexus_names)
        if d and d not in domains:
            domains[d] = g
    for d, g in list(domains.items())[:12]:
        try:
            out += [{**c, "game": g} for c in nexus_collections(d)]
        except health.Resting:
            break
        except Exception:
            continue
    try:
        comms = thunderstore_communities()
    except Exception:
        comms = {}
    hits = [(ident, owned_match(cname, owned)) for cname, ident in comms.items()]
    for ident, g in [h for h in hits if h[1]][:8]:
        try:
            out += thunderstore_packs(ident, g)
        except health.Resting:
            break
        except Exception:
            continue
    mc = next((g for g in owned if re.search(r"\bminecraft\b", g, re.I)), None)
    if mc:
        try:
            out += [{**p, "game": mc} for p in modrinth_packs()]
        except Exception:
            pass
    return {"packs": out, "thunder": {g: ident for ident, g in hits if g}, "t": time.time()}
