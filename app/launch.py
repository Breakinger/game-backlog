"""Play: which of your games are installed on this PC, and starting them through their own launcher.

Everything is read from the launchers' own files and the Windows registry on this PC; nothing is sent anywhere.
  Steam          steamapps/appmanifest_*.acf in every Steam library folder → steam://rungameid/<appid>
  Heroic         its installed.json files (Epic, GOG, Amazon) → heroic://launch?appName=…&runner=…
  Epic launcher  ProgramData/Epic/EpicGamesLauncher/Data/Manifests/*.item → com.epicgames.launcher://apps/…?action=launch
  GOG Galaxy     HKLM\\SOFTWARE\\GOG.com\\Games → the game's own launch command
  Xbox PC        MicrosoftGame.config in each XboxGames folder → shell:AppsFolder\\<package family>!<app>
  EA app         the Uninstall entries EA's installer writes, plus __Installer/installerdata.xml → origin2://game/launch
  Ubisoft        HKLM\\SOFTWARE\\Ubisoft\\Launcher\\Installs → uplay://launch/<id>/0
Each launcher decides whether to update first, sign you in, or start the game; Masterlog only asks it to."""
import glob
import hashlib
import json
import os
import re
import string
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

WIN = sys.platform == "win32"
STORE_PLATFORM = {"steam": "Steam", "epic": "Epic Games", "gog": "GOG", "amazon": "Amazon", "xbox": "Xbox PC", "ea": "EA", "ubisoft": "Ubisoft Connect"}

_cache = {"t": 0, "items": []}
_lock = threading.Lock()


