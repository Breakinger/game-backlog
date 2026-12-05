"""One-click updates from GitHub Releases.

Windows lets a running .exe be renamed but not overwritten, so an update downloads the new build next to
the app, renames the running file to *.old.exe, moves the new one into its place, starts it, and exits.
The leftover *.old.exe is deleted the next time the app starts.
"""
import base64
import hashlib
import json
import os
import sys
import threading
import time
import urllib.request

import platforms
from version import VERSION

REPO = "Breakinger/game-backlog"
# Windows builds update from the .exe; the Steam Deck (Linux) build from its AppImage
ASSETS = ("Masterlog-SteamDeck.AppImage",) if platforms.LINUX else ("Masterlog.exe", "GameBacklog.exe")
UA = "Masterlog-updater"
# 2.1: every build is signed by the release job with a private key that exists only in the repository's encrypted
# Actions secrets. The app checks the signature against this public key before it replaces itself, so a swapped
# or tampered download (or a release someone added without the key) is refused.
SIGNING_PUB = "OReD7rLEZsGuPXnzWY0XfMH7/6ivLxFnFT2t88zPU4E="
SIGS = "signatures.json"


def signed_message(name, version, digest):
    return f"masterlog update v1\n{name}\n{version}\n{digest}".encode()


def verify(path, name, version, sigs, pub=SIGNING_PUB):
    """True when `path` is exactly the file the release job signed as `name` for `version`."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    entry = (sigs or {}).get("files", {}).get(name) or {}
    if sigs.get("version") != version or not entry.get("sig"):
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    if digest != entry.get("sha256"):
        return False
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(base64.b64decode(entry["sig"]), signed_message(name, version, digest))
        return True
    except Exception:
        return False


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("v").split("."))
    except ValueError:
        return (0,)


def frozen():
    return bool(platforms.installed())


class Updater:
    def __init__(self):
        self.progress = {"state": "idle", "done": 0, "total": 0, "error": None}
        self.latest = None

    def cleanup(self):
        if not frozen():
            return
        if not platforms.WINDOWS:
            return
        exe = sys.executable
        old = os.path.splitext(exe)[0] + ".old.exe"
        def rm():
            for _ in range(20):
                try:
                    if os.path.exists(old):
                        os.remove(old)
                    return
                except OSError:
                    time.sleep(0.5)
        threading.Thread(target=rm, daemon=True).start()

    def check(self):
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.load(r)
        assets = {a.get("name"): a for a in rel.get("assets", [])}
        asset = next((assets[n] for n in ASSETS if n in assets), None)
        tag = rel.get("tag_name", "")
        sig = assets.get(SIGS)
        self.latest = {"version": tag.lstrip("v"), "url": asset and asset["browser_download_url"], "name": asset and asset.get("name"),
                       "sigs": sig and sig["browser_download_url"],
                       "size": asset and asset.get("size"), "notes": rel.get("body") or "", "page": rel.get("html_url")}
        return {"current": VERSION, "latest": self.latest["version"], "title": rel.get("name") or "",
                "available": bool(asset) and VERSION != "dev" and _ver(tag) > _ver(VERSION),
                "can_install": frozen(), "page": self.latest["page"]}

    def apply(self):
        """Downloads and installs the latest build, then restarts. Returns an error string or None."""
        if not frozen():
            return "Updates install only in the built app. Download the new version from the Releases page."
        if not self.latest:
            self.check()
        if not self.latest or not self.latest.get("url"):
            return "No new version to install."
        exe = platforms.installed()
        folder = os.path.dirname(exe)
        ext = ".exe" if platforms.WINDOWS else ".AppImage"
        new = os.path.join(folder, "Masterlog.new" + ext)
        old = os.path.splitext(exe)[0] + ".old" + ext
        self.progress = {"state": "downloading", "done": 0, "total": self.latest.get("size") or 0, "error": None}
        try:
            req = urllib.request.Request(self.latest["url"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r, open(new, "wb") as f:
                self.progress["total"] = int(r.headers.get("Content-Length") or self.progress["total"] or 0)
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    self.progress["done"] += len(chunk)
            with open(new, "rb") as f:
                magic = f.read(4)
            if platforms.WINDOWS and magic[:2] != b"MZ":
                raise ValueError("The download isn't a Windows program.")
            if not platforms.WINDOWS and magic != b"\x7fELF":
                raise ValueError("The download isn't a Linux program.")
            if self.progress["total"] and os.path.getsize(new) != self.progress["total"]:
                raise ValueError("The download was cut off. Try again.")
            self.progress["state"] = "checking"
            sigs = None
            if self.latest.get("sigs"):
                with urllib.request.urlopen(urllib.request.Request(self.latest["sigs"], headers={"User-Agent": UA}), timeout=30) as r:
                    sigs = json.loads(r.read(256 * 1024))
            if not sigs or not verify(new, self.latest.get("name") or ASSETS[0], self.latest["version"], sigs):
                raise ValueError("This update isn't signed with Masterlog's key, so it wasn't installed. Nothing changed.")
            self.progress["state"] = "installing"
            if platforms.WINDOWS:
                # Windows won't overwrite or delete a running .exe, but it will rename it. A copy from the last update
                # that's still open (a Masterlog that hadn't fully closed) is moved aside and deleted on a later start.
                if os.path.exists(old):
                    try:
                        os.remove(old)
                    except PermissionError:
                        os.replace(old, os.path.splitext(exe)[0] + f".old-{int(time.time())}" + ext)
                os.replace(exe, old)
                os.replace(new, exe)
            else:
                # Linux keeps the running copy alive in memory, so the file can be swapped in place
                os.chmod(new, 0o755)
                os.replace(new, exe)
        except PermissionError:
            self._undo(exe, new, old)
            self.progress.update(state="error", error="The app's folder doesn't allow replacing it. Move Masterlog to a folder you own (like Documents, or your home folder on the Steam Deck) and try again.")
            return self.progress["error"]
        except Exception as e:
            self._undo(exe, new, old)
            self.progress.update(state="error", error=str(e) or e.__class__.__name__)
            return self.progress["error"]
        self.progress["state"] = "restarting"
        platforms.relaunch()
        return None

    @staticmethod
    def _undo(exe, new, old):
        try:
            if not os.path.exists(exe) and os.path.exists(old):
                os.replace(old, exe)
            if os.path.exists(new):
                os.remove(new)
        except OSError:
            pass


def clean_leftovers():
    """Deletes copies left behind by earlier updates (Masterlog.old.exe and friends) once nothing has them open."""
    exe = platforms.installed() if frozen() else None
    if not exe or not platforms.WINDOWS:
        return
    folder, stem = os.path.dirname(exe), os.path.splitext(os.path.basename(exe))[0]
    for f in os.listdir(folder):
        low = f.lower()
        if low.startswith(stem.lower() + ".old") and low.endswith(".exe") or low == "masterlog.new.exe":
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