def _read(path, enc="utf-8"):
    try:
        with open(path, encoding=enc, errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _json(path):
    try:
        return json.loads(_read(path) or "null")
    except ValueError:
        return None


def _reg(root, path, wow=False):
    """{subkey: {value: data}} under a registry key; {} off Windows or when it isn't there."""
    if not WIN:
        return {}
    import winreg
    out = {}
    try:
        flags = winreg.KEY_READ | (winreg.KEY_WOW64_32KEY if wow else 0)
        with winreg.OpenKey(root, path, 0, flags) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                name = winreg.EnumKey(k, i)
                vals = {}
                try:
                    with winreg.OpenKey(k, name) as sk:
                        for j in range(winreg.QueryInfoKey(sk)[1]):
                            n, v, _ = winreg.EnumValue(sk, j)
                            vals[n] = v
                except OSError:
                    pass
                out[name] = vals
    except OSError:
        pass
    return out


def _reg_value(root, path, name):
    if not WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


# ---------------- Steam ----------------

def steam_root():
    if WIN:
        import winreg
        p = _reg_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath")
        if p and os.path.isdir(p):
            return os.path.normpath(p)
        for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
            if os.path.isdir(p):
                return p
        return None
    for p in ("~/.steam/steam", "~/.local/share/Steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"):
        p = os.path.expanduser(p)
        if os.path.isdir(p):
            return p
    return None


def steam_running():
    """The app id of the game Steam is running right now, or None (Steam notes it in the registry / registry.vdf)."""
    if WIN:
        import winreg
        v = _reg_value(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "RunningAppID")
    else:
        v = (vdf_values(_read(os.path.expanduser("~/.steam/registry.vdf")), "RunningAppID") or [None])[0]
    try:
        return str(int(v)) if v and int(v) > 0 else None
    except (TypeError, ValueError):
        return None


def vdf_values(text, key):
    return re.findall(r'"%s"\s+"([^"]*)"' % re.escape(key), text, flags=re.I)


def steam_installed(root=None):
    root = root or steam_root()
    if not root:
        return []
    libs = {os.path.join(root, "steamapps")}
    for p in vdf_values(_read(os.path.join(root, "steamapps", "libraryfolders.vdf")), "path"):
        libs.add(os.path.join(p.replace("\\\\", "\\"), "steamapps"))
    out = []
    for lib in libs:
        for m in glob.glob(os.path.join(lib, "appmanifest_*.acf")):
            t = _read(m)
            appid, name, flags = (vdf_values(t, "appid") or [""])[0], (vdf_values(t, "name") or [""])[0], (vdf_values(t, "StateFlags") or ["0"])[0]
            if not appid or not name or not (int(flags or 0) & 4):     # 4: fully installed
                continue
            if re.search(r"Steamworks Common|Proton|Steam Linux Runtime|Redistributable", name, re.I):
                continue
            last = (vdf_values(t, "LastPlayed") or ["0"])[0]
            out.append({"store": "steam", "id": appid, "name": name, "launch": f"steam://rungameid/{appid}", "last": int(last) if last.isdigit() else 0,
                        "path": os.path.join(lib, "common", (vdf_values(t, "installdir") or [""])[0])})
    return out


# ---------------- Heroic (Epic, GOG, Amazon) ----------------

def heroic_installed(folder):
    if not folder:
        return []
    out = []
    files = [(os.path.join(folder, "legendaryConfig", "legendary", "installed.json"), "legendary"),
             (os.path.join(folder, "gog_store", "installed.json"), "gog"),
             (os.path.join(folder, "nile_config", "nile", "installed.json"), "nile")]
    titles = {}
    for path in glob.glob(os.path.join(folder, "store_cache", "*.json")) + glob.glob(os.path.join(folder, "gog_store", "library.json")):
        d = _json(path)
        for g in (d.get("library") or d.get("games") or []) if isinstance(d, dict) else d or []:
            if isinstance(g, dict) and (g.get("app_name") or g.get("appName")) and g.get("title"):
                titles[g.get("app_name") or g.get("appName")] = g["title"]
    for path, runner in files:
        d = _json(path)
        rows = d.get("installed") if isinstance(d, dict) and "installed" in d else (d.values() if isinstance(d, dict) else d) or []
        for g in rows:
            if not isinstance(g, dict):
                continue
            app = g.get("app_name") or g.get("appName") or g.get("id")
            name = g.get("title") or titles.get(app)
            if not app or not name:
                continue
            out.append({"store": {"legendary": "epic", "gog": "gog", "nile": "amazon"}[runner], "id": app, "name": name, "via": "heroic",
                        "launch": f"heroic://launch?appName={urllib.parse.quote(app)}&runner={runner}", "path": g.get("install_path") or g.get("path")})
    return out


# ---------------- Epic Games Launcher ----------------

def epic_installed():
    base = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    out = []
    for m in glob.glob(os.path.join(base, "*.item")):
        d = _json(m) or {}
        if not d.get("DisplayName") or not d.get("AppName") or d.get("bIsIncompleteInstall"):
            continue
        if "games" not in [c.lower() for c in d.get("AppCategories") or ["games"]]:
            continue
        key = urllib.parse.quote(f"{d.get('CatalogNamespace', '')}:{d.get('CatalogItemId', '')}:{d['AppName']}")
        out.append({"store": "epic", "id": d["AppName"], "name": d["DisplayName"], "via": "epic",
                    "launch": f"com.epicgames.launcher://apps/{key}?action=launch&silent=true", "path": d.get("InstallLocation")})
    return out


# ---------------- GOG Galaxy ----------------

def gog_installed():
    if not WIN:
        return []
    import winreg
    out = []
    for gid, v in _reg(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\GOG.com\Games", wow=True).items():
        name, exe = v.get("gameName") or v.get("GAMENAME"), v.get("launchCommand") or v.get("exe")
        if not name or not exe:
            continue
        out.append({"store": "gog", "id": gid, "name": name, "via": "galaxy", "launch": exe, "args": v.get("launchParam") or "",
                    "cwd": v.get("workingDir") or v.get("path"), "path": v.get("path")})
    return out


# ---------------- Xbox PC (Microsoft Store / PC Game Pass) ----------------

_B32 = "0123456789abcdefghjkmnpqrstvwxyz"


def publisher_id(publisher):
    """Windows' 13-character publisher id: the first 8 bytes of SHA-256 over the UTF-16LE publisher, in its base32."""
    h = hashlib.sha256(publisher.encode("utf-16-le")).digest()[:8]
    bits = "".join(f"{b:08b}" for b in h) + "0"
    return "".join(_B32[int(bits[i:i + 5], 2)] for i in range(0, 65, 5))


def _xbox_roots():
    roots = []
    for d in (string.ascii_uppercase if WIN else ""):
        p = f"{d}:\\XboxGames"
        if os.path.isdir(p):
            roots.append(p)
        mark = f"{d}:\\.GamingRoot"
        if os.path.isfile(mark):
            try:
                with open(mark, "rb") as f:
                    raw = f.read()[8:].decode("utf-16-le", "ignore").strip("\x00")
                if raw:
                    roots.append(f"{d}:\\{raw.lstrip(chr(92))}")
            except Exception:
                pass
    return list(dict.fromkeys(roots))


def xbox_config(text):
    ident = re.search(r"<Identity\b([^>]*)>", text or "", re.S)
    if not ident:
        return None
    attr = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', ident.group(1)))
    shell = re.search(r"<ShellVisuals\b([^>]*)>", text, re.S)
    name = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', shell.group(1))).get("DefaultDisplayName") if shell else None
    exe = re.search(r'<Executable\b[^>]*\bId\s*=\s*"([^"]+)"', text) or re.search(r"<Executable\b[^>]*>", text)
    app = exe.group(1) if exe and exe.groups() else "Game"
    if not attr.get("Name") or not attr.get("Publisher"):
        return None
    return {"name": name or attr["Name"], "package": attr["Name"], "app": app, "family": f"{attr['Name']}_{publisher_id(attr['Publisher'])}"}


def xbox_installed():
    out = []
    for root in _xbox_roots():
        for cfg in glob.glob(os.path.join(root, "*", "Content", "MicrosoftGame.config")):
            c = xbox_config(_read(cfg))
            if c and not c["name"].startswith("ms-resource:"):
                out.append({"store": "xbox", "id": c["family"], "name": c["name"], "via": "xbox",
                            "launch": f"shell:AppsFolder\\{c['family']}!{c['app']}", "path": os.path.dirname(cfg)})
    return out


# ---------------- EA app and Ubisoft Connect ----------------

def _uninstall_entries():
    if not WIN:
        return []
    import winreg
    rows = []
    for wow in (False, True):
        rows += list(_reg(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", wow=wow).items())
    rows += list(_reg(winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall").items())
    return rows


def ea_content_ids(install_dir):
    t = _read(os.path.join(install_dir or "", "__Installer", "installerdata.xml"))
    return re.findall(r"<contentID>\s*([^<\s]+)\s*</contentID>", t, re.I)


def ea_installed(entries=None):
    out, seen = [], set()
    for key, v in entries if entries is not None else _uninstall_entries():
        pub, uninst = str(v.get("Publisher") or ""), str(v.get("UninstallString") or "")
        name, path = v.get("DisplayName"), v.get("InstallLocation")
        if not name or not re.search(r"Electronic Arts|EA Swiss|EA Digital", pub, re.I) and "EAInstaller" not in uninst and "EA Desktop" not in uninst:
            continue
        if re.search(r"^EA app$|^EA$|^Origin$|Redist|Anti-?Cheat|Javelin", name, re.I):
            continue
        ids = ea_content_ids(path)
        if not ids or name in seen:
            continue
        seen.add(name)
        out.append({"store": "ea", "id": ids[0], "name": name, "via": "ea", "launch": f"origin2://game/launch?offerIds={','.join(ids)}", "path": path})
    return out


def ubisoft_installed(entries=None):
    names = {}
    for key, v in entries if entries is not None else _uninstall_entries():
        m = re.match(r"Uplay Install (\d+)$", key)
        if m and v.get("DisplayName"):
            names[m.group(1)] = (v["DisplayName"], v.get("InstallLocation"))
    if WIN:
        import winreg
        for gid, v in _reg(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Ubisoft\Launcher\Installs", wow=True).items():
            if gid not in names and v.get("InstallDir"):
                names[gid] = (os.path.basename(str(v["InstallDir"]).rstrip("/\\")), v["InstallDir"])
    return [{"store": "ubisoft", "id": gid, "name": n, "via": "ubisoft", "launch": f"uplay://launch/{gid}/0", "path": p}
            for gid, (n, p) in names.items()]


# ---------------- all together ----------------

def scan(heroic_folder=None, force=False):
    """Everything installed on this PC, from every launcher. Kept for five minutes."""
    with _lock:
        if not force and time.time() - _cache["t"] < 300:
            return _cache["items"]
        items = []
        try:
            entries = _uninstall_entries()
        except Exception:
            entries = []
        for fn in (steam_installed, lambda: heroic_installed(heroic_folder), epic_installed, gog_installed, xbox_installed,
                   lambda: ea_installed(entries), lambda: ubisoft_installed(entries)):
            try:
                items += fn() or []
            except Exception:
                continue
        _cache.update(t=time.time(), items=items)
        return items


def play(entry):
    """Ask the game's own launcher to start it. Returns None, or a reason it couldn't."""
    uri = (entry or {}).get("launch") or ""
    if not uri:
        return "Masterlog doesn't know how to start this one."
    try:
        if entry.get("via") == "galaxy":
            if not os.path.isfile(uri):
                return "GOG Galaxy's launch file for this game is missing. Repair it in GOG Galaxy."
            subprocess.Popen([uri] + ([entry["args"]] if entry.get("args") else []), cwd=entry.get("cwd") or None, close_fds=True)
        elif uri.startswith("shell:"):
            subprocess.Popen(["explorer.exe", uri], close_fds=True)
        elif WIN:
            os.startfile(uri)       # the launcher that owns this link (steam://, heroic://, uplay://…)
        elif uri.startswith("steam://") and subprocess.call(["which", "steam"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            subprocess.Popen(["steam", uri], close_fds=True)
        else:
            subprocess.Popen(["xdg-open", uri], close_fds=True) if os.path.exists("/usr/bin/xdg-open") else webbrowser.open(uri)
    except Exception as e:
        return str(e) or "Couldn't start it."
    return None
