"""Masterlog: a console-style library for your games and books, on top of your Google Sheet."""
import sys as _sys
if __name__ == "__main__" and "--idle" in _sys.argv:
    # a card-idling helper: tells Steam one game is running, and nothing else (see cards.py)
    import cards as _cards
    _sys.exit(_cards.helper_main(_sys.argv))
import base64
import functools
import hashlib
import inspect
import socket
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import webbrowser

import accounts
import atexit
import art
import http.server
import igdb
import info
import saver
import secrets
import youtube
import feeds
import family
import alerts
import assistant
import backup
import friends
import launch
import emu
import chrome
import snapshots
import cloud
import store as storemod
import deals
import modpacks
import modding
import retro
import retro_catalog
import tempfile
import pair
import twitch
import names
import socketserver
import sheet
import updater
import vault
import platforms
import xbox
from version import VERSION

APP_NAME = "Masterlog"
WEB_APP = "https://breakinger.github.io/game-backlog/"   # the phone version (web/), served by GitHub Pages
OLD_NAME = "GameBacklog"


def data_dir():
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    d, old = os.path.join(base, APP_NAME), os.path.join(base, OLD_NAME)
    if not os.path.exists(d) and os.path.isdir(old):
        try:
            os.replace(old, d)  # carry settings and covers over from the Game Backlog days
        except OSError:
            return old
    os.makedirs(d, exist_ok=True)
    return d


def resource(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


DEFAULTS = {"sheet_url": sheet.DEFAULT_SHEET, "sheet_key": "", "sgdb_key": "", "refresh_minutes": 2,
            "view_mode": "covers", "sound_on": True, "ambient_volume": 0.35, "fx_volume": 0.5, "intro": True,
            "heroic_linked": False, "big_picture": False, "ambience_path": "", "steam_cc": "GE", "ps_locale": "en-us",
            "money": "native", "auto_names": True, "scale": 1, "ui_state": {}, "eshop_country": "DE", "xbox_market": "US",
            "native_titlebar": False, "smooth_scroll": True, "pad_scroll": 1.0}
PREFS = ("native_titlebar", "pad_scroll", "smooth_scroll", "view_mode", "refresh_minutes", "sound_on", "ambient_volume", "fx_volume", "intro", "big_picture",
         "steam_cc", "ps_locale", "money", "auto_names", "scale", "ui_state", "eshop_country", "xbox_market", "classic", "my_goty", "fx_level", "close_to_tray", "reddit_subs", "leaks_blur",
         "goals", "reading", "price_alerts", "favorites", "backdrop", "drm_free", "side_groups", "backups", "assistant_model", "oled_care", "oled_dim",
         "simple_mode", "first_run_done", "hunting", "tray_now_playing", "events_off", "events_custom", "sale_stores", "news_outlets",
         "event_reminders", "holidays", "rom_sites", "ps2_drive", "retro_night", "retro_plan", "retro_gsm_auto", "retro_gsm_bad", "retro_drive", "play_slots")
PRIVATE = ("sgdb_key", "sheet_key", "ambience_path")
SECRET_SETTINGS = ("sgdb_key", "sheet_key")   # kept in the vault, not in settings.json
SCRIPT_RETRY = 24 * 3600   # a connection script update Google refused is tried again, quietly, once a day
# what stays with each PC when you copy Masterlog to another one
MACHINE_ONLY = ("emu_folder", "simple_mode", "first_run_done", "tray_now_playing", "assistant_model", "assistant_usage", "script_update", "ambience_path", "heroic_linked", "ea_linked", "ubisoft_linked", "backups", "big_picture", "state_meta", "pair_pending", "joined", "native_titlebar", "pad_scroll", "close_to_tray", "sync_device", "script_info", "take_key", "mod_apps", "mod_paths", "retro_drive")
# small things kept the same on all your PCs through your sheet's script (version 3)
SHARED_PREFS = ("classic", "my_goty", "steam_cc", "ps_locale", "money", "auto_names", "eshop_country", "xbox_market", "ranking", "reddit_subs", "leaks_blur",
                "goals", "reading", "price_alerts", "favorites", "backdrop", "drm_free", "side_groups", "hunting", "events_off", "events_custom",
                "sale_stores", "news_outlets", "event_reminders", "holidays", "ps2_drive", "retro_night", "retro_plan", "retro_gsm_auto", "retro_gsm_bad", "play_slots")
AUDIO_TYPES = {".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".m4a": "audio/mp4", ".aac": "audio/aac",
               ".wav": "audio/wav", ".flac": "audio/flac", ".webm": "audio/webm"}
COPY_LIMIT = 60 * 1024 * 1024  # smaller files are copied next to the settings, so moving the original doesn't break it


def audio_marks(path):
    """Intro and loop marks stored in the file's tags as MASTERLOG_LOOP=<intro end>,<loop end>,<crossfade>."""
    import re
    try:
        with open(path, "rb") as f:
            head = f.read(256 * 1024)
        m = re.search(rb"MASTERLOG_LOOP=([\d.]+),([\d.]+),([\d.]+)", head)
        if m:
            return {"intro_end": float(m.group(1)), "loop_end": float(m.group(2)), "xfade": float(m.group(3))}
    except OSError:
        pass
    return {"intro_end": 0, "loop_end": 0, "xfade": 3}


def read_reddit_page(win):
    """The posts on the Reddit page a window shows, and the page's title (Reddit's block page says so there)."""
    raw = win.evaluate_js(feeds.READ_REDDIT_JS)
    out = json.loads(raw) if isinstance(raw, str) else (raw or {})
    return out.get("rows") or [], out.get("title") or ""


class BrowserFetch:
    """Reads a Reddit listing through a hidden window of the app's own browser engine (Edge WebView2). Reddit turns away
    plain requests from apps but serves a normal browser, and since November 2025 it no longer hands out app IDs.
    Map Genie and some game wikis use the same kind of bot check, so their pages are read this way too.
    Only those sites are ever loaded here. Card idling also reads two of your own Steam pages here (your badges and
    your licences), using the Steam sign-in this PC's Masterlog windows remember; nothing is ever posted."""
    HOSTS = ("www.reddit.com", "old.reddit.com", "mapgenie.io", "store.steampowered.com", "steamcommunity.com")
    HOST_SUFFIXES = (".fandom.com", ".wiki.fextralife.com")

    def __init__(self):
        self.lock = threading.Lock()
        self.win = None
        self.origin = None
        self.ready = threading.Event()

    def get(self, url, timeout=25):
        import health
        try:
            out = self._fetch(url, timeout)
        except ValueError:
            raise
        except Exception as e:
            health.record(url, False, str(e)[:120] or e.__class__.__name__)
            raise
        health.record(url, True)
        return out

    def page(self, url, timeout=30):
        """Opens a Reddit page in the hidden window, as a visitor would, and reads the posts shown on it."""
        import health
        import webview
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.netloc not in ("www.reddit.com", "old.reddit.com"):
            raise ValueError("only Reddit pages are read this way")
        try:
            with self.lock:
                self.ready.clear()
                if self.win is None:
                    self.win = webview.create_window("Masterlog · Reddit reader", url, hidden=True, width=1024, height=900)
                    self.win.events.loaded += lambda *a: self.ready.set()
                else:
                    self.win.load_url(url)
                self.origin = None
                if not self.ready.wait(timeout):
                    raise TimeoutError("Reddit's page didn't load")
                self.origin = f"https://{u.netloc}"
                rows, title, end = [], "", time.time() + 10
                while time.time() < end:
                    rows, title = read_reddit_page(self.win)
                    if rows:
                        break
                    time.sleep(1)
                if not rows:
                    raise IOError("Reddit's page showed no posts" + (f" (it said: {title[:60]})" if title else ""))
        except Exception as e:
            health.record(url, False, str(e)[:120] or e.__class__.__name__)
            raise
        health.record(url, True)
        return rows

    def forget(self):
        """Open the page again next time (after you signed in or passed Reddit's check in the Reddit window)."""
        self.origin = None

    def _fetch(self, url, timeout):
        import webview
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or not (u.netloc in self.HOSTS or u.netloc.endswith(self.HOST_SUFFIXES)):
            raise ValueError("only Reddit, Map Genie and game wiki pages are read this way")
        origin = f"https://{u.netloc}"
        # Reddit checks a visitor on its first page view, so the window opens the subreddit itself (as you would)
        # before reading its listing; other sites only need any page on the same site
        sub = re.match(r"/r/([A-Za-z0-9_]+)", u.path) if "reddit" in u.netloc else None
        first = origin + (f"/r/{sub.group(1)}/new/" if sub else "/robots.txt")
        with self.lock:
            if self.win is None or self.origin != origin:
                self.ready.clear()
                if self.win is None:
                    self.win = webview.create_window("Masterlog · Reddit reader", first, hidden=True, width=480, height=320)
                    self.win.events.loaded += lambda *a: self.ready.set()
                else:
                    self.win.load_url(first)
                self.origin = origin
                if not self.ready.wait(timeout):
                    self.origin = None
                    raise TimeoutError("Reddit didn't load")
            path = url[len(origin):]
            accept = ("application/atom+xml,application/xml;q=0.9" if ".rss" in u.path else "application/json") if "reddit" in u.netloc else "text/html,application/json,*/*"
            # same-origin fetch inside the page, so it goes out exactly like the browser's own request
            self.win.evaluate_js("window.__ml = null; fetch(" + json.dumps(path) + ", {credentials: 'include', headers: {Accept: " + json.dumps(accept) + "}})"
                                 ".then(r => r.ok ? r.text() : Promise.reject('HTTP ' + r.status))"
                                 ".then(t => { window.__ml = {ok: true, t: t}; }).catch(e => { window.__ml = {ok: false, e: String(e)}; }); 1")
            end = time.time() + timeout
            while time.time() < end:
                r = self.win.evaluate_js("window.__ml")
                if r:
                    if not r.get("ok"):
                        if re.search(r"\b(403|429)\b", str(r.get("e"))):
                            self.origin = None   # turned away: open the page again next time, like a fresh visit
                        raise IOError(r.get("e") or "Reddit refused")
                    return r.get("t") or ""
                time.sleep(0.3)
            raise TimeoutError("Reddit didn't answer")


class ItchBridge:
    """The only thing itch.io pages opened inside Masterlog can do: add the game you're looking at to your wishlist."""

    def __init__(self, api):
        self._api = api
        self._last = 0

    def add_to_wishlist(self, url, title):
        host = urllib.parse.urlparse(url or "").netloc.lower()
        if not (host == "itch.io" or host.endswith(".itch.io")) or not (title or "").strip():
            return {"error": "Open a game's page on itch.io first."}
        if time.time() - self._last < 2:
            return {"error": "One at a time."}
        self._last = time.time()
        name = re.sub(r"\s+by\s+.+$", "", title.split(" - itch.io")[0].split(" by ")[0]).strip()[:120]
        client = self._api._db()
        try:
            client.add("games", {"name": name, "status": "Wishlist", "platform": "itch.io", "play_on": "PC", "format": "Digital", "store_link": url.split("?")[0]})
            self._api._itch_added.append(name)
            return {"ok": True, "name": name}
        except Exception as e:
            return {"error": str(e)}


class Api:
    """Every public method here can be called from the page as window.pywebview.api.<name>()."""

    def __init__(self):
        self._dir = data_dir()
        import health
        health.install(self._dir)   # note which outside sources answer (Settings → Sources)
        import diag
        diag.install(self._dir)     # keep recent errors for Settings → Source status → Copy diagnostics
        self._settings_path = os.path.join(self._dir, "settings.json")
        self._cache_path = os.path.join(self._dir, "last_sync.json")
        self._settings = dict(DEFAULTS)
        try:
            with open(self._settings_path, encoding="utf-8") as f:
                self._settings.update(json.load(f))
        except Exception:
            pass
        # the sheet's secret key and the SteamGridDB key live in the encrypted vault, never in settings.json
        self._vault = vault.Vault(self._dir)
        legacy = {k: self._settings.get(k) for k in SECRET_SETTINGS if self._settings.get(k)}
        stored = self._vault.get("settings_secrets") or {}
        if legacy and any(stored.get(k) != v for k, v in legacy.items()):
            self._vault.set("settings_secrets", {**stored, **legacy})
            stored = self._vault.get("settings_secrets") or {}
        for k in SECRET_SETTINGS:
            if stored.get(k):
                self._settings[k] = stored[k]
        if legacy:
            self._write_settings()   # takes them out of the plain file
        self._art = art.Art(self._dir)
        self._art.sgdb_key = self._settings.get("sgdb_key", "")
        self._serve_covers()
        self._igdb = igdb.IGDB(self._vault)
        self._art.igdb = self._igdb
        self._art.meta_lookup = self._meta
        self._art.mc_cover = lambda name: _safe(info.mc_cover, name)
        self._igdb.meta_lookup = self._meta
        self._info = info.Info(self._dir, self._art, self._igdb)
        import goty
        import lore
        self._goty = goty.Goty(self._dir, lore._json)
        self._info.youtube_key = lambda: (self._vault.get("youtube") or {}).get("key")
        self._feeds = feeds.Feeds()
        import events
        self._events = events.Events(self._dir, self._feeds)
        feeds.REDDIT_APP["id"] = (self._vault.get("reddit") or {}).get("id")
        self._family = family.Family(self._dir, self._vault)
        self._friends = friends.Friends(self._dir)
        self._assistant = assistant.Assistant(self)
        self._browser = BrowserFetch()
        import logos
        self._logos = logos.Logos(self._dir)
        import cards
        self._cards = cards.Cards(self._dir, self._browser.get)
        accounts.IDLE = self._cards.idle_minutes   # idled time comes off the Steam hours Masterlog shows
        atexit.register(self._cards.shutdown)
        feeds.BROWSER_FETCH["fn"] = self._browser.get
        feeds.BROWSER_PAGE["fn"] = self._browser.page
        import guides
        guides.BROWSER = self._browser.get
        self._twitch = twitch.Twitch(self._igdb)
        self._deals = deals.Deals(self._art, self._dir)
        self._deals.ebay = deals.Ebay(self._vault)
        self._renamed = []   # official-title renames done in the background, for the page to announce
        self._itch_added = []
        threading.Thread(target=self._deals_loop, daemon=True).start()
        self._names_path = os.path.join(self._dir, "names.json")
        try:
            with open(self._names_path, encoding="utf-8") as f:
                self._names = json.load(f)
        except Exception:
            self._names = {}
        threading.Thread(target=self._names_loop, daemon=True).start()
        self._accounts = accounts.Accounts(self._dir, self._vault, self._settings)
        threading.Thread(target=self._account_loop, daemon=True).start()
        threading.Thread(target=self._reminder_loop, daemon=True).start()
        self._updater = updater.Updater()
        self._updater.cleanup()
        self._now, self._steam_now, self._last_session = None, None, None
        self._sync_lock = threading.Lock()
        self._mod_lock = threading.Lock()
        self._client = None
        self._window = None
        # 2.1: your library lives in a database on this device and syncs through your Drive (store.py, cloud.py)
        if not self._settings.get("sync_device"):
            self._settings["sync_device"] = secrets.token_hex(8)
            self._write_settings()
        self._store = storemod.Store(self._dir, self._settings["sync_device"])
        self._cloud = cloud.Cloud(self, self._store, self._settings["sync_device"], socket.gethostname()[:40])
        atexit.register(lambda: self._cloud.flush(5))
        self._cloud.start()

    def _serve_covers(self):
        """Covers go to the page as local file URLs, not as huge inline strings: much lighter on memory."""
        folder, token = self._art.dir, secrets.token_urlsafe(16)
        app = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self):
                if self.path.split("?", 1)[0] == f"/{token}/~ambience":
                    return self._ambience()
                if self.path.startswith("/ui/"):
                    return self._ui()
                return super().do_GET()

            def _ui(self):
                """The app's own page, served from http://localhost so embedded Twitch and YouTube players accept it."""
                rel = urllib.parse.unquote(self.path[4:].split("?", 1)[0]).strip("/") or "index.html"
                parts = rel.split("/")
                # the page's own files, its scripts (js) and pictures (img); nothing else, and never outside the ui folder
                if len(parts) > 2 or (len(parts) == 2 and parts[0] not in ("img", "js")) or any(p in ("", ".", "..") for p in parts):
                    return self.send_error(404)
                name = parts[-1]
                types = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                         ".png": "image/png", ".svg": "image/svg+xml", ".webp": "image/webp", ".jpg": "image/jpeg"}
                ext = os.path.splitext(name)[1].lower()
                path = resource(os.path.join("ui", *parts))
                if ext not in types or not os.path.isfile(path):
                    return self.send_error(404)
                with open(path, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", types[ext])
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                http.server.BaseHTTPRequestHandler.end_headers(self)
                self.wfile.write(body)

            def _ambience(self):
                path = app._ambience_file()
                if not path:
                    return self.send_error(404)
                size = os.path.getsize(path)
                start, end = 0, size - 1
                rng = self.headers.get("Range", "")
                if rng.startswith("bytes="):
                    a, _, b = rng[6:].split(",")[0].partition("-")
                    try:
                        if a:
                            start, end = int(a), (int(b) if b else size - 1)
                        elif b:
                            start = max(0, size - int(b))
                    except ValueError:
                        start, end = 0, size - 1
                    end = min(end, size - 1)
                    if start > end:
                        self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
                    self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                else:
                    self.send_response(200)
                self.send_header("Content-Type", AUDIO_TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream"))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(end - start + 1))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                http.server.BaseHTTPRequestHandler.end_headers(self)
                try:
                    with open(path, "rb") as f:
                        f.seek(start)
                        left = end - start + 1
                        while left > 0:
                            chunk = f.read(min(256 * 1024, left))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def __init__(self, *a, **k):
                super().__init__(*a, directory=folder, **k)

            def translate_path(self, path):
                path = path.split("?", 1)[0]
                if not path.startswith(f"/{token}/"):
                    return os.path.join(folder, "__denied__")
                name = os.path.basename(urllib.parse.unquote(path[len(token) + 2:]))
                return os.path.join(folder, name) if name and not name.startswith(".") else os.path.join(folder, "__denied__")

            def end_headers(self):
                self.send_header("Cache-Control", "max-age=31536000, immutable")
                self.send_header("Access-Control-Allow-Origin", "*")
                super().end_headers()

            def log_message(self, *a):
                pass

        try:
            class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
                daemon_threads = True
            srv = Server(("127.0.0.1", 0), Handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self._art.url_base = f"http://127.0.0.1:{srv.server_address[1]}/{token}/"
            self._ambience_url = self._art.url_base + "~ambience"
            self._ui_url = f"http://localhost:{srv.server_address[1]}/ui/index.html"
            self._ui_host = "localhost"
        except Exception:
            self._art.url_base = None  # fall back to inline images

    # ----- settings -----
    def get_settings(self):
        g = getattr(self, "_guard", None)
        if g and not g.ready:
            g.loaded()          # the page drew and made its first call: this start worked
        s = {k: v for k, v in self._settings.items() if k not in PRIVATE}
        s["has_sgdb_key"] = bool(self._settings.get("sgdb_key"))
        s["has_igdb"] = self._igdb.configured()
        s["has_youtube"] = self._vault.has("youtube")
        s["has_reddit"] = self._vault.has("reddit")
        s["has_nexus"] = self._vault.has("nexus")
        s["sealed"] = bool(self._vault.get("sync"))
        s["has_ebay"] = self._deals.ebay.configured() if getattr(self, "_deals", None) else False
        s["connected"] = bool(sheet.is_script_link(self._settings.get("sheet_url")) and self._settings.get("sheet_key"))
        s["link_kind"] = "script" if sheet.is_script_link(self._settings.get("sheet_url")) else ("csv" if self._settings.get("sheet_url") else "")
        s["data_dir"] = self._dir
        s["ambience"] = self._ambience_info()
        s["version"] = VERSION
        s["script"] = self._script_status()
        import tray
        s["tray_available"] = tray.available()
        s["start_with_windows"] = tray.startup_enabled()
        s["can_autostart"] = bool(tray.startup_command())
        s["launched_hidden"] = bool(getattr(self, "_start_hidden", False))
        return s

    def _write_settings(self):
        secrets_now = {k: self._settings.get(k) or "" for k in SECRET_SETTINGS}
        v = getattr(self, "_vault", None)
        if v is not None and (v.get("settings_secrets") or {}) != secrets_now:
            v.set("settings_secrets", secrets_now)
        plain = {k: val for k, val in self._settings.items() if k not in SECRET_SETTINGS}
        tmp = self._settings_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(plain, f, indent=2)
        os.replace(tmp, self._settings_path)

    def save_settings(self, new):
        new = dict(new or {})
        if not new.get("sgdb_key"):
            new.pop("sgdb_key", None)  # empty field = keep the saved key
        if new.get("clear_sgdb_key"):
            new["sgdb_key"] = ""
        new.pop("clear_sgdb_key", None)
        result = {}
        link = (new.get("sheet_url") or "").strip()
        if "sheet_url" in new and link != self._settings.get("sheet_url"):
            self._settings["sheet_url"] = link
            self._settings["sheet_key"] = ""
            self._client = None
            self._settings.pop("pair_pending", None)
            if sheet.is_script_link(link):
                try:
                    c = sheet.ScriptClient(link)
                    if not self._vault.get("device"):
                        self._vault.set("device", pair.new_device())
                    out = c.pair(socket.gethostname(), self._vault.get("device")["pub"])
                    if out.get("key"):
                        self._settings["sheet_key"] = c.key
                        result["paired"] = out.get("title") or True
                    elif out.get("need_code"):
                        result["need_code"] = out.get("title") or True
                    elif out.get("pending"):
                        # another PC already uses this sheet: wait until you allow this one in the sheet
                        self._settings["pair_pending"] = {"id": out["pending"], "code": out.get("code"), "title": out.get("title"), "tab": out.get("tab")}
                        result["pending"] = self._settings["pair_pending"]
                except Exception as e:
                    result["pair_error"] = str(e)
        region = (self._settings.get("steam_cc"), self._settings.get("ps_locale"), self._settings.get("eshop_country"), self._settings.get("xbox_market"))
        for k in ("sgdb_key",) + PREFS:
            if k in new:
                self._settings[k] = new[k]
        if region != (self._settings.get("steam_cc"), self._settings.get("ps_locale"), self._settings.get("eshop_country"), self._settings.get("xbox_market")):
            self._deals.state["t"] = 0      # new region: fetch prices again
            for e in self._deals.state.get("games", {}).values():
                e.pop("ps", None)
                e.pop("xbox", None)
                e.pop("steam_ends", None)
                e.pop("eshop", None)
        self._art.sgdb_key = self._settings.get("sgdb_key", "")
        self._write_settings()
        if "start_with_windows" in new:
            import tray
            err = tray.set_startup(bool(new["start_with_windows"]))
            if err:
                result["startup_error"] = err
        if "close_to_tray" in new:
            if self._settings.get("close_to_tray"):
                self._tray_start()
            elif self._window and not getattr(self, "_start_hidden", False):
                self._tray_stop()
        s = self.get_settings()
        s.update(result)
        return s

    def pair_poll(self):
        """While you're allowing this PC in the sheet: has it been allowed yet?"""
        pend = self._settings.get("pair_pending")
        if not pend:
            return {"none": True}
        try:
            c = sheet.ScriptClient(self._settings.get("sheet_url") or "")
            out = c.device_poll(pend["id"])
        except Exception as e:
            if getattr(e, "code", None) in ("denied", "gone"):
                self._settings.pop("pair_pending", None)
                self._write_settings()
                return {"error": str(e)}
            return {"waiting": True, "code": pend.get("code"), "note": str(e)}
        if out.get("key"):
            self._settings["sheet_key"] = out["key"]
            self._settings["joined"] = True      # account keys come sealed from your other PC
            self._settings.pop("pair_pending", None)
            self._client = None
            self._write_settings()
            return {"ok": True, "title": out.get("title")}
        return {"waiting": True, "code": pend.get("code")}

    def pair_cancel(self):
        self._settings.pop("pair_pending", None)
        self._settings["sheet_url"] = ""
        self._write_settings()
        return True

    def set_pref(self, key, value):
        if key in PREFS:
            self._settings[key] = value
            self._write_settings()
        return True

    # ----- data -----
    def cached(self):
        if self._store.ready:
            return getattr(self, "_last_data", None) or self.sync()
        try:
            with open(self._cache_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None

    def _script(self):
        url, key = self._settings.get("sheet_url"), self._settings.get("sheet_key")
        if not (sheet.is_script_link(url) and key):
            return None
        if not self._client or self._client.url != url.strip():
            self._client = sheet.ScriptClient(url, key)
        return self._client

    def _db(self):
        return self._store

    def sync(self):
        """Your library from this device's database: instant, and works offline. The first time 2.1 runs, it's
        filled from your other devices (if they're already on 2.1) or from your sheet, once."""
        with self._sync_lock:
            try:
                if not self._store.ready:
                    self._first_fill()
                data = self._store.read()
            except Exception as e:  # report, keep showing the last good data
                return {"error": str(e) or e.__class__.__name__, "code": getattr(e, "code", None)}
            client = self._script()
            data["can_edit"] = True
            data["local"] = True
            data["cloud"] = self._cloud.status()
            info = self._script_info(client) if client else None
            if info:
                data["script_version"] = info.get("v")
                self._maybe_update_script(client, info.get("v") or 10)
                data["script_bundled"] = self._script_bundled()[0]
                data["script_status"] = self._script_status()
                note = getattr(self, "_script_note", None)
                if note:
                    data["script_note"], self._script_note = note, None
            data["state_changed"] = getattr(self, "_state_changed", False)
            self._state_changed = False
            if not data["ranking"]:
                data["ranking"] = [{"rank": i + 1, "game": n} for i, n in enumerate(self._local_ranking())]
                data["ranking_local"] = True
            data["synced_at"] = self._cloud.last_ok or time.time()
            data["playthroughs"] = data.pop("plays")
            data["playthroughs_options"] = data.pop("plays_options")
            saver.save_later(self._cache_path, lambda d=data: d)     # what the assistant, backups and lookups read
            self._last_data = data
            return data

    def _first_fill(self):
        client = self._script()
        link = self._settings.get("sheet_url") or ""
        if client:
            self._cloud.run()                         # your other devices may already have it all
            if any(True for _ in self._store.rows):
                self._store.set_meta("imported", {"t": time.time(), "from": "devices"}, local=True)
                return
            if self._cloud.state == "nokey" and self._cloud.others:
                # your library is already in sync on other devices: wait for their key rather than import the
                # sheet a second time (its rows wouldn't match theirs, and every game would show up twice)
                e = RuntimeError("Waiting for one of your other devices to send the encryption key. Open Masterlog there; this fills in by itself.")
                e.code = "nokey"
                raise e
            raw, ranking, title, options = storemod.raw_from_script(client)
            if ranking is None and self._settings.get("ranking"):
                ranking = self._settings["ranking"]
            self._store.import_sheet(raw, ranking, title, options)
        elif link and not sheet.is_script_link(link):
            self._store.import_sheet(storemod.raw_from_csv(link), self._settings.get("ranking"))
        elif sheet.is_script_link(link):
            raise PermissionError("the app isn't paired with the sheet's script yet. Open Settings and paste the Web app link again.")
        else:
            self._store.set_meta("imported", {"t": time.time(), "from": "nothing"}, local=True)   # a fresh start: nothing to import

    def _script_info(self, client, force=False):
        """The connection script's version and what it can do, asked at most once a day."""
        info = self._settings.get("script_info") or {}
        if not force and info.get("url") == client.url and time.time() - info.get("t", 0) < 24 * 3600:
            return info
        try:
            out = client._call(body={"action": "hello", "key": client.key}, timeout=30)
            info = {"v": int(out.get("script") or 11), "totp": bool(out.get("totp")), "sheet": bool(out.get("sheet")), "t": time.time(), "url": client.url}
        except Exception as e:
            if "Unknown action" not in str(e):
                return info or None
            info = {"v": 10, "totp": False, "sheet": True, "t": time.time(), "url": client.url, "old": True}
        self._script_current = info["v"]
        self._settings["script_info"] = info
        self._write_settings()
        return info

    # ----- your ranking -----
    def _local_ranking(self):
        r = self._settings.get("ranking")
        if r is None:
            with open(resource("top100.txt"), encoding="utf-8") as f:
                r = [l.strip() for l in f if l.strip()]
        return r

    def save_ranking(self, names):
        """Saves the order on this device; it reaches your other devices with the rest."""
        names = [n for n in (names or []) if (n or "").strip()]
        self._store.rank(names)
        return {"ok": True, "where": "device"}

    def edit(self, tab, row, name, changes, force=None):
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        try:
            if not client.headers:
                client.read()
            before = next((g for g in self._sheet_games() if g.get("row") == row), None) if tab == "games" and "hours" in changes else None
            out = client.update(tab, row, name, changes, force=force if isinstance(force, list) else None)
            if before and not (self._facts().get(name) or {}).get("minutes"):
                try:
                    d = (float(changes.get("hours") or 0) - float(before.get("hours") or 0)) * 60
                    if 0 < d <= 24 * 60:
                        self._log(name, d, "You")
                except (TypeError, ValueError):
                    pass
            new = (changes.get("name") or "").strip()
            if tab == "games" and new and new != name:
                for p in client.read().get("plays") or []:   # keep replays attached to the renamed game
                    if p["game"] == name:
                        client.update("plays", p["row"], name, {"game": new})
                self._art.rename_custom(name, new)
            return out
        except Exception as e:
            return {"error": str(e)}

    # ----- deleting (with undo) -----
    def delete_item(self, tab, row, name):
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        try:
            out = client.delete(tab, row, name)
        except Exception as e:
            return {"error": str(e)}
        if not hasattr(self, "_deleted"):
            self._deleted = {}
        tok = secrets.token_hex(6)
        self._deleted[tok] = out.get("deleted")
        return {"ok": True, "undo": tok}

    def undo_delete(self, tok):
        d = getattr(self, "_deleted", {}).pop(tok, None)
        client = self._db()
        if not d or not client:
            return {"error": "That can't be undone any more."}
        try:
            client.restore(d)
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    # ----- Top 100 games that aren't in your library yet -----
    def _guess_platform(self, name):
        """Where you have it, going by your linked accounts; otherwise PC (Other), for you to change."""
        for src, entry in (self._accounts.state.get("sources") or {}).items():
            for a in entry.get("games") or []:
                if a.get("platform") and art.same_title(name, a.get("name", ""), 0.85):
                    return a["platform"]
        return "PC (Other)"

    def add_from_ranking(self, names):
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        try:
            if not client.headers:
                client.read()
        except Exception as e:
            return {"error": str(e)}
        added, failed = [], []
        for n in (names or [])[:25]:
            n = (n or "").strip()
            if not n:
                continue
            plat = self._guess_platform(n)
            live = self._is_live_service(n)
            try:
                if live:   # a live-service game is never "finished"; it goes in your library as one
                    out = client.add("games", {"name": n, "status": "Library", "platform": plat, "format": "Digital",
                                               "type": "Live service", "notes": "Added from your Top 100"})
                else:
                    out = client.add("games", {"name": n, "status": "Completed", "platform": plat, "format": "Digital",
                                               "notes": "Added from your Top 100"}, finished_unknown=True)
                added.append({"name": n, "platform": plat, "row": out.get("row"), "live": live})
            except Exception as e:
                failed.append({"name": n, "error": str(e)})
        return {"added": added, "failed": failed}

    LIVE_SERVICE = {"rainbow six siege", "tom clancys rainbow six siege", "fortnite", "apex legends", "warframe", "destiny 2",
                    "counter strike 2", "counter strike global offensive", "dota 2", "valorant", "league of legends", "overwatch 2",
                    "overwatch", "pubg battlegrounds", "playerunknowns battlegrounds", "rocket league", "team fortress 2",
                    "world of warcraft", "final fantasy xiv online", "final fantasy xiv", "path of exile", "path of exile 2",
                    "marvel rivals", "the finals", "deadlock", "dead by daylight", "sea of thieves", "call of duty warzone",
                    "gta online", "grand theft auto online", "runescape", "old school runescape", "minecraft", "roblox",
                    "genshin impact", "honkai star rail", "the elder scrolls online", "guild wars 2", "black desert",
                    "escape from tarkov", "hunt showdown", "hunt showdown 1896", "smite", "smite 2", "paladins", "splitgate",
                    "battlefield 2042", "helldivers 2", "lost ark", "new world", "star wars the old republic", "eve online"}

    def _is_live_service(self, name):
        if info._norm(name) in {info._norm(x) for x in self.LIVE_SERVICE}:
            return True
        try:   # Steam: an online-only game with no single-player is played, not finished
            appid = self._art.steam_appid(name)
            d = info.steam_details(appid) if appid else None
            cats = {c.get("description", "").lower() for c in (d or {}).get("categories") or []}
            genres = {g.get("description", "").lower() for g in (d or {}).get("genres") or []}
            return bool(cats) and "single-player" not in cats and ("massively multiplayer" in genres or "free to play" in genres
                                                                  or "online pvp" in cats or "mmo" in cats)
        except Exception:
            return False

    def add(self, tab, values, force=None):
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        try:
            if not client.headers:
                client.read()
            return client.add(tab, values, force=force if isinstance(force, list) else None)
        except Exception as e:
            return {"error": str(e)}

    # ----- art, info & links -----
    def cover(self, name, platform=""):
        try:
            return self._art.cover(name, platform or "", self._cover_hints(name))
        except Exception:
            return None

    def cover_options(self, name, platform="", query=""):
        """Covers to choose from in the app: official store art first, then IGDB and SteamGridDB."""
        try:
            return {"items": self._art.candidates(name, platform or "", self._cover_hints(name), (query or "").strip() or None)}
        except Exception as e:
            return {"items": [], "error": str(e)}

    def pick_cover(self, name, url):
        try:
            return {"uri": self._art.set_from_url(name, url)}
        except Exception as e:
            return {"error": str(e)}

    def book_cover(self, title, author=""):
        try:
            return self._art.book_cover(title, author)
        except Exception:
            return None

    # the same cover tools for books
    def book_cover_options(self, book, query=""):
        try:
            return {"items": self._art.book_candidates(book.get("name", ""), book.get("author", ""), (query or "").strip() or None)}
        except Exception as e:
            return {"items": [], "error": str(e)}

    def pick_book_cover(self, book, url):
        try:
            return {"uri": self._art.set_book_from_url(book.get("name", ""), book.get("author", ""), url)}
        except Exception as e:
            return {"error": str(e)}

    def set_book_cover(self, book):
        import webview
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Images (*.png;*.jpg;*.jpeg;*.webp)",))
        if not paths:
            return None
        try:
            return self._art.set_book_custom(book.get("name", ""), book.get("author", ""), paths[0])
        except Exception as e:
            return {"error": str(e)}

    def clear_book_cover(self, book):
        self._art.forget_book(book.get("name", ""), book.get("author", ""), mine_too=True)
        return self.book_cover(book.get("name", ""), book.get("author", ""))

    def refresh_book(self, book):
        """Fetch a book's cover, ratings and description again."""
        title, author = book.get("name", ""), book.get("author", "")
        self._art.forget_book(title, author)
        self._info.cache.forget(art.Art.book_key(title, author))
        return {"ok": True, "uri": self.book_cover(title, author)}

    def links(self, game):
        facts = self._facts().get(game.get("name"), {})
        appid = facts.get("appid")
        if not appid:
            try:
                appid = self._art.steam_appid(game.get("name", ""))
            except Exception:
                pass
        return art.links_for(game, appid, facts.get("heroic"), xbox_id=facts.get("xbox_id"), gamepass=self._deals.gamepass_of(game.get("name")))

    def hero(self, name):
        try:
            return self._art.hero(name)
        except Exception:
            return None

    def about(self, game):
        return _safe(self._info.about, game) or {}

    def set_cover(self, name):
        import webview
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Images (*.png;*.jpg;*.jpeg;*.webp)",))
        if not paths:
            return None
        try:
            return self._art.set_custom(name, paths[0])
        except Exception as e:
            return {"error": str(e)}

    # ----- ambience track -----
    def _ambience_file(self):
        p = self._settings.get("ambience_path") or ""
        return p if p and os.path.isfile(p) else None

    def _ambience_info(self):
        p = self._ambience_file()
        if not p or not getattr(self, "_ambience_url", None):
            return None
        marks = audio_marks(p)
        return {"url": f"{self._ambience_url}?v={int(os.path.getmtime(p))}", "name": self._settings.get("ambience_name") or os.path.basename(p), **marks}

    def choose_ambience(self):
        import shutil
        import webview
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Audio (*.mp3;*.ogg;*.opus;*.m4a;*.aac;*.wav;*.flac;*.webm)",))
        if not paths:
            return None
        src = paths[0]
        ext = os.path.splitext(src)[1].lower()
        if ext not in AUDIO_TYPES:
            return {"error": "That isn't an audio file Masterlog can play."}
        try:
            dest = src
            if os.path.getsize(src) <= COPY_LIMIT:
                os.makedirs(os.path.join(self._dir, "audio"), exist_ok=True)
                for old in os.listdir(os.path.join(self._dir, "audio")):
                    if old.startswith("ambience."):
                        os.remove(os.path.join(self._dir, "audio", old))
                dest = os.path.join(self._dir, "audio", "ambience" + ext)
                shutil.copyfile(src, dest)
            self._settings["ambience_path"] = dest
            self._settings["ambience_name"] = os.path.basename(src)
            self._write_settings()
        except OSError as e:
            return {"error": f"Couldn't use that file: {e}"}
        info_ = self._ambience_info()
        if info_:
            info_["name"] = os.path.basename(src)
        return {"ambience": info_}

    def clear_ambience(self):
        self._settings["ambience_path"] = ""
        self._write_settings()
        return {"ambience": None}

    def clear_cover(self, name):
        self._art.clear_custom(name)
        return self.cover(name)

    # ----- linked accounts -----
    def _meta(self, name):
        """Developer and publisher from your sheet, used to double-check every store match."""
        c = getattr(self, "_meta_cache", None)
        if not c or time.time() - c[0] > 60:
            c = (time.time(), {art._norm(g["name"]): {"developer": g.get("developer"), "publisher": g.get("publisher"),
                                                       "release": g.get("release")} for g in self._sheet_games()})
            self._meta_cache = c
        return c[1].get(art._norm(name))

    def _sheet_games(self):
        data = self.cached() or {}
        return data.get("games") or []

    def _facts(self):
        """What your linked accounts say about each sheet game. Kept for a minute: covers ask for it a lot."""
        c = getattr(self, "_facts_cache", None)
        if c and time.time() - c[0] < 60:
            return c[1]
        try:
            facts = self._accounts.match(self._sheet_games())["facts"]
        except Exception:
            facts = {}
        for name, f in facts.items():
            if f.get("appid"):
                self._art.remember_appid(name, f["appid"])
        self._facts_cache = (time.time(), facts)
        return facts

    def _cover_hints(self, name):
        f = self._facts().get(name) or {}
        return {"appid": f.get("appid"), "ps_art": f.get("ps_art"), "xbox_art": f.get("xbox_art"), "xbox_id": f.get("xbox_id")}

    def accounts_status(self):
        return self._accounts.status()

    def link_account(self, source, a="", b=""):
        try:
            fn = {"steam": lambda: self._accounts.link_steam(a, b), "psn": lambda: self._accounts.link_psn(a),
                  "heroic": self._accounts.link_heroic, "itch": lambda: self._accounts.link_itch(a), "xbox": self._accounts.link_xbox,
                  "ea": lambda: self._accounts.link_local("ea"), "ubisoft": lambda: self._accounts.link_local("ubisoft")}[source]
            out = fn()
            if out.get("pending"):
                return out      # Xbox: you finish signing in on Microsoft's page; xbox_link_poll() picks it up
            self._write_settings()
            threading.Thread(target=self._accounts.sync, daemon=True).start()
            return out
        except Exception as e:
            return {"error": str(e) or e.__class__.__name__}

    def xbox_link_poll(self):
        """Whether you've finished signing in at microsoft.com/link yet."""
        out = self._accounts.xbox_poll()
        if out.get("who"):
            threading.Thread(target=self._accounts.sync, daemon=True).start()
        return out

    def unlink_account(self, source):
        self._accounts.unlink(source)
        self._write_settings()
        return self._accounts.status()

    def accounts_sync(self):
        threading.Thread(target=self._accounts.sync, daemon=True).start()
        return True

    def accounts_nudge(self, manual=False):
        """Masterlog came back to the front, or you pressed Sync: anything new on Steam? The button checks every other
        account too, in the background. True when the window should read the accounts again."""
        changed = self._accounts.check_steam(gap=5 if manual else 60)
        if changed:
            self._facts_cache = None
        if manual and not self._accounts.running and time.time() - self._accounts.full_t > 120:
            threading.Thread(target=self._accounts.sync, daemon=True).start()
        return changed or manual

    def account_data(self):
        try:
            out = dict(self._accounts.match(self._sheet_games()))
        except Exception as e:
            return {"facts": {}, "candidates": [], "new": [], "error": str(e)}
        out["expired"] = self._accounts.expired()   # the window says so once a day, not only in Settings → Accounts
        return out

    def accounts_seen(self):
        self._accounts.mark_seen()
        return True

    def candidate_cover(self, name, platform="", appid=None, art_url=None):
        """Cover for a game that's on your account but not in the sheet yet, so you can recognise it."""
        try:
            return self._art.cover(name, platform or "", {"appid": appid, "ps_art": art_url, "xbox_art": art_url})
        except Exception:
            return None

    def hide_games(self, ids, restore=False):
        """Never suggest these again (or bring them back)."""
        return {"hidden": self._accounts.blacklist(ids or [], remove=bool(restore))}

    def hidden_games(self):
        bl = set(self._accounts.state.get("blacklist") or [])
        out = []
        for src, e in self._accounts.state["sources"].items():
            for a in (e.get("games") or []) + (e.get("wishlist") or []):
                if a["id"] in bl:
                    out.append(dict(a, source=src))
        return out

    def import_games(self, items):
        """Adds games found on your accounts to the sheet."""
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        added, failed = [], []
        if not client.headers:
            client.read()
        for it in items or []:
            values = {"name": it["name"], "status": "Wishlist" if it.get("wishlist") else (it.get("status") or "Library"), "platform": it.get("platform") or "Steam",
                      "format": "Digital"}
            if it.get("platform") in ("Steam", "GOG", "Epic Games", "EA", "Ubisoft Connect", "itch.io", "PC (Other)", xbox.PC):
                values["play_on"] = "PC"
            if it.get("store_link"):
                values["store_link"] = it["store_link"]
            try:
                client.add("games", values)
                added.append(it["name"])
            except Exception as e:
                failed.append(f"{it['name']}: {e}")
        self._accounts.mark_seen()
        return {"added": added, "failed": failed}

    # ----- event reminders (2.2): a tray notification 2 days before, the day before, on the day, and 30 minutes before -----
    REMIND_BIG = {"tga", "sop", "direct", "xbox", "xbox_dd", "pcgs", "sgf", "fgs", "onl", "tennocon"}

    def remind_plan(self, ids, watch=None):
        """The events Home shows (after your Settings → Events choices); only these get reminders."""
        self._remind_ids = {str(i) for i in (ids or [])[:200]}
        return True

    def _reminder_loop(self):
        time.sleep(90)
        while True:
            try:
                self._reminder_tick()
            except Exception:
                pass
            try:
                self._retro_night_tick()
            except Exception:
                pass
            time.sleep(300)

    def _retro_night_tick(self, now=None):
        """Retro night: a tray reminder on your evening, an hour before and when it starts (Retro Bay → Retro night)."""
        rn = self._settings.get("retro_night") if isinstance(self._settings.get("retro_night"), dict) else {}
        if not rn.get("on") or not getattr(self, "_tray", None):
            return None
        now = now or time.time()
        lt = time.localtime(now)
        try:
            hh, mm = (int(x) for x in str(rn.get("time") or "20:00").split(":")[:2])
        except ValueError:
            hh, mm = 20, 0
        if lt.tm_wday != int(rn.get("day", 4)):
            return None
        start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
        d = start - now
        stage = "soon" if 0 < d <= 60 * 60 else "now" if -15 * 60 <= d <= 0 else None
        key = time.strftime("%Y-%m-%d", lt) + stage if stage else None
        if not stage or key in getattr(self, "_retro_told", set()):
            return None
        self._retro_told = getattr(self, "_retro_told", set()) | {key}
        nxt = str(rn.get("next") or "").strip()
        text = (f"Retro night in {max(1, round(d / 60))} minutes" if stage == "soon" else "It's retro night") + (f": {nxt} is up next." if nxt else ". Time to boot up the PS2.")
        self._tray.notify(text, "Masterlog: retro night")
        return text

    def _reminder_tick(self, now=None):
        prefs = self._settings.get("event_reminders") if isinstance(self._settings.get("event_reminders"), dict) else {}
        if prefs.get("off") or not getattr(self, "_tray", None):
            return []
        ids = getattr(self, "_remind_ids", None)
        if ids is None:
            return []
        now = now or time.time()
        watch = prefs.get("watch") if isinstance(prefs.get("watch"), dict) else {}
        path = os.path.join(self._dir, "reminders.json")
        try:
            with open(path, encoding="utf-8") as f:
                done = json.load(f)
        except (OSError, ValueError):
            done = {}
        sent = []
        for e in self._events.current(now, refresh=False)["events"]:
            if e["id"] not in ids:
                continue
            d, big = e["start"] - now, e["series"] in self.REMIND_BIG or e.get("custom") or e["series"].startswith("g:") or watch.get(e["id"])
            at = time.strftime("%H:%M", time.localtime(e["start"]))
            day = time.strftime("%A", time.localtime(e["start"]))
            if e["sale"]:      # a sale, once, on the day it starts
                stage, text = ("on", f"{e['title']} is on, until {time.strftime('%d %B', time.localtime(e['end'])).lstrip('0')}.") if e["state"] == "live" and now - e["start"] < 86400 else (None, None)
            elif not big or d <= 0:
                stage, text = None, None
            elif d <= 45 * 60:
                stage, text = "soon", f"Starting in {max(1, round(d / 60))} minutes: {e['title']}."
            elif d <= 14 * 3600 and time.localtime(e["start"]).tm_yday == time.localtime(now).tm_yday:
                stage, text = "today", f"Today: {e['title']} at {at}. Get ready!"
            elif d <= 36 * 3600:
                stage, text = "1d", f"Tomorrow: {e['title']} at {at}."
            elif d <= 60 * 3600:
                stage, text = "2d", f"In 2 days: {e['title']}, {day} at {at}."
            else:
                stage, text = None, None
            if stage and stage not in done.get(e["id"], []):
                done.setdefault(e["id"], []).append(stage)
                self._tray.notify(text, "Masterlog: coming up" if stage != "on" else "Masterlog: sale")
                sent.append(text)
        if sent:
            done = {k: v for k, v in list(done.items())[-300:]}
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(done, f)
            except OSError:
                pass
        return sent

    def _account_loop(self):
        """Every account each half hour; in between, one quick question to Steam every 5 minutes, unless Masterlog
        rests in the tray (it asks again when you open it)."""
        time.sleep(8)
        full = 0
        while True:
            try:
                if any(self._accounts.linked(s) for s in accounts.SOURCES):
                    if time.time() - full >= 29 * 60:
                        full = time.time()
                        self._accounts.sync()
                        self._facts_cache = None
                        self._log_account_minutes()
                    elif not (getattr(self, "_hidden", False) or getattr(self, "_start_hidden", False)) and self._accounts.check_steam(gap=240):
                        self._facts_cache = None
            except Exception:
                pass
            time.sleep(5 * 60)

    def ratings(self, game):
        return _safe(self._info.ratings, game)

    def dlcs(self, game):
        return _safe(self._info.dlcs, game) or []

    def wiki(self, game):
        return _safe(self._info.wiki, game)

    def news(self, game):
        return _safe(self._info.news, game) or []

    def media(self, game):
        return _safe(self._info.media, game) or {"shots": [], "videos": []}

    def set_igdb(self, client_id, secret):
        try:
            self._igdb.set_credentials(client_id, secret)
            return {"ok": True}
        except Exception as e:
            self._vault.set("igdb", None)
            return {"error": str(e) or "Couldn't connect to IGDB."}

    # ----- deals, prices and official titles -----
    def _deals_inputs(self):
        games = self._sheet_games()
        wish = [g for g in games if g.get("status") == "Wishlist"]
        owned = [g for g in games if g.get("status") in ("Playing", "Paused", "Library", "Completed", "Live service")]
        return wish, owned

    def _dlc_cached(self, game):
        e = self._info.cache.data.get("dlcs", {}).get(info.Info._key(game))
        return (e or {}).get("v") or []

    def _run_deals(self):
        wish, owned = self._deals_inputs()
        if not wish and not owned:
            return
        facts, wish_dlc = {}, []
        try:
            m = self._accounts.match(self._sheet_games())
            facts = m["facts"]
            for src, e in self._accounts.state["sources"].items():
                wish_dlc += [w["appid"] for w in e.get("wishlist") or [] if w.get("dlc")]
        except Exception:
            pass
        extra = {"appids": {n: f["appid"] for n, f in facts.items() if f.get("appid")}, "wish_dlc": wish_dlc, "owned_marks": self.dlc_marks()}
        self._deals.refresh(wish, owned, self._settings.get("steam_cc") or "GE", self._settings.get("ps_locale") or "en-us", self._dlc_cached,
                            extra=extra, eshop_country=self._settings.get("eshop_country") or "DE", xbox_market=self._settings.get("xbox_market") or "US",
                            news_lookup=lambda name: info.google_news(name, 20))
        self._apply_renames()
        self._check_alerts(notify=True)

    # ----- price alerts (alerts.py): a wishlist game at or under the price you set -----
    PS_CUR = {"en-gb": "GBP", "en-tr": "TRY", "tr-tr": "TRY", "en-ua": "UAH", "uk-ua": "UAH", "en-pl": "PLN", "pl-pl": "PLN", "de-de": "EUR", "en-ie": "EUR",
              "en-cy": "EUR", "en-gr": "EUR", "en-in": "INR", "en-ca": "CAD", "en-au": "AUD", "ru-ru": "RUB"}

    def _check_alerts(self, notify=False):
        import alerts
        mine = self._settings.get("price_alerts") or {}
        if not mine:
            return []
        wish = {g["name"] for g in self._sheet_games() if g.get("status") == "Wishlist"}
        mine = {k: v for k, v in mine.items() if k in wish}       # bought it, or took it off the wishlist: the alert rests
        st = self._deals.state
        hits, updated = alerts.check(mine, st.get("games") or {}, (st.get("rates") or {}).get("rates") or {},
                                     self.PS_CUR.get(self._settings.get("ps_locale") or "en-us", "USD"))
        fresh = [h for h in hits if h["new"]]
        if fresh:
            self._settings["price_alerts"] = {**(self._settings.get("price_alerts") or {}), **updated}
            self._write_settings()
            hidden = getattr(self, "_hidden", False) or getattr(self, "_start_hidden", False)
            if notify and hidden and getattr(self, "_tray", None):
                text = "; ".join(f"{h['name']}: {h['price']:.2f} {h['cur']} at {h['store']}" for h in fresh[:3])
                self._tray.notify(f"Price alert: {text}", "Masterlog price alert")
        return hits

    def price_alerts(self):
        """The alerts that are hit right now (Deals shows them; new ones get a toast)."""
        return _safe(self._check_alerts) or []

    def set_price_alert(self, name, price, cur="USD"):
        al = dict(self._settings.get("price_alerts") or {})
        if price in (None, "", 0):
            al.pop(name, None)
        else:
            al[name] = {"price": float(price), "cur": cur or "USD"}
        self._settings["price_alerts"] = al
        self._write_settings()
        return {"ok": True, "hits": self.price_alerts()}

    def _deals_loop(self):
        time.sleep(25)
        while True:
            try:
                self._backup_if_due()
                self._daily_snapshot()
            except Exception:
                pass
            try:
                if time.time() - (self._deals.state.get("t") or 0) > 3 * 3600:
                    self._run_deals()
            except Exception:
                pass
            time.sleep(20 * 60)

    def _apply_renames(self):
        """Wishlist games that got their official full title: renamed in the sheet (with undo in the app)."""
        props = self._deals.state.get("renames") or {}
        if not props or not self._settings.get("auto_names", True):
            return
        wish = {g["name"]: g for g in self._sheet_games() if g.get("status") == "Wishlist"}
        for old, hit in list(props.items()):
            g = wish.get(old)
            if not g or hit.get("done") or hit.get("undone") or hit.get("suggest"):
                continue   # titles only seen in the news wait for you to confirm them
            r = self.edit("games", g.get("row"), old, {"name": hit["name"]})
            if r and not r.get("error"):
                hit["done"] = time.time()
                self._renamed.append({"old": old, "new": hit["name"], "source": hit["source"], "row": g.get("row")})
                g2 = self._deals.state["games"].pop(old, None)
                if g2:
                    self._deals.state["games"][hit["name"]] = g2
        self._deals._remember()

    # ----- official titles for every game (fixes missing covers, manuals and ratings) -----
    def _names_loop(self):
        time.sleep(40)
        while True:
            try:
                self._fix_names()
            except Exception:
                pass
            time.sleep(30 * 60)

    def _fix_names(self):
        if not self._settings.get("auto_names", True):
            return
        games = [g for g in self._sheet_games() if g.get("type") != "Modded" and g.get("name")]
        # games with no cover go first: their name is the likeliest reason
        def missing(g):
            e = self._art.index.get(art._norm(g["name"]))
            return not (e and e.get("file"))
        games.sort(key=lambda g: not missing(g))
        checked = 0
        for g in games:
            k = art._norm(g["name"])
            e = self._names.get(k)
            if e and time.time() - e.get("t", 0) < (3 if missing(g) else 30) * 86400:
                continue
            hit = names.official_title(g["name"], self._meta(g["name"]), self._igdb, info.mc_search)
            self._names[k] = {"t": time.time(), "hit": hit}
            if hit and not self._names.get("undo:" + k):
                r = self.edit("games", g.get("row"), g["name"], {"name": hit["name"]})
                if r and not r.get("error"):
                    self._renamed.append({"old": g["name"], "new": hit["name"], "source": hit["source"], "row": g.get("row")})
                    self._art.forget(hit["name"])
            saver.save_later(self._names_path, lambda: self._names)
            checked += 1
            if checked >= 40:
                break
            time.sleep(1.5)

    def deals(self, force=False):
        wish, _ = self._deals_inputs()
        if force or (not self._deals.running and time.time() - (self._deals.state.get("t") or 0) > 3 * 3600):
            threading.Thread(target=self._run_deals, daemon=True).start()
        snap = self._deals.snapshot([g["name"] for g in wish], [g["name"] for g in self._sheet_games()])
        snap["links"] = {g["name"]: deals.physical_links(g["name"], g.get("platform")) for g in wish
                         if g.get("platform") in deals.PHYSICAL_LABEL}
        snap["running"] = self._deals.running or force
        return snap

    # ----- DLC you own (Steam doesn't share DLC ownership, so you tick it once; Steam wishlist DLC is spotted on its own) -----
    def _dlc_path(self):
        return os.path.join(self._dir, "dlc_owned.json")

    def dlc_marks(self):
        try:
            with open(self._dlc_path(), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def mark_dlc(self, game, dlc, owned):
        marks = self.dlc_marks()
        g = marks.setdefault(game, {})
        if owned:
            g[dlc] = True
        else:
            g.pop(dlc, None)
        tmp = self._dlc_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(marks, f, ensure_ascii=False)
        os.replace(tmp, self._dlc_path())
        return marks

    # ----- watch: Twitch streams and YouTube videos inside the app -----
    def watch(self, game):
        name = (game or {}).get("name", "")
        out = {"twitch": {"items": []}, "youtube": [], "host": getattr(self, "_ui_host", "127.0.0.1")}
        try:
            out["twitch"] = self._twitch.streams(name)
        except Exception as e:
            out["twitch"] = {"items": [], "error": str(e)}
        key = info.Info._key(game) + "|watch"
        hit = self._info.cache.get("watch", key)
        if hit is None:
            try:
                hit = youtube.videos(name, self._info.youtube_key())
                if hit:
                    self._info.cache.put("watch", key, hit)
            except Exception:
                hit = []
        out["youtube"] = hit or []
        return out

    # ----- modpacks from your mod managers -----
    def modpacks_scan(self):
        found = modpacks.scan((self._vault.get("nexus") or {}).get("key"))
        have = {art._norm(g["name"]) for g in self._sheet_games()}
        for p in found["items"]:
            p["name"] = f"{p['game']}: {p['profile']}"
            p["added"] = art._norm(p["name"]) in have
        return found

    def add_modpack(self, p):
        client = self._db()
        if not client:
            return {"error": "Your library isn't open on this PC yet. Try again in a moment."}
        if not client.headers:
            client.read()
        notes = f"{p.get('manager')} profile" + (f" · {p.get('mods')} mods" if p.get("mods") else "") + (f" · {p.get('detail')}" if p.get("detail") else "")
        values = {"name": p["name"], "status": "Playing", "platform": "PC (Other)" if p.get("game") == "Minecraft" else "Steam",
                  "play_on": "PC", "format": "Digital", "type": "Modded", "modded": True, "notes": notes}
        if str(p.get("url") or "").startswith("https://www.nexusmods.com/"):
            values["store_link"] = p["url"]
        try:
            client.add("games", values)
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    def refresh_game(self, game):
        """Fetch everything about one game again: cover, art, synopsis, ratings, DLC, trailers, news."""
        name = (game or {}).get("name", "")
        if not name:
            return False
        self._info.cache.forget(info.Info._key(game))
        self._art.forget(name)
        self._facts_cache = None
        # the usual reason info is missing: a name the stores don't use
        hit = _safe(names.official_title, name, self._meta(name), self._igdb, info.mc_search)
        if hit:
            g = next((x for x in self._sheet_games() if x["name"] == name), None)
            r = self.edit("games", (g or {}).get("row"), name, {"name": hit["name"]}) if g else None
            if r and not r.get("error"):
                self._art.forget(hit["name"])
                return {"renamed": hit["name"], "source": hit["source"], "row": g.get("row")}
        return {"ok": True}

    def apply_rename(self, old):
        hit = (self._deals.state.get("renames") or {}).get(old)
        g = next((g for g in self._sheet_games() if g["name"] == old), None)
        if not hit or not g:
            return {"error": "That suggestion is gone."}
        r = self.edit("games", g.get("row"), old, {"name": hit["name"]})
        if r and not r.get("error"):
            hit["done"] = time.time()
            self._deals._remember()
        return r

    def renamed(self):
        """Renames done since the page last asked."""
        out, self._renamed = self._renamed, []
        return out

    def undo_rename(self, old, new, row):
        props = self._deals.state.get("renames") or {}
        if old in props:
            props[old]["undone"] = time.time()
        self._deals._remember()
        self._names["undo:" + art._norm(old)] = True   # don't rename it again
        saver.save_later(self._names_path, lambda: self._names)
        return self.edit("games", row, new, {"name": old})

    # ----- News catalog -----
    def news_section(self, name):
        if name == "yours":
            games = [g for g in self._sheet_games() if g.get("status") in
                     ("Playing", "Paused", "Library", "Live service", "Wishlist", "Completed") or g.get("type") == "Live service"]
            games.sort(key=lambda g: (g.get("status") not in ("Playing", "Live service"), g.get("status") == "Completed"))
            return _safe(self._info.your_news, games) or {"items": [], "pending": 0}
        if name == "leaks":
            subs = self._reddit_subs()
            out = _safe(self._feeds.section, name, 150, [("reddit", s["sub"], "r/" + s["sub"]) for s in subs]) or {"items": [], "errors": ["Couldn't load the news."]}
            out["subs"] = subs
            return out
        if name == "breaking":
            out = _safe(self._feeds.section, name, 150, self._news_sources()) or {"items": [], "errors": ["Couldn't load the news."]}
            out["outlets"] = self._outlets()
            return out
        return _safe(self._feeds.section, name) or {"items": [], "errors": ["Couldn't load the news."]}

    def _outlets(self):
        """News outlets: the built-in ones (each can be turned off) and the ones you added."""
        o = self._settings.get("news_outlets") if isinstance(self._settings.get("news_outlets"), dict) else {}
        off = set(o.get("off") or [])
        builtin = [{"name": s[2], "on": s[2] not in off, "builtin": True} for s in feeds.SECTIONS["breaking"]]
        added = [{"name": str(a.get("name"))[:60], "url": a.get("url"), "on": a.get("name") not in off}
                 for a in o.get("added") or [] if isinstance(a, dict) and a.get("name") and feeds.safe_url(a.get("url"))]
        return builtin + added

    def _news_sources(self):
        names = {s["name"] for s in self._outlets() if s["on"]}
        added = [("rss", [s["url"]], s["name"]) for s in self._outlets() if not s.get("builtin") and s["on"]]
        return [s for s in feeds.SECTIONS["breaking"] if s[2] in names] + added[:30]

    def _reddit_subs(self):
        subs = self._settings.get("reddit_subs")
        if not isinstance(subs, list):
            subs = [{"sub": n, "flairs": {}} for n in feeds.DEFAULT_SUBS]
        return [x for x in subs if isinstance(x, dict) and feeds.sub_name(x.get("sub"))]

    def reddit_sub_check(self, text):
        """Before following a subreddit: tidy the name and read it once, so its posts are ready when it's added."""
        name = feeds.sub_name(text)
        if not name:
            return {"error": "That doesn't look like a subreddit name. Try something like r/GamingLeaksAndRumours."}
        try:
            items = feeds.reddit(name, "r/" + name)
        except Exception:
            return {"sub": name, "note": "Reddit didn't answer just now, so Masterlog couldn't check it. It's added anyway and loads with the rest."}
        if not items:
            return {"error": f"r/{name} has no posts Masterlog can show. It may be private, banned or not exist."}
        real = next((i["url"].split("/r/")[1].split("/")[0] for i in items if "/r/" in (i.get("url") or "")), name)
        with self._feeds.lock:
            self._feeds.cache["r/" + real] = (time.time(), [dict(i, source="r/" + real) for i in items], None)
        return {"sub": real, "flairs": sorted({i["flair"] for i in items if i.get("flair")})}

    def set_youtube_key(self, key):
        """Optional: the official YouTube Data API instead of reading YouTube's search page."""
        key = (key or "").strip()
        if not key:
            self._vault.set("youtube", None)
            return {"ok": True, "removed": True}
        try:
            youtube.search_api("Masterlog test trailer", key, 1)
        except Exception as e:
            return {"error": f"YouTube didn't accept that key ({e})."}
        self._vault.set("youtube", {"key": key})
        return {"ok": True}

    # ----- pages opened inside Masterlog (wikis, maps, itch.io) -----
    # ----- the optional Claude assistant (assistant.py): your own API key, off until you add one -----
    # the assistant's own helpers start with _ so the page can't call them (pywebview exposes every public method)
    def _assistant_key(self):
        return (self._vault.get("anthropic") or {}).get("key")

    def _assistant_model(self):
        m = self._settings.get("assistant_model")
        return m if m in assistant.MODELS else assistant.DEFAULT_MODEL

    def _assistant_usage(self, model, u):
        all_ = dict(self._settings.get("assistant_usage") or {})
        month = time.strftime("%Y-%m")
        cur = dict(all_.get(month) or {})
        m = dict(cur.get(model) or {})
        for k, v in u.items():
            m[k] = (m.get(k) or 0) + v
        m["asks"] = (m.get("asks") or 0) + 1
        cur[model] = m
        all_[month] = cur
        self._settings["assistant_usage"] = dict(sorted(all_.items())[-13:])
        self._write_settings()

    def assistant_status(self):
        month = time.strftime("%Y-%m")
        use = self._settings.get("assistant_usage") or {}
        def total(mon):
            return round(sum(assistant.cost(m, u) for m, u in (use.get(mon) or {}).items()), 4)
        return {"on": bool(self._assistant_key()), "model": self._assistant_model(), "models": {k: v["label"] for k, v in assistant.MODELS.items()},
                "prices": {k: [v["in"], v["out"]] for k, v in assistant.MODELS.items()},
                "month": {"cost": total(month), "asks": sum((u.get("asks") or 0) for u in (use.get(month) or {}).values()),
                          "tokens_in": sum((u.get("in") or 0) + (u.get("cache_read") or 0) + (u.get("cache_write") or 0) for u in (use.get(month) or {}).values()),
                          "tokens_out": sum((u.get("out") or 0) for u in (use.get(month) or {}).values())},
                "all_time": round(sum(total(mo) for mo in use), 4)}

    def assistant_setup(self, key=None, model=None):
        if key is not None:
            key = key.strip()
            if key and not key.startswith("sk-ant-"):
                return {"error": "That doesn't look like an Anthropic API key (they start with sk-ant-)."}
            self._vault.set("anthropic", {"key": key} if key else None)
        if model in assistant.MODELS:
            self._settings["assistant_model"] = model
            self._write_settings()
        return self.assistant_status()

    def assistant_ask(self, convo, text):
        if not self._assistant_key():
            return {"error": "Add your Anthropic API key in Settings → Assistant first."}
        return self._assistant.ask(convo or assistant.new_id(), text or "")

    def assistant_answer(self, convo, tool_use_id, result):
        return self._assistant.answer(convo, tool_use_id, result)

    def assistant_forget(self, convo):
        self._assistant.forget(convo)
        return True

    def _assistant_tool(self, name, inp):
        """The read-only tools the assistant can use (changes go through the page, after you confirm)."""
        games = self._sheet_games()
        facts = self._facts()
        def row(g):
            f = facts.get(g.get("name")) or {}
            return {k: v for k, v in {"name": g.get("name"), "platform": g.get("platform"), "status": g.get("status"), "priority": g.get("priority") or None,
                                      "hours": g.get("hours_text") or (round(f["minutes"] / 60, 1) if f.get("minutes") else None), "score": g.get("score"),
                                      "finished": g.get("completed"), "genre": g.get("genre")}.items() if v not in (None, "", [])}
        lim = max(1, min(60, int(inp.get("limit") or 25)))
        if name == "find_games":
            q, st, pl = (inp.get("query") or "").lower(), (inp.get("status") or "").lower(), (inp.get("platform") or "").lower()
            hits = [g for g in games if (not q or q in f"{g.get('name')} {g.get('genre')} {g.get('developer')} {g.get('publisher')}".lower())
                    and (not st or (g.get("status") or "").lower() == st) and (not pl or pl in (g.get("platform") or "").lower())]
            return {"count": len(hits), "games": [row(g) for g in hits[:lim]]}
        if name == "game_details":
            n = (inp.get("name") or "").lower()
            g = next((g for g in games if (g.get("name") or "").lower() == n), None) or next((g for g in games if n and n in (g.get("name") or "").lower()), None)
            if not g:
                return {"found": False}
            f = facts.get(g["name"]) or {}
            inst = (self._installed_map()[0].get(g["name"]) if hasattr(self, "_installed_map") else None) or []
            out = dict(row(g), developer=g.get("developer"), publisher=g.get("publisher"), notes=g.get("notes"), runs=g.get("runs"),
                       achievements=f.get("achievements"), trophies=f.get("trophies"), last_played=f.get("last_played"),
                       installed=[launch.STORE_PLATFORM.get(x["store"]) for x in inst],
                       drm_free=(self._settings.get("drm_free") or {}).get(g["name"]),
                       friends_who_have_it=[w["name"] for w in self._friends.view([g["name"]])["owners"].get(g["name"], [])],
                       price_alert=(self._settings.get("price_alerts") or {}).get(g["name"]))
            return {k: v for k, v in out.items() if v not in (None, "", [])}
        if name == "backlog":
            order = {"Extreme": 0, "High": 1, "Medium": 2, "Low": 3}
            bl = [g for g in games if g.get("priority") in order and g.get("status") not in ("Completed", "Wishlist")]
            bl.sort(key=lambda g: (g.get("status") != "Playing", order[g["priority"]]))
            return {"count": len(bl), "games": [row(g) for g in bl[:lim]]}
        if name == "year_stats":
            y = str(inp.get("year") or time.strftime("%Y"))
            done = [g for g in games if str(g.get("completed") or "").startswith(y)]
            dropped = [g for g in games if str(g.get("dropped") or "").startswith(y)]
            return {"year": y, "finished": len(done), "finished_games": [g["name"] for g in done][:60], "dropped": len(dropped),
                    "goal": ((self._settings.get("goals") or {}).get(y) or None)}
        if name == "find_books":
            q = (inp.get("query") or "").lower()
            books = (self.cached() or {}).get("books") or []
            hits = [b for b in books if not q or q in f"{b.get('name')} {b.get('author')} {b.get('series')}".lower()]
            return {"count": len(hits), "books": [{k: b.get(k) for k in ("name", "author", "series", "number", "status", "finished") if b.get(k)} for b in hits[:lim]]}
        if name == "deals":
            st = self._deals.state
            rates = (st.get("rates") or {}).get("rates") or {}
            wish = [g["name"] for g in games if g.get("status") == "Wishlist"]
            out = []
            for n in wish:
                b = alerts.best((st.get("games") or {}).get(n), rates)
                if b:
                    out.append({"name": n, "store": b[1], "price": b[2], "currency": b[3]})
            out.sort(key=lambda x: x["price"])
            return {"deals": out[:lim], "alerts_hit": [{k: h[k] for k in ("name", "store", "price", "cur", "target")} for h in (self.price_alerts() or [])]}
        if name == "friends":
            v = self._friends.view([])
            return {"online": [{k: p.get(k) for k in ("name", "src", "state", "game")} for p in v["list"] if p["state"] != "offline"][:40],
                    "total": len(v["list"])}
        if name == "play_game":
            r = self.play(inp.get("name") or "")
            return dict(r, _action={"kind": "played", "name": inp.get("name")}) if r.get("ok") else r
        raise ValueError(f"Unknown tool {name}")

    # ----- weekly backups of the sheet, on this PC -----
    def _backup_if_due(self):
        if self._settings.get("backups", True) and backup.due(self._dir):
            backup.make(self._dir, self.cached(), {k: self._settings.get(k) for k in SHARED_PREFS})

    def backups(self):
        return {"on": self._settings.get("backups", True), "list": [{k: b[k] for k in ("file", "t", "size")} for b in backup.listing(self._dir)],
                "folder": backup.folder(self._dir)}

    def backup_now(self):
        try:
            b = backup.make(self._dir, self.cached(), {k: self._settings.get(k) for k in SHARED_PREFS})
            return {"ok": True, "file": b["file"]}
        except Exception as e:
            return {"error": str(e) or "Couldn't write the backup."}

    def open_backups(self):
        f = backup.folder(self._dir)
        os.makedirs(f, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(f)
        else:
            import subprocess
            subprocess.Popen(["xdg-open", f], close_fds=True)
        return True

    # ----- Play: games installed on this PC -----
    def _installed_map(self, force=False):
        """{sheet game name: [installed copies]}: matched by Steam app id first, then by name."""
        items = launch.scan(accounts.Heroic.folder(), force)
        facts = self._facts()
        by_appid = {str(g.get("appid") or ""): n for n, g in facts.items() if g.get("appid")}
        names = {}
        for g in self._sheet_games():
            names.setdefault(accounts._norm(g.get("name") or ""), g.get("name"))
        out = {}
        for it in items:
            n = by_appid.get(str(it["id"])) if it["store"] == "steam" else None
            n = n or names.get(accounts._norm(it["name"]))
            if n:
                out.setdefault(n, []).append(it)
        try:
            em = self._emu(force)["items"]
        except Exception:
            em = []
        for it in em:
            out.setdefault(it["game"], []).append(it)
        return out, items + em

    def installed(self, force=False):
        """What's installed on this PC, for the Play buttons: {name: [{store, platform, id}]} plus how many were found."""
        try:
            m, items = self._installed_map(bool(force))
        except Exception as e:
            return {"games": {}, "found": 0, "error": str(e)}
        return {"games": {n: [{"store": x["store"], "platform": launch.STORE_PLATFORM.get(x["store"]), "id": x["id"], "via": x.get("via", x["store"]),
                                   "last": x.get("last") or 0, **({"emulator": x["emulator"], "system": x["label"], "ready": x["ready"]} if x["store"] == "emu" else {})}
                              for x in v] for n, v in m.items()},
                "found": len(items), "stores": sorted({x["store"] for x in items})}

    def play(self, name, store=None):
        """Starts a game through the launcher it's installed with (the one you pick, or the first found)."""
        m, _ = self._installed_map()
        copies = m.get(name) or []
        pick = next((x for x in copies if x["store"] == store), copies[0] if copies else None)
        if not pick:
            return {"error": f"{name} doesn't seem to be installed on this PC."}
        if pick["store"] == "emu":
            if (self._now or {}).get("proc_game") == name:
                return {"error": f"{name} is already running."}
            started, err = emu.play(pick, self._emu()["root"], on_end=lambda mins, at, via: self._session_end(name, mins, at, via))
            if err:
                return {"error": err}
            self._now = {"game": name, "since": time.time(), "via": started, "proc_game": name}
            self._tray_refresh()
            return {"ok": True, "store": "emu", "emulator": started}
        err = launch.play(pick)
        if err:
            return {"error": err}
        return {"ok": True, "store": pick["store"]}

    # ----- EmuDeck (2.2): emulated games on this PC -----
    def _emu(self, force=False):
        return emu.scan(self._sheet_games(), self._settings.get("emu_folder") or None, force)

    def emu_status(self, force=False):
        """For Settings → Emulation: where EmuDeck is, its systems and emulators, and ROMs that aren't in your library."""
        try:
            d = self._emu(bool(force))
        except Exception as e:
            return {"error": str(e)}
        if force:
            launch._cache["t"] = 0
        return {"root": d["root"], "how": d["how"], "error": d.get("error"), "folder": self._settings.get("emu_folder") or "",
                "systems": d["systems"], "matched": len(d["items"]), "loose": d["loose"][:400], "loose_count": len(d["loose"])}

    def emu_pick_folder(self):
        import webview
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        paths = self._window.create_file_dialog(kind) if self._window else None
        if not paths:
            return None
        p = paths[0] if isinstance(paths, (list, tuple)) else paths
        if not emu.as_root(p):
            return {"error": "That folder has no roms folder in it. Pick your Emulation folder (the one EmuDeck made)."}
        self._settings["emu_folder"] = emu.as_root(p)
        self._write_settings()
        return self.emu_status(True)

    def emu_clear_folder(self):
        self._settings.pop("emu_folder", None)
        self._write_settings()
        return self.emu_status(True)

    def emu_add(self, ids):
        """Adds ROMs that aren't in your library yet, as Library games on their own platform."""
        d = self._emu()
        want = set(ids or [])
        added, failed = [], []
        for r in d["loose"]:
            if r["id"] not in want:
                continue
            out = self.add("games", {"name": r["name"], "status": "Library", "platform": r["platform"] or "Emulation"})
            if out.get("error"):
                failed.append({"name": r["name"], "error": out["error"]})
            else:
                added.append(r["name"])
        if added:
            self._last_data = None
            emu._cache["t"] = 0
        return {"added": added, "failed": failed}

    # ----- Modding (2.3): mod managers, your own mod apps, Play modded, modpacks, every EmuDeck emulator -----
    _MOD_MANAGER = {"Vortex": "vortex", "Nexus Mods collection": "vortex", "Mod Organizer 2": "mo2", "r2modman": "r2modman",
                   "Thunderstore": "r2modman", "CurseForge": "curseforge", "Prism Launcher": "prism"}

    def _mod_data(self, force=False):
        c = getattr(self, "_mod_cache", None)
        if c and not force and time.time() - c["t"] < 600:
            return c
        with self._mod_lock:
            c = getattr(self, "_mod_cache", None)
            if c and not force and time.time() - c["t"] < 600:
                return c
            found = modding.scan_tools(self._settings.get("mod_paths") or {}, self._settings.get("mod_apps") or [])
            try:
                profs = modding.scan_profiles((self._vault.get("nexus") or {}).get("key"), found["portable_mo2"])
            except Exception:
                profs = []
            lib = [g["name"] for g in self._sheet_games() if g.get("name")]
            for p in profs:
                p["tool"] = self._MOD_MANAGER.get(p.get("manager"))
                p["library"] = modding.owned_match(p.get("game"), lib) if p["tool"] else None
            c = self._mod_cache = {"t": time.time(), "tools": found["tools"], "profiles": profs}
            return c

    def mod_overview(self, force=False):
        """Everything the Modding tab shows that lives on this PC. force = the Scan this PC button."""
        try:
            d = self._mod_data(bool(force))
        except Exception as e:
            return {"error": str(e), "tools": [], "profiles": [], "sites": modding.SITES}
        try:
            e = self._emu(bool(force))
            root = e["root"]
        except Exception:
            e, root = {"items": [], "loose": []}, None
        try:
            emus = modding.emulators(root)
        except Exception:
            emus = []
        return {"tools": d["tools"], "profiles": [p for p in d["profiles"] if p.get("tool")], "sites": modding.SITES, "t": d["t"],
                "windows": modding.WIN, "emudeck": {"root": root or "", "installed": bool(modding.emudeck_command()), "emulators": emus,
                                                     "roms": len(e.get("items") or []) + len(e.get("loose") or []), "matched": len(e.get("items") or [])}}

    def mod_icon(self, kind, key):
        """A logo as a data: URI, fetched once and kept on this PC (no logos ship with Masterlog)."""
        if not getattr(self, "_mod_icons", None):
            self._mod_icons = modding.Icons(self._dir)
        exe = None
        src = modding.icon_source(kind, key)
        if kind == "tool" and key not in modding.TOOLS:
            app = next((a for a in self._settings.get("mod_apps") or [] if a.get("id") == key), None)
            if not app:
                return None
            exe, src = app.get("path"), app.get("url") or None
        elif kind == "tool" and os.name == "nt":  # an installed manager: its own icon, from the program itself
            c = getattr(self, "_mod_cache", None) or {}
            t = next((t for t in c.get("tools") or [] if t.get("id") == key and t.get("installed")), None)
            if t and str(t.get("path") or "").lower().endswith(".exe"):
                exe = t["path"]
        try:
            return self._mod_icons.get(f"v2:{kind}:{key}:{exe or ''}", src, exe)
        except Exception:
            return None

    def _mod_tool(self, tid):
        return next((t for t in self._mod_data()["tools"] if t["id"] == tid), None)

    def mod_launch_tool(self, tid):
        t = self._mod_tool(tid)
        if not t:
            return {"error": "Masterlog doesn't know that app."}
        if not t.get("installed"):
            return {"error": f"{t['name']} isn't on this PC. Use Get it, or Find it if it's somewhere Masterlog didn't look."}
        err = modding.start(modding.tool_command(t), name=t["name"])
        return {"error": err} if err else {"ok": True}

    def mod_locate(self, tid):
        """Point Masterlog to a tool it didn't find (a portable copy somewhere else)."""
        import webview
        if tid not in modding.TOOLS:
            return {"error": "Masterlog doesn't know that app."}
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Programs (*.exe;*.AppImage)", "All files (*.*)")) if self._window else None
        if not paths:
            return None
        paths_set = dict(self._settings.get("mod_paths") or {})
        paths_set[tid] = paths[0] if isinstance(paths, (list, tuple)) else paths
        self._settings["mod_paths"] = paths_set
        self._write_settings()
        return self.mod_overview(True)

    def mod_pick_app(self):
        """The file dialog for Add your own: returns the program you picked and a name for it."""
        import webview
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Programs (*.exe;*.AppImage;*.sh;*.bat;*.lnk)", "All files (*.*)")) if self._window else None
        if not paths:
            return None
        p = paths[0] if isinstance(paths, (list, tuple)) else paths
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", os.path.splitext(os.path.basename(p))[0]).replace("_", " ").replace("-", " ").strip()
        return {"path": p, "name": name}

    def mod_save_app(self, app):
        """Adds or changes one of your own mod apps: {id?, name, path, args, url, games}."""
        app = dict(app or {})
        name, path = str(app.get("name") or "").strip()[:80], str(app.get("path") or "").strip()
        if not name or not path:
            return {"error": "Give it a name and pick the program."}
        url = str(app.get("url") or "").strip()
        if url and not re.match(r"^https?://", url):
            url = "https://" + url
        apps = list(self._settings.get("mod_apps") or [])
        aid = app.get("id") or "c" + hashlib.sha1(f"{path}{time.time()}".encode()).hexdigest()[:10]
        row = {"id": aid, "name": name, "path": path, "args": str(app.get("args") or "")[:400], "url": url[:300],
               "games": [str(g) for g in (app.get("games") or [])][:20]}
        apps = [a for a in apps if a.get("id") != aid] + [row]
        self._settings["mod_apps"] = apps
        self._write_settings()
        return self.mod_overview(True)

    def mod_remove_app(self, aid):
        self._settings["mod_apps"] = [a for a in self._settings.get("mod_apps") or [] if a.get("id") != aid]
        self._write_settings()
        return self.mod_overview(True)

    def mod_sites(self, name):
        """Where to find mods for one game."""
        f = self._facts().get(name) or {}
        thunder = ((getattr(self, "_mod_packs", None) or {}).get("thunder") or {}).get(name)
        return modding.site_links(name, f.get("appid"), (self._vault.get("nexus") or {}).get("key"), thunder)

    def _mod_session(self, game, label):
        def end(mins, at, via):
            self._session_end(game, mins, at, label)
        return end

    def mod_play(self, game, pid=None):
        """Play modded: starts the game with your mods, the way its mod manager would."""
        d = self._mod_data()
        profs = [p for p in d["profiles"] if p.get("library") == game]
        p = next((x for x in profs if x["id"] == pid), None) or (profs[0] if profs else None)
        if not p:
            app = next((t for t in d["tools"] if t.get("custom") and game in (t.get("games") or [])), None)
            if app:
                return self._mod_start(game, modding.tool_command(app), app["name"], track=True)
            return {"error": f"No mod setup for {game} found on this PC. Scan this PC in Modding, or add your own mod app."}
        tid = p["tool"]
        tool = self._mod_tool(tid) or {}
        copies = (self._installed_map()[0].get(game) or [])
        if tid == "mo2":
            cmd, label = modding.mo2_command(p["path"], (modding.tool_command(tool) or [None])[0])
            if not cmd:
                return {"error": label}
            return self._mod_start(game, cmd, "Mod Organizer 2", track=True, detail=label)
        if tid == "vortex":
            gid = p["id"].split(":")[1] if p["id"].count(":") >= 2 else ""
            path, label = modding.vortex_starter(modpacks._vortex_state()[0], gid)
            if not path:
                for c in copies:
                    path, label = modding.loader_in(c.get("path"))
                    if path:
                        break
            if path:
                return self._mod_start(game, [path], "Vortex", track=False, detail=label)
            out = self.play(game)        # Vortex puts mods in the game folder, so a normal start is the modded one
            return {**out, "detail": "your Vortex mods"} if out.get("ok") else out
        if tid == "r2modman":
            steam = next((c for c in copies if c["store"] == "steam"), None)
            args = modding.bepinex_args(p["path"])
            root = launch.steam_root()
            if modding.WIN and steam and args and root and os.path.isfile(os.path.join(root, "steam.exe")):
                return self._mod_start(game, [os.path.join(root, "steam.exe"), "-applaunch", str(steam["id"])] + args, "r2modman", track=False,
                                       detail=p.get("profile"))
        if tid == "prism":
            cmd = modding.prism_command(modding.tool_command(tool), p["path"])
            if cmd:
                return self._mod_start(game, cmd, "Prism Launcher", track=True, detail=p.get("profile"))
        if tool.get("installed"):          # CurseForge, Modrinth, or r2modman without BepInEx: open the app on its pack
            err = modding.start(modding.tool_command(tool), name=tool["name"])
            return {"error": err} if err else {"ok": True, "opened": tool["name"]}
        return {"error": f"{tool.get('name') or 'Its mod manager'} isn't on this PC any more."}

    def _mod_start(self, game, cmd, via, track, detail=None):
        if track and (self._now or {}).get("proc_game") == game:
            return {"error": f"{game} is already running."}
        err = modding.start(cmd, self._mod_session(game, via) if track else None, via)
        if err:
            return {"error": err}
        if track:
            self._now = {"game": game, "since": time.time(), "via": via, "proc_game": game}
            self._tray_refresh()
        return {"ok": True, "via": via, "detail": detail or ""}

    def mod_packs(self, force=False):
        """Popular modpacks for the PC games in your library, kept for a day."""
        path = os.path.join(self._dir, "modpacks_popular.json")
        c = getattr(self, "_mod_packs", None)
        if not c:
            try:
                with open(path, encoding="utf-8") as f:
                    c = self._mod_packs = json.load(f)
            except Exception:
                c = None
        if c and not force and time.time() - c.get("t", 0) < 86400:
            return c
        pc = {"Steam", "GOG", "Epic Games", "Epic", "PC", "PC (Other)", "Xbox PC", "Heroic", "itch.io", "Amazon", "EA", "EA App", "Ubisoft Connect"}
        owned = [g["name"] for g in self._sheet_games() if g.get("name") and g.get("status") != "Wishlist"
                 and (g.get("platform") in pc or g.get("play_on") in ("PC", "Steam Deck") or re.search(r"minecraft", g["name"], re.I))]
        try:
            names = modpacks.nexus_game_names(k) if (k := (self._vault.get("nexus") or {}).get("key")) else None
        except Exception:
            names = None
        out = modding.popular_packs(owned, names)
        if not out["packs"] and c:
            return c                    # every source failed: keep yesterday's
        self._mod_packs = out
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(out, f)
            os.replace(path + ".tmp", path)
        except OSError:
            pass
        return out

    def emu_open_emudeck(self):
        cmd = modding.emudeck_command()
        if not cmd:
            webbrowser.open("https://www.emudeck.com/")
            return {"ok": True, "web": True}
        err = modding.start(cmd, name="EmuDeck")
        return {"error": err} if err else {"ok": True}

    def emu_launch(self, key):
        """Opens one emulator on its own (to change its settings, or play from its own menu)."""
        try:
            root = self._emu()["root"]
        except Exception:
            root = None
        cmd = modding.emulator_command(key, root)
        if not cmd:
            return self.emu_open_emudeck()
        name = next((e[1] for e in modding.EMUDECK if e[0] == key), key)
        err = modding.start(cmd, name=name)
        return {"error": err} if err else {"ok": True}

    # ----- Retro Bay (2.4): your PS2's drive, burning your own discs, GSM, PS1 games, retro picks -----
    def _retro(self):
        r = getattr(self, "_retro_state", None)
        if r is None:
            r = self._retro_state = {"names": retro.GameIndex(self._dir), "redump": retro.Redump(self._dir),
                                     "deck": retro.DeckList(self._dir), "files": set(), "lock": threading.Lock()}
        return r

    def _retro_root(self, root):
        """Only a drive Masterlog itself listed can be written to."""
        ok = {d["root"] for d in retro.drives()}
        if root not in ok:
            raise retro.RetroError("That drive isn't connected any more. Plug it in and press Look again.")
        return root

    def _retro_file(self, path):
        if path not in self._retro()["files"]:
            raise retro.RetroError("Pick the file again.")
        return path

    def _retro_call(self, fn, *a):
        try:
            return fn(*a)
        except retro.RetroError as e:
            return {"error": str(e)}
        except OSError as e:
            return {"error": retro._os_error(e)}

    def _retro_library(self):
        return [g["name"] for g in self._sheet_games() if g.get("name") and g.get("status") != "Wishlist"]

    def retro_overview(self, root=None):
        """Retro Bay's start: the drives that could be your PS2's, the one in use and what's on it, disc drives, backups."""
        R = self._retro()
        drives = retro.drives()
        pick = root if root and any(d["root"] == root for d in drives) else self._settings.get("retro_drive")
        if not any(d["root"] == pick for d in drives):
            pick = next((d["root"] for d in drives if d["opl"]), None)
        scan = None
        if pick:
            names = R["names"]._load() if R["names"].map is not None or os.path.exists(R["names"].path) else {}
            scan = retro.scan_drive(pick, names, self._retro_library())
            self._retro_publish(scan)
            if self._settings.get("retro_drive") != pick:
                self._settings["retro_drive"] = pick
                self._write_settings()
            threading.Thread(target=self._retro_autobackup, args=(pick,), daemon=True).start()
        if R["names"].map is None:
            threading.Thread(target=R["names"]._load, daemon=True).start()     # names for the next look
        return {"drives": drives, "drive": pick, "scan": scan, "optical": retro.optical_drives(), "windows": retro.WIN,
                "presets": retro.presets(), "backups": [{k: v for k, v in b.items() if k != "path"} for b in retro.list_backups(self._dir)],
                "gsm_modes": retro.GSM_MODES, "emu_root": self._retro_emu_root()}

    def _retro_emu_root(self):
        try:
            return self._emu()["root"]
        except Exception:
            return None

    def _retro_publish(self, scan):
        """What's on the PS2's drive, shared with your other devices for the On your PS2 badge."""
        on = sorted({g["library"] for g in scan["games"] + scan["ps1"] if g.get("library")})
        cur = self._settings.get("ps2_drive") if isinstance(self._settings.get("ps2_drive"), dict) else {}
        if cur.get("games") != on:
            self._settings["ps2_drive"] = {"games": on, "t": int(time.time()), "free": scan["free"], "total": scan["total"]}
            self._write_settings()

    def _retro_autobackup(self, root):
        try:
            with self._retro()["lock"]:
                retro.backup_saves(root, self._dir)
        except Exception:
            pass

    def retro_pick(self, kind="game"):
        """The file dialog for a disc image: an .iso (or .zso) for PS2, a .cue for PS1. Returns what it is."""
        import webview
        types = {"game": ("Disc images (*.iso;*.zso;*.cue)", "All files (*.*)"), "ps1": ("PS1 games (*.cue)", "All files (*.*)"),
                 "elf": ("POPSTARTER.ELF (*.ELF;*.elf)", "All files (*.*)"), "pak": ("POPS_IOX.PAK (*.PAK;*.pak)", "All files (*.*)")}[kind]
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=types) if self._window else None
        if not paths:
            return None
        p = paths[0] if isinstance(paths, (list, tuple)) else paths
        self._retro()["files"].add(p)
        if kind in ("elf", "pak"):
            return {"path": p, "name": os.path.basename(p)}
        return self._retro_call(self._retro_describe, p)

    def _retro_describe(self, p):
        R = self._retro()
        info = retro.inspect(p)
        nm = R["names"].get(info.get("serial")) or {}
        title = retro.clean_title(nm.get("name") or os.path.splitext(info["name"])[0])
        info["title"] = title
        info["library"] = retro.match_library(title, [g["name"] for g in self._sheet_games() if g.get("name")])
        info["region"] = nm.get("region")
        self._retro()["files"].add(info["path"])
        return info

    def retro_install(self, path, root):
        """Copies your PS2 game to the drive (with its cover). Returns a job to follow with retro_job."""
        def go():
            R = self._retro()
            root_ = self._retro_root(root)
            plan = retro.install_plan(self._retro_file(path), root_, R["names"]._load())
            job = retro.Job("install", plan["title"])
            return retro.start(job, self._retro_install_job, plan, root_)
        return self._retro_call(go)

    def _retro_cover_bytes(self, name):
        try:
            self._art.cover(name, "PS2", self._cover_hints(name))
            e = self._art.index.get(art._norm(name)) or {}
            p = e.get("file") and os.path.join(self._art.dir, e["file"])
            if p and os.path.exists(p):
                with open(p, "rb") as f:
                    return f.read()
        except Exception:
            pass
        return None

    def _retro_install_job(self, job, plan, root):
        lib = retro.match_library(plan["title"], [g["name"] for g in self._sheet_games() if g.get("name")])
        res = retro.install(job, root, plan)
        job.step = "Adding the cover"
        img = self._retro_cover_bytes(lib or plan["title"])
        if img:
            try:
                retro.write_cover(root, plan["startup"], img)
                res["cover"] = True
            except Exception:
                res["cover"] = False
        if self._settings.get("retro_gsm_auto") and plan["startup"] not in (self._settings.get("retro_gsm_bad") or []):   # not for games that didn't like it
            retro.set_gsm(root, plan["startup"], retro.suggested_gsm(plan.get("region")))
        res["library"] = lib
        job.step = "Done"
        return res

    def retro_job(self, jid):
        j = retro.JOBS.get(jid)
        return j.view() if j else None

    def retro_cancel(self, jid):
        j = retro.JOBS.get(jid)
        if j:
            j.cancel = True
        return True

    def retro_remove(self, root, file):
        return self._retro_call(lambda: {"ok": retro.remove_game(self._retro_root(root), file)})

    def retro_covers(self, root):
        """Covers for every game on the drive that has none yet (or all of them again)."""
        def go():
            root_ = self._retro_root(root)
            scan = retro.scan_drive(root_, self._retro()["names"]._load(), self._retro_library())
            todo = [g for g in scan["games"] if g["startup"]]
            job = retro.Job("covers", "Covers")

            def run(job):
                job.total = len(todo)
                got = 0
                for g in todo:
                    if job.cancel:
                        break
                    job.step = g["title"]
                    img = self._retro_cover_bytes(g["library"] or g["title"])
                    if img:
                        retro.write_cover(root_, g["startup"], img)
                        got += 1
                    job.done += 1
                return {"covers": got, "games": len(todo)}
            return retro.start(job, run)
        return self._retro_call(go)

    def retro_gsm(self, root, startup, mode):
        """mode: a GSM mode number, "next" (Try another), "auto" (480p or 576p by region), or None (off)."""
        def go():
            root_ = self._retro_root(root)
            cur = retro.gsm_of(retro.read_cfg(root_, startup))
            if mode == "next":
                m = retro.next_gsm(cur["mode"] if cur["on"] else None)
            elif mode == "auto":
                nm = self._retro()["names"].get(retro.serial_of(startup)[1]) or {}
                m = retro.suggested_gsm(nm.get("region"))
            else:
                m = None if mode in (None, "", "off") else int(mode)
            return retro.set_gsm(root_, startup, m)
        return self._retro_call(go)

    def retro_ps1_picture(self, root, title, change):
        """A PS1 game's picture on the PS2: change is "fix" (black screen), {"mode": off|smooth|480p} or {"wide": bool}."""
        def go():
            root_ = self._retro_root(root)
            cur = retro.ps1_flags(root_, title)
            if change == "fix":
                ch = retro.next_ps1_fix(cur)
            elif isinstance(change, dict) and "mode" in change:
                m = change["mode"]
                if m not in ("off", "smooth", "480p"):
                    raise retro.RetroError("That picture mode isn't one POPStarter knows.")
                ch = {"$SMOOTH": m != "off", "$480p": m == "480p"}
            elif isinstance(change, dict) and "wide" in change:
                ch = {"$WIDESCREEN": bool(change["wide"])}
            else:
                raise retro.RetroError("That isn't a picture setting.")
            return {"flags": retro.set_ps1_flags(root_, title, ch)}
        return self._retro_call(go)

    def retro_widescreen(self, root, startup, on):
        return self._retro_call(lambda: retro.set_widescreen(self._retro_root(root), startup, bool(on)))

    def retro_disc(self, letter):
        """What's in a disc drive (read from the disc itself)."""
        def go():
            dev = retro.disc_device(letter)
            try:
                with retro.Image(dev) as img:
                    pvd = img.sector(16)
                    if pvd[1:6] != b"CD001":
                        raise retro.RetroError("Masterlog can't read the disc in that drive. Is it a game disc?")
                    cnf = (retro.read_file(img, "SYSTEM.CNF") or b"").decode("ascii", "replace")
            except OSError:
                raise retro.RetroError("There's no disc in that drive, or it can't be read.")
            st, se = retro.serial_of(cnf)
            kind = "ps2" if "BOOT2" in cnf.upper() else "ps1" if "BOOT" in cnf.upper() else "other"
            nm = self._retro()["names"].get(se) or {}
            title = retro.clean_title(nm.get("name") or pvd[40:72].decode("ascii", "replace").strip().title())
            return {"letter": letter, "kind": kind, "startup": st, "serial": se, "title": title, "region": nm.get("region"),
                    "library": retro.match_library(title, [g["name"] for g in self._sheet_games() if g.get("name")])}
        return self._retro_call(go)

    def retro_rip(self, letter, root=None):
        """Copies your disc to the PS2's drive (root) or to Documents/Masterlog rips, then checks it against Redump."""
        def go():
            info = self.retro_disc(letter)
            if info.get("error"):
                raise retro.RetroError(info["error"])
            if info["kind"] != "ps2":
                raise retro.RetroError("Ripping PS1 discs needs raw reads, which this version doesn't do yet. Rip it with your burner's own tool (BIN/CUE), then add the .cue.")
            name = retro.safe_name(info["title"])
            if root:
                root_ = self._retro_root(root)
                sectors, _ = retro.disc_size(retro.disc_device(letter))
                media = "DVD" if sectors * retro.SECTOR > 750e6 else "CD"
                dest = os.path.join(retro._dir(root_, media), f"{info['startup']}.{name}.iso")
            else:
                d = os.path.join(os.path.expanduser("~"), "Documents", "Masterlog rips")
                os.makedirs(d, exist_ok=True)
                dest = os.path.join(d, f"{name}.iso")
            job = retro.Job("rip", info["title"])

            def run(job):
                out = retro.rip(job, retro.disc_device(letter), dest)
                self._retro()["files"].add(dest)
                job.step = "Checking against Redump"
                try:
                    out["check"] = self._retro()["redump"].check("ps2", out["md5"])
                except retro.RetroError as e:
                    out["check"] = {"error": str(e)}
                if root:
                    img = self._retro_cover_bytes(info["library"] or info["title"])
                    if img and info["startup"]:
                        retro.write_cover(root, info["startup"], img)
                out["title"], out["dest"] = info["title"], dest
                return out
            return retro.start(job, run)
        return self._retro_call(go)

    def retro_check(self, path):
        """Is this copy perfect? Its MD5 against Redump's list."""
        def go():
            p = self._retro_file(path)
            info = retro.inspect(p)
            job = retro.Job("check", os.path.basename(p))

            def run(job):
                md5, crc = retro.file_hashes(job, info["path"])
                job.step = "Comparing with Redump"
                res = self._retro()["redump"].check("ps1" if info["kind"] == "ps1" else "ps2", md5)
                return {**res, "md5": md5, "crc": crc}
            return retro.start(job, run)
        return self._retro_call(go)

    def retro_burn(self, path, letter, console, media):
        """Burns your game with a preset. ESR presets patch a temporary copy; the file you picked never changes."""
        def go():
            p = self._retro_file(path)
            info = retro.inspect(p)
            how = retro.burn_ok(console, media, info)
            if letter not in [d["root"] for d in retro.optical_drives()]:
                raise retro.RetroError("That disc drive isn't there any more.")
            job = retro.Job("burn", self._retro_describe(p)["title"])

            def run(job):
                img = info["path"]
                tmp = None
                try:
                    if how == "esr":
                        tmp = os.path.join(tempfile.gettempdir(), "masterlog-esr.iso")
                        if retro.space(tempfile.gettempdir())["free"] < info["size"] + 200 * 1024 ** 2:
                            raise retro.RetroError(f"Burning with ESR needs {info['size'] / retro.GB:.1f} GB free on this PC for a patched copy.")
                        job.step = "Making a patched copy for ESR"
                        retro.copy_with_progress(job, img, tmp)
                        retro.esr_patch(tmp)
                        img = tmp
                    job.done, job.total = 0, 0
                    return retro.burn(job, img, letter)
                finally:
                    if tmp:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
            return retro.start(job, run)
        return self._retro_call(go)

    def retro_pops_setup(self, root, elf, pak):
        return self._retro_call(lambda: {"ok": retro.pops_setup(self._retro_root(root), self._retro_file(elf), self._retro_file(pak))})

    def retro_ps1_add(self, path, where, root=None):
        """A PS1 game (your .cue and .bin) to the PS2's drive through POPStarter, or to EmuDeck's psx folder."""
        def go():
            p = self._retro_file(path)
            d = self._retro_describe(p)
            if d["kind"] == "ps2":
                raise retro.RetroError("That's a PS2 game. Add it with Add a game instead.")
            job = retro.Job("ps1", d["title"])
            if where == "deck":
                return retro.start(job, retro.ps1_to_deck, p, self._retro_emu_root())
            return retro.start(job, retro.install_ps1, p, self._retro_root(root), d["title"])
        return self._retro_call(go)

    def retro_backup(self, root):
        def go():
            with self._retro()["lock"]:
                r = retro.backup_saves(self._retro_root(root), self._dir)
            r["backups"] = [{k: v for k, v in b.items() if k != "path"} for b in r["backups"]]
            return r
        return self._retro_call(go)

    def retro_restore(self, name, root):
        def go():
            b = next((x for x in retro.list_backups(self._dir) if x["name"] == name), None)
            if not b:
                raise retro.RetroError("That backup is gone.")
            root_ = self._retro_root(root)
            with self._retro()["lock"]:
                retro.backup_saves(root_, self._dir, keep=12)        # what's on the drive now is kept first
                retro.restore_saves(b["path"], root_)
            return {"ok": True}
        return self._retro_call(go)

    def retro_open_backups(self):
        d = os.path.join(self._dir, "retro", "saves")
        os.makedirs(d, exist_ok=True)
        return self._open_folder(d)

    def _open_folder(self, d):
        try:
            if retro.WIN:
                os.startfile(d)   # noqa: S606 (a folder of ours)
            else:
                import subprocess as sp
                sp.Popen(["xdg-open", d])
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    def retro_picks(self):
        """The retro game list with a Runs on Deck label for each emulated game (from community Steam Deck tests)."""
        R = self._retro()
        try:
            deck = R["deck"]
            out = []
            for c in retro_catalog.CATALOG:
                d = deck.lookup(c["platform"], c["name"]) if c["platform"] in retro_catalog.EMULATED or c["platform"] == "PS2" else None
                out.append({**c, "deck": d})
            return {"items": out, "weights": retro_catalog.PLATFORM_WEIGHT, "deck_count": len(deck.map or {})}
        except Exception as e:
            return {"items": [dict(c, deck=None) for c in retro_catalog.CATALOG], "weights": retro_catalog.PLATFORM_WEIGHT, "error": str(e)}

    def retro_session(self, game, action):
        """A play session on a real console: Masterlog can't see it, so you start and stop the clock (or the phone does)."""
        if action == "start":
            if self._now and self._now.get("via") not in ("PS2", "Console"):
                return {"error": f"{self._now['game']} is already being timed."}
            self._now = {"game": game, "since": time.time(), "via": "PS2", "proc_game": game}
            self._tray_refresh()
            return {"ok": True, "since": self._now["since"]}
        n = self._now
        if not n or n.get("via") != "PS2":
            return {"ok": False}
        mins = (time.time() - n["since"]) / 60
        self._session_end(n["game"], mins, n["since"], "PS2")
        return {"ok": True, "minutes": round(mins)}

    # ----- Play timeline (2.2): sessions from emulators, linked accounts and your own hours -----
    def _log(self, game, minutes, via, start=None, day=None):
        if not game or minutes < 1:
            return
        start = start or time.time()
        self._store.log_add(day or time.strftime("%Y-%m-%d", time.localtime(start)), game, minutes, via, int(start))
        self._mark_started(game, day or time.strftime("%Y-%m-%d", time.localtime(start)))

    def _mark_started(self, game, day):
        """The first day you played a game is its start date, unless one is already set."""
        try:
            g = next((x for x in self._sheet_games() if x.get("name") == game), None)
            if g and not g.get("started"):
                self._store.update("games", g["row"], game, {"started": day})
        except Exception:
            pass

    def _session_end(self, game, minutes, start, via):
        if (self._now or {}).get("proc_game") == game:
            self._now = None
        self._log(game, minutes, via, start)
        self._last_session = {"game": game, "minutes": round(minutes), "via": via, "t": time.time()}
        self._tray_refresh()

    def _log_account_minutes(self):
        """Hours your linked accounts added since last time land on today in the timeline."""
        try:
            facts = self._accounts.match(self._sheet_games())["facts"]
        except Exception:
            return
        path = os.path.join(self._dir, "minutes_seen.json")
        try:
            with open(path, encoding="utf-8") as f:
                last = json.load(f)
            # only a recent count says which day the hours belong to; after days away they'd all land on today
            seen = last["m"] if time.time() - float(last.get("t") or 0) < 36 * 3600 else None
        except Exception:
            seen = None
        now = {n: int(f.get("minutes") or 0) for n, f in facts.items() if f.get("minutes")}
        if seen is not None:
            for n, m in now.items():
                d = m - int(seen.get(n) or 0)
                if n in seen and 0 < d <= 24 * 60:
                    self._log(n, d, "Accounts")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"t": time.time(), "m": now}, f)
        os.replace(path + ".tmp", path)

    def play_log(self):
        return {"log": self._store.log(), "now": self.now_playing()}

    def now_playing(self):
        """What you're playing right now: a game Masterlog started in an emulator, or the game Steam says is running."""
        n = self._now
        if n:
            return {"game": n["game"], "since": n["since"], "via": n["via"]}
        appid = launch.steam_running()
        if appid:
            st = self._steam_now if (self._steam_now or {}).get("appid") == appid else None
            if not st:
                facts = self._facts()
                name = next((k for k, f in facts.items() if str(f.get("appid") or "") == appid), None)
                st = self._steam_now = {"appid": appid, "game": name, "since": time.time()}
            if st.get("game"):
                return {"game": st["game"], "since": st["since"], "via": "Steam"}
        else:
            self._steam_now = None
        return None

    # ----- Achievement hunting (2.2) -----
    def achievement_list(self, name):
        """A game's achievements from Steam (needs your linked Steam account), easiest locked ones first."""
        f = self._facts().get(name) or {}
        appid, c = f.get("appid"), self._vault.get("steam")
        if not appid:
            return {"error": "Achievement details come from Steam, and this game isn't matched to your Steam library.", "nosteam": True}
        if not c:
            return {"error": "Link your Steam account in Settings → Accounts to see achievement details.", "nosteam": True}
        cache = self.__dict__.setdefault("_ach_cache", {})
        hit = cache.get(str(appid))
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        try:
            items = accounts.Steam.achievement_list(c["key"], c["sid"], appid)
        except Exception as e:
            return {"error": f"Steam didn't answer: {e}"}
        items.sort(key=lambda a: (a["done"], -(a["rarity"] if a["rarity"] is not None else -1)))
        out = {"items": items, "appid": appid, "done": sum(1 for a in items if a["done"]), "total": len(items)}
        cache[str(appid)] = (time.time(), out)
        return out

    # ----- friends (Steam and PSN, read-only) -----
    def friends(self, force=False):
        """Your Steam and PlayStation friends, who's online, and which of your games they have. Refreshed in the
        background (presence every ten minutes, friends' games once a day), so this returns at once."""
        fr = self._friends
        if (force or fr.stale()) and not fr.busy:
            threading.Thread(target=self._friends_refresh, daemon=True).start()
        out = fr.view([g.get("name") for g in self._sheet_games()])
        out["busy"] = fr.busy
        out["linked"] = {"steam": self._accounts.linked("steam"), "psn": self._accounts.linked("psn")}
        return out

    def _friends_refresh(self):
        try:
            steam = self._vault.get("steam") if self._accounts.linked("steam") else None
            psn = self._accounts._psn_access if self._accounts.linked("psn") else None
            self._friends.refresh(steam, psn)
        except Exception:
            pass

    # ----- Steam Family -----
    def steam_family(self):
        """The shared library, refreshed in the background when it's older than six hours."""
        fam = self._family
        if fam.linked() and time.time() - (fam.data.get("t") or 0) > 6 * 3600 and not getattr(self, "_family_busy", False):
            threading.Thread(target=self._family_refresh, daemon=True).start()
        return fam.view()

    def _family_refresh(self):
        self._family_busy = True
        try:
            if not self._family.token():
                self._family_renew()
            key = (self._vault.get("steam") or {}).get("key")
            self._family.refresh(key)
        except Exception:
            pass
        finally:
            self._family_busy = False

    def _family_renew(self):
        """A fresh token from the store, using the sign-in this PC's Masterlog windows remember."""
        try:
            tok = family.token_from_config(self._browser.get(family.CONFIG_URL))
            if tok:
                self._family.save_token(tok)
                return True
        except Exception:
            pass
        return False

    def steam_family_link(self):
        """Opens the Steam store's own sign-in page in a Masterlog window; once you're signed in, the window reads
        the store's web token and closes. Your password goes only to Steam."""
        import webview
        if self._family_renew():
            threading.Thread(target=self._family_refresh, daemon=True).start()
            return {"ok": True, "done": True}
        win = webview.create_window("Sign in to Steam · Masterlog", family.LOGIN_URL, width=980, height=780, background_color="#171A21")

        def watch():
            end = time.time() + 15 * 60
            while time.time() < end:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                except Exception:
                    return   # the window was closed
                if url.startswith(family.CONFIG_URL):
                    try:
                        tok = family.token_from_config(win.evaluate_js("document.body ? document.body.innerText : ''"))
                    except Exception:
                        tok = None
                    if tok:
                        self._family.save_token(tok)
                        try:
                            win.destroy()
                        except Exception:
                            pass
                        self._family_refresh()
                        return
        threading.Thread(target=watch, daemon=True).start()
        return {"ok": True, "done": False}

    # ----- franchise, studio and publisher links (related.py, from Wikidata) -----
    def _related(self):
        if getattr(self, "_rel", None) is None:
            import related
            import lore

            def title(name):
                w = lore.wikipedia(name)
                return (w or {}).get("title") or ""
            self._rel = related.Related(self._info.cache, title)
        return self._rel

    def game_links(self, game):
        """Part of which franchise, made by and published by whom, and the companies above them."""
        name = (game or {}).get("name") or ""
        if not name:
            return {}
        import releases
        ed = releases.edition_of(name)
        return self._related().links(ed[0] if ed else name)   # an edition is the same game

    def related_games(self, kind, qid):
        try:
            return self._related().members(str(kind), str(qid))
        except Exception as e:
            return {"names": [], "companies": [], "error": str(e)[:160]}

    # ----- find a game in the stores and wishlist it (storesearch.py) -----
    def store_search(self, q):
        import storesearch
        try:
            return storesearch.search(q, self._igdb, self._settings.get("xbox_market") or "US")
        except Exception as e:
            return {"items": [], "errors": [str(e)[:160]]}

    def wishlist_add(self, item, platform, priority=""):
        """Adds a found game to your wishlist, with its store link and, when it's known to the day, its release date."""
        import releases
        item = item or {}
        name = str(item.get("name") or "").strip()[:150]
        if not name:
            return {"error": "Which game?"}
        values = {"name": name, "status": "Wishlist", "platform": platform or "Steam", "format": "Digital"}
        if platform in ("Steam", xbox.PC):
            values["play_on"] = "PC"
        if priority:
            values["priority"] = priority
        link = str(item.get("link") or "")
        if platform in xbox.PLATFORMS:
            xid = str(item.get("xbox_id") or "")
            if re.fullmatch(r"[A-Za-z0-9]{12}", xid):
                values["store_link"] = xbox.store_url(xid)
        elif link.startswith("https://") and (platform == "Steam") == ("steampowered.com" in link):
            values["store_link"] = link
        rel = str(item.get("release") or "")
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", rel)
        if not m:
            d = releases.parse_dates(rel)
            if d and d[0][1] == "day":
                rel = time.strftime("%Y-%m-%d", time.gmtime(d[0][0]))
                m = True
        if m:
            values["release"] = rel
        out = self.add("games", values)
        if out.get("error") and "release" in values and "column" in out["error"]:
            values.pop("release")      # an older sheet without the Release date column
            out = self.add("games", values)
        return out

    # ----- your own platform logos for the cases' top strip (logos.py) -----
    def logos(self):
        import logos
        return {"items": self._logos.all(), "spec": logos.SPEC}

    def set_logo(self, platform, mode):
        import webview
        paths = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Images (*.svg;*.png;*.webp;*.jpg;*.jpeg)",))
        if not paths:
            return None
        try:
            return {"ok": True, "logo": self._logos.set_file(platform, mode, paths[0])}
        except Exception as e:
            return {"error": str(e)}

    def remove_logo(self, platform):
        return self._logos.remove(str(platform or ""))

    # ----- Steam trading card idling (cards.py) -----
    def cards_view(self, looking=False):
        c = self._cards
        if looking and not c.active and not c.scanning and time.time() - (c.data.get("t") or 0) > 3600 and c.data.get("signed_in") is not False:
            threading.Thread(target=c.scan, daemon=True).start()
        return c.view()

    def cards_scan(self):
        threading.Thread(target=self._cards.scan, daemon=True).start()
        return True

    def cards_start(self):
        return self._cards.start()

    def cards_stop(self):
        self._cards.stop("Stopped.")
        return True

    def cards_settings(self, new=None):
        return self._cards.settings(new if isinstance(new, dict) else None)

    def cards_skip(self, appid, on=True):
        self._cards.skip(int(appid), bool(on))
        return True

    def cards_ignore(self, name):
        self._cards.ignore(str(name or "")[:120])
        return True

    def cards_signin(self):
        """Steam's own sign-in page in a Masterlog window; it closes by itself once your badges page opens."""
        import webview
        import cards
        win = webview.create_window("Sign in to Steam · Masterlog", cards.SIGNIN, width=980, height=780, background_color="#171A21")

        def watch():
            end = time.time() + 15 * 60
            while time.time() < end:
                time.sleep(1.5)
                try:
                    url = win.get_current_url() or ""
                except Exception:
                    return
                if re.match(r"https://steamcommunity\.com/(id|profiles)/[^/]+/badges", url):
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    self._cards.data["signed_in"] = None
                    self._cards.note = ""
                    self._cards.scan()
                    return
        threading.Thread(target=watch, daemon=True).start()
        return True

    def steam_family_unlink(self):
        self._family.forget()
        return True

    def open_inside(self, url, title="Masterlog"):
        """Opens a web page in its own Masterlog window (wikis and maps work fine there, unlike in an embedded frame)."""
        import webview
        if not re.match(r"^https://", url or ""):
            return {"error": "Only https pages can be opened."}
        win = webview.create_window(f"{title} · Masterlog", url, width=1320, height=860, background_color="#0A1430")
        return {"ok": bool(win)}

    def reddit_window(self):
        """Your subreddits in a Reddit window inside Masterlog, like any browser. Sign in there if you like: the window
        remembers it, and from then on Masterlog reads Reddit as you. Posts it shows fill the Leaks tab straight away."""
        import webview
        subs = [s["sub"] for s in self._reddit_subs()]
        url = "https://www.reddit.com/r/" + "+".join(subs) + "/new/" if subs else "https://www.reddit.com/"
        win = webview.create_window("Reddit · Masterlog", url, width=1200, height=900, background_color="#0A1430")
        sources = [("reddit", s, "r/" + s) for s in subs]
        label = {s.lower(): "r/" + s for s in subs}

        def watch():
            got, end = 0, time.time() + 2 * 3600
            while time.time() < end:
                time.sleep(3)
                try:
                    rows, _ = read_reddit_page(win)
                except Exception:
                    break   # the window was closed
                items = feeds.page_posts(rows, label) if subs else []
                if len(items) > got:
                    got = len(items)
                    self._feeds.offer(sources, items)
                    feeds.reddit_unblock()
                    self._browser.forget()
                    try:
                        self._window.evaluate_js("window.leaksFromWindow && leaksFromWindow()")
                    except Exception:
                        pass
            feeds.reddit_unblock()
            self._browser.forget()
        threading.Thread(target=watch, daemon=True).start()
        return {"ok": bool(win)}

    def browse_itch(self, url="https://itch.io/games"):
        """itch.io inside Masterlog, with an 'Add to Masterlog wishlist' button on every game page."""
        import webview
        if not hasattr(self, "_itch_bridge"):
            self._itch_bridge = ItchBridge(self)
        win = webview.create_window("itch.io · Masterlog", url, js_api=self._itch_bridge, width=1320, height=860, background_color="#0A1430")
        script = r"""
(function () {
  if (document.getElementById('ml-add')) return;
  var og = document.querySelector('meta[property="og:title"]');
  var isGame = /\.itch\.io$/.test(location.hostname) && location.pathname.split('/').filter(Boolean).length === 1;
  if (!isGame) return;
  var b = document.createElement('button');
  b.id = 'ml-add'; b.textContent = '+ Add to Masterlog wishlist';
  b.style.cssText = 'position:fixed;right:22px;bottom:22px;z-index:2147483647;padding:12px 18px;border-radius:999px;border:0;font:600 14px Segoe UI,sans-serif;background:#4A8CFF;color:#fff;box-shadow:0 8px 24px rgba(0,0,0,.4);cursor:pointer';
  b.onclick = function () {
    var t = (og && og.content) || document.title;
    window.pywebview.api.add_to_wishlist(location.href, t).then(function (r) {
      b.textContent = r && r.ok ? '\u2713 Added "' + r.name + '"' : (r && r.error) || 'Could not add it';
      b.style.background = r && r.ok ? '#2F9E44' : '#C92A2A';
    });
  };
  document.body.appendChild(b);
})();"""
        win.events.loaded += lambda: win.evaluate_js(script)
        return {"ok": True}

    def itch_added(self):
        out, self._itch_added = self._itch_added, []
        return out

    def set_reddit_app(self, app_id):
        """Optional: a free Reddit app ID, so Reddit lets Masterlog read the subreddits."""
        app_id = (app_id or "").strip()
        self._vault.set("reddit", {"id": app_id} if app_id else None)
        feeds.REDDIT_APP["id"] = app_id or None
        feeds._reddit_token.update(token=None, until=0)
        feeds._skip.pop("app", None)
        if not app_id:
            return {"ok": True, "removed": True}
        try:
            feeds._reddit_oauth()
        except Exception as e:
            self._vault.set("reddit", None)
            feeds.REDDIT_APP["id"] = None
            return {"error": f"Reddit didn't accept that app ID ({e}). Make sure the app type is 'installed app'."}
        self._feeds.cache.clear()
        return {"ok": True}

    def set_nexus_key(self, key):
        """Optional: your free personal Nexus Mods API key, to list the mods you track and endorse there."""
        key = (key or "").strip()
        if not key:
            self._vault.set("nexus", None)
            return {"ok": True, "removed": True}
        try:
            who = modpacks.nexus_validate(key)
        except Exception as e:
            return {"error": f"Nexus Mods didn't accept that key ({e})."}
        self._vault.set("nexus", {"key": key})
        return {"ok": True, "name": who.get("name")}

    def nexus_link(self, name):
        return _safe(modpacks.nexus_link, name, (self._vault.get("nexus") or {}).get("key")) or ""

    def set_ebay_keys(self, client_id, secret):
        """Optional: your free eBay developer keys, for the cheapest physical copy of wishlist games."""
        client_id, secret = (client_id or "").strip(), (secret or "").strip()
        if not client_id or not secret:
            self._vault.set("ebay", None)
            self._vault.set("ebay_token", None)
            return {"ok": True, "removed": True}
        self._vault.set("ebay", {"id": client_id, "secret": secret})
        self._vault.set("ebay_token", None)
        try:
            self._deals.ebay._token()
        except Exception as e:
            self._vault.set("ebay", None)
            return {"error": f"eBay didn't accept those keys ({e})."}
        self._deals.state["t"] = 0
        return {"ok": True}

    def milestones(self, game):
        return _safe(self._info.milestones, game) or []

    def updated(self, games):
        return _safe(self._info.updated, games) or {}

    def ui_error(self, where, msg):
        """An error in the window (a script error or a failed call), kept for the diagnostics report."""
        import diag
        diag.note(f"window {str(where)[:80]}", str(msg)[:600])
        return True

    def diagnostics(self, ui=None):
        """Settings → Source status → Copy diagnostics: versions, sources and recent errors, scrubbed of keys and names."""
        import diag, health
        try:
            info = self.platform_info()
        except Exception:
            info = {}
        return diag.report(VERSION, info, dict(self._settings or {}), health.H.report() if health.H else {}, ui if isinstance(ui, dict) else None)

    def clear_diagnostics(self):
        import diag
        diag.clear()
        return True

    def sources_health(self):
        """Settings → Sources: which outside sites answered lately, and what went wrong when they didn't."""
        import health
        return health.H.report() if health.H else {"sources": [], "alert": False}

    def events(self, follow=None):
        """Big events live now or starting within a few days (showcases, The Game Awards, sales, your own events,
        and the big events of the games you follow: favourites and your top 10)."""
        try:
            follow = [str(n)[:80] for n in follow[:30]] if isinstance(follow, list) else []
            self._events.configure(self._settings.get("events_custom"), follow)
            return self._events.current()
        except Exception as e:
            return {"events": [], "error": str(e)}

    def events_catalog(self):
        """Settings → Events: every event Masterlog follows by itself."""
        import events
        return [{"key": k, "name": v["name"], "kind": v.get("kind", "Event"), "sale": bool(v.get("sale")), "store": v.get("store")}
                for k, v in events.SERIES.items() if k != "steam_awards"]

    def event_source_check(self, url, words=""):
        """Before adding a source to one of your events: find its feed (or read the page) and show what it says."""
        import events
        got = feeds.discover(url, "")
        if got.get("error"):
            return got
        rx = events.custom_series([{"id": "x", "name": words or "x", "words": words}]).get("c:x", {}).get("match") if words else None
        if got["kind"] == "feed":
            hits = [i["title"] for i in got["items"] if rx and re.search(rx, i.get("title") or "", re.I)][:3]
            return {"kind": "feed", "url": got["url"], "title": got["title"], "count": len(got["items"]), "hits": hits}
        hits = [x[:160] for x in re.split(r"(?<=[.!?])\s+", got["text"]) if rx and re.search(rx, x, re.I)][:3]
        return {"kind": "page", "url": got["url"], "title": got["title"], "count": 0, "hits": hits}

    def news_source_check(self, url):
        """Before adding an outlet to News: find its feed."""
        got = feeds.discover(url, "")
        if got.get("error"):
            return got
        if got["kind"] != "feed" or not got["items"]:
            return {"error": f"{got.get('title') or 'That page'} has no news feed Masterlog can read. Try the site's main address, or its RSS link."}
        return {"url": got["url"], "title": got["title"][:60], "count": len(got["items"]), "latest": got["items"][0].get("title")}

    def goty(self):
        """Every year's Game of the Year winners (The Game Awards, Golden Joysticks, BAFTA, Steam Awards)."""
        try:
            return self._goty.table()
        except Exception as e:
            return {"years": [], "error": str(e)}

    def _release_year(self, name):
        """When a game first came out, on any platform. Steam's date is the PC release, which can be a port a year or
        more later (Red Dead Redemption 2: 2018 on consoles, 2019 on PC) and doesn't exist for console games, so it's
        weighed against IGDB's first release date and Wikipedia ('a 2017 action-adventure game'). An earlier year
        wins when it's at most five years earlier (a port); much earlier means a remake (Resident Evil 4, 2005 vs
        2023), and then the version you have counts."""
        key = info._norm(name)
        hit = self._info.cache.get("ryear", key)
        if hit is not None and (hit.get("y") or time.time() - (hit.get("t") or 0) < 7 * 86400):
            return hit.get("y")
        import releases
        ed = releases.edition_of(name)
        if ed:
            # an edition counts in the year the game first came out (Skyrim Special Edition: 2011)
            y = self._release_year(ed[0])
            if y:
                self._info.cache.put("ryear", key, {"y": y, "t": time.time()})
                return y
        y, failed = self._goty.year_of(name), False
        if not y:
            yr = lambda v: int(m.group(1)) if (m := re.search(r"\b(19[789]\d|20\d\d)\b", str(v or ""))) else None
            steam = yr((_safe(self._info.about, {"name": name}) or {}).get("release"))
            originals = []
            try:
                ig = self._igdb.game(name) if self._igdb and self._igdb.configured() else None
                if ig and ig.get("first_release_date"):
                    originals.append(time.gmtime(int(ig["first_release_date"])).tm_year)
            except Exception:
                failed = True
            try:
                import lore
                w = lore.wikipedia(name)
                if w:
                    wy = yr(w.get("description")) or yr((re.search(r"\bis an? ((?:19|20)\d\d)\b", w.get("extract") or "") or [None, None])[1])
                    if wy:
                        originals.append(wy)
            except Exception:
                failed = True
            orig = min(originals) if originals else None
            if steam and orig:
                y = orig if 0 <= steam - orig <= 5 else steam
            else:
                y = steam or orig
        # nothing found because a site couldn't be reached: look again in an hour rather than in a week
        stamp = time.time() - (7 * 86400 - 3600 if not y and failed else 0)
        self._info.cache.put("ryear", key, {"y": y, "t": stamp})
        return y

    def release_info(self, game):
        """When it came out, where first, later ports, and newer versions (see releases.py). An edition (Skyrim
        Special Edition) is the original game, updated: it shows the original's release, with its own date as a
        line under it. A date you set in Modify always wins."""
        import releases
        name = (game or {}).get("name") or ""
        manual = (game or {}).get("release")
        ed = None if manual else releases.edition_of(name)
        if not ed:
            return self._rinfo(name, manual)
        key = "ed|" + info._norm(name)
        hit = self._info.cache.get("rinfo", key)
        if hit is not None:
            return dict(hit)
        base, own = self._rinfo(ed[0], None) or {}, self._rinfo(name, None) or {}
        if base.get("date") and (not own.get("date") or base["date"] <= own["date"] + 86400):
            later = own.get("date") and own["date"] - base["date"] > 31 * 86400
            out = {**base, "edition_of": ed[0],
                   "edition": {"name": ed[1], "date": own["date"] if later else None, "precision": own.get("precision")}}
        else:
            out = own   # the original couldn't be found (or came out after it, so it's not the same game)
        self._info.cache.put("rinfo", key, out)
        return dict(out)

    def _rinfo(self, name, manual):
        import releases
        import lore
        year = int(str(manual)[:4]) if manual and str(manual)[:4].isdigit() else None
        key = info._norm(name) + f"|{year or ''}"
        hit = self._info.cache.get("rinfo", key)
        if hit is not None:
            out = dict(hit)
        else:
            out = _safe(releases.from_igdb, self._igdb, name, year)
            if not out:
                entries = []
                try:
                    w = lore.wikipedia(name + (f" {year}" if year else ""))
                    if w and w.get("title"):
                        facts = lore.article(w["title"]).get("facts") or []
                        rel = next((f["value"] for f in facts if re.match(r"release", f["label"], re.I)), "")
                        entries = releases.from_wikipedia_release(rel)
                except Exception:
                    pass
                out = releases.combine(entries) or {}
                if out:
                    out["source"] = "Wikipedia"
            # Steam's date is the PC one: a port when it came later than the first release
            try:
                steam = (self._info.about({"name": name, "release": manual}) or {}).get("release")
                st = (releases.parse_dates(steam) or [(None, None)])[0]
                if st[0]:
                    if not out:
                        out = {"date": st[0], "precision": st[1], "platforms": ["PC"], "ports": [], "source": "Steam"}
                    elif "PC" not in out.get("platforms", []) and not any(p["platform"] == "PC" for p in out.get("ports", [])) and st[0] - out["date"] > 31 * 86400:
                        out.setdefault("ports", []).append({"platform": "PC", "date": st[0], "precision": st[1]})
                        out["ports"].sort(key=lambda x: x["date"])
            except Exception:
                pass
            out.setdefault("newer", [])
            self._info.cache.put("rinfo", key, out)
        if year:
            ts = releases.parse_dates(str(manual).replace("-", " "))
            d = releases._ts(*[int(x) for x in str(manual).split("-")[:3]]) if re.match(r"\d{4}-\d{2}-\d{2}", str(manual)) else None
            out = {**out, "date": d or (ts[0][0] if ts else out.get("date")), "precision": "day", "manual": True}
        return out

    def release_dates(self, games):
        """{name: unix time} for sorting by release date: the date you set, else a known one; the rest are looked up
        quietly in the background, a few at a time."""
        out, missing = {}, []
        for g in (games or [])[:800]:
            name, manual = g.get("name"), g.get("release")
            if manual and re.match(r"\d{4}-\d{2}-\d{2}", manual):
                import releases
                out[name] = releases._ts(*[int(x) for x in manual.split("-")[:3]])
                continue
            import releases
            hit = self._info.cache.get("rinfo", ("ed|" + info._norm(name)) if releases.edition_of(name) else info._norm(name) + "|")
            if hit is not None:
                if hit.get("date"):
                    out[name] = hit["date"]
            else:
                missing.append(g)
        if missing and not getattr(self, "_dates_busy", False):
            def fill(batch):
                self._dates_busy = True
                try:
                    for g in batch:
                        _safe(self.release_info, {"name": g.get("name")})
                finally:
                    self._dates_busy = False
            threading.Thread(target=fill, args=(missing[:30],), daemon=True).start()
        return {"dates": out, "pending": len(missing)}

    def release_year(self, name):
        return _safe(self._release_year, name)

    def release_years(self, names):
        """{name: year} for games whose release year is known; the rest are looked up in the background, four at a
        time, so asking again a little later fills them in."""
        out, missing = {}, []
        for n in (names or [])[:800]:
            hit = self._info.cache.get("ryear", info._norm(n))
            if hit is not None and (hit.get("y") or time.time() - (hit.get("t") or 0) < 7 * 86400):
                if hit.get("y"):
                    out[n] = hit["y"]
            else:
                missing.append(n)
        with self._lock_years():
            queue = getattr(self, "_years_queue", None)
            if queue is None:
                queue = self._years_queue = []
            fresh = [n for n in missing if n not in queue]
            queue.extend(fresh)
            if queue and not getattr(self, "_years_busy", False):
                self._years_busy = True
                threading.Thread(target=self._fill_years, daemon=True).start()
            pending = len(queue)
        return {"years": out, "pending": pending}

    def _lock_years(self):
        if not hasattr(self, "_years_lock"):
            self._years_lock = threading.Lock()
        return self._years_lock

    def _fill_years(self):
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(4) as pool:
                while True:
                    with self._lock_years():
                        batch = self._years_queue[:8]
                    if not batch:
                        break
                    list(pool.map(lambda n: _safe(self._release_year, n), batch))
                    with self._lock_years():
                        self._years_queue = [n for n in self._years_queue if n not in batch]
        finally:
            self._years_busy = False

    def awards(self, game):
        """Real-world wins and nominations: The Game Awards first, then the Golden Joysticks, BAFTA and the Steam Awards."""
        import lore
        name = (game or {}).get("name", "")
        key = info._norm(name)
        hit = self._info.cache.get("awards2", key)
        if hit is not None:
            return hit
        year = None
        try:
            m = re.search(r"(19|20)\d\d", str((self._info.about(game) or {}).get("release") or ""))
            year = int(m.group(0)) if m else None
        except Exception:
            pass
        try:
            out = lore.awards(name, year)
        except Exception:
            return {"ceremonies": [], "wins": 0, "noms": 0, "goty": 0, "error": True}
        self._info.cache.put("awards2", key, out)
        return out

    def book_info(self, book):
        return _safe(self._info.book, book)

    def book_recap(self, book, page=0, pages=0, earlier=None):
        """What happened so far, up to your bookmark (recap.py: Wikipedia's plot, cut before the page you're on)."""
        import recap
        try:
            return recap.recap(book or {}, int(page or 0), int(pages or 0), [b for b in (earlier or []) if isinstance(b, dict)])
        except Exception as e:
            return {"error": str(e) or e.__class__.__name__, "parts": [], "previously": []}

    def clear_covers(self):
        self._art.clear()
        return True

    def open(self, url):
        try:
            platforms.open_url(url)  # handles steam://, heroic:// and normal links
            return True
        except Exception as e:
            return str(e)

    def open_path(self, path):
        """Opens a save or settings folder from the Wiki tab. Only folders that exist on this PC; the part of the path
        PCGamingWiki leaves as a placeholder (like <user id>) is dropped, so the game's own folder opens."""
        if sys.platform != "win32" or not isinstance(path, str) or len(path) > 400:
            return "Only on Windows."
        p = re.split(r"[<>]", path, 1)[0]
        p = os.path.expandvars(p.replace("/", "\\")).rstrip("\\ ")
        if "%" in p or not os.path.isabs(p):
            return "That folder isn't on this PC."
        if not os.path.isdir(p) or len(p) <= 3:
            return "That folder isn't on this PC."
        os.startfile(p)
        return True

    def toggle_big_picture(self):
        """Borderless fullscreen: no window frame, no taskbar."""
        if not self._window:
            return False
        self._window.toggle_fullscreen()
        self._fullscreen = not getattr(self, "_fullscreen", bool(self._settings.get("big_picture")))
        c = getattr(self, "_chrome", None)
        if not self._fullscreen and c and not self._settings.get("native_titlebar"):
            threading.Timer(0.4, c.apply).start()   # leaving fullscreen brings the caption back; take it off again
        return self._fullscreen

    # ----- Masterlog's own title bar (Windows) -----
    def _page_background(self, on):
        try:
            self._window.evaluate_js(f"window.setBackground && setBackground({'true' if on else 'false'})")
        except Exception:
            pass

    def _setup_chrome(self, *_):
        self._chrome = chrome.Chrome(self._window)
        if self._settings.get("native_titlebar") or self._fullscreen:
            self._chrome.tint()
        elif not self._chrome.apply():
            self._chrome.tint()
        if not self._fullscreen and not getattr(self, "_start_hidden", False):   # in the tray: maximized when opened
            try:
                self._chrome.maximize()   # Masterlog always opens maximized (inside the taskbar)
            except Exception:
                pass

    # ----- which system Masterlog runs on, and controllers on Linux -----
    def platform_info(self):
        return {"os": "windows" if platforms.WINDOWS else "linux" if platforms.LINUX else sys.platform,
                "deck": platforms.on_deck(), "game_mode": platforms.game_mode(),
                "native_pad": platforms.LINUX, "appimage": bool(platforms.appimage())}

    def pad_state(self):
        """Linux only: the controller as the page's gamepad code expects it (see linuxpad)."""
        if not platforms.LINUX:
            return None
        if getattr(self, "_pads", None) is None:
            import linuxpad
            self._pads = linuxpad.Pads()
        try:
            return self._pads.state()
        except Exception:
            return None

    def window_chrome(self):
        c = getattr(self, "_chrome", None)
        return {"custom": bool(c and c.applied), "max": bool(c and c.maximized()), "native_pref": bool(self._settings.get("native_titlebar")),
                "windows": sys.platform == "win32"}

    def win_drag(self):
        c = getattr(self, "_chrome", None)
        return bool(c and c.applied and c.drag())

    def win_min(self):
        c = getattr(self, "_chrome", None)
        if c:
            c.minimize()
        elif self._window:
            self._window.minimize()
        return True

    def win_max(self):
        c = getattr(self, "_chrome", None)
        return c.toggle_max() if c else False

    def win_close(self):
        if self._wants_tray():
            threading.Thread(target=self._hide_to_tray, daemon=True).start()
            return True
        return self.quit_app()


    # ----- 2.1: your devices, authenticator codes, the phone, snapshots and exports -----
    def _need_script(self, version=11):
        client = self._script()
        if not client:
            raise ValueError("Connect your sync first (paste your connection link above).")
        info = self._script_info(client) or {}
        if (info.get("v") or 0) < version:
            raise ValueError("This needs the new connection script (version 11). Update it once with the steps below.")
        return client

    def _call(self, body, client=None):
        client = client or self._need_script()
        return client._call(body={**body, "key": client.key})

    def security(self):
        """Settings → Sync: your devices, whether codes are on, how many recovery codes are left."""
        client = self._script()
        if not client:
            return {"connected": False, "cloud": self._cloud.status()}
        info = self._script_info(client) or {}
        out = {"connected": True, "script": info.get("v"), "sheet": info.get("sheet", True), "cloud": self._cloud.status(), "phone": WEB_APP}
        if (info.get("v") or 0) >= 11:
            try:
                out.update(self._call({"action": "devices"}, client))
            except Exception as e:
                out["error"] = str(e)
        return out

    def totp_begin(self, code=""):
        """Turning authenticator codes on: a new secret for your authenticator app (shown once, as a QR code)."""
        try:
            secret = base64.b32encode(os.urandom(20)).decode()
            out = self._call({"action": "totp_setup", "secret": secret, "code": code or ""})
            if out.get("error"):
                return out
            uri = f"otpauth://totp/Masterlog?secret={secret}&issuer=Masterlog&digits=6&period=30"
            return {"ok": True, "secret": " ".join(secret[i:i + 4] for i in range(0, 32, 4)), "qr": _qr(uri)}
        except Exception as e:
            return {"error": str(e)}

    def totp_finish(self, code):
        """The first code from the app proves it's set up. Hands back 8 recovery codes, shown this once."""
        try:
            codes = ["".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(10)) for _ in range(8)]
            out = self._call({"action": "totp_confirm", "code": (code or "").strip(), "recovery": [hashlib.sha256(c.encode()).hexdigest() for c in codes]})
            if out.get("error"):
                return out
            info = self._settings.get("script_info")
            if isinstance(info, dict):
                info["totp"] = True          # codes are on now, not at the next daily check
                self._write_settings()
            return {"ok": True, "codes": [c[:5] + "-" + c[5:] for c in codes]}
        except Exception as e:
            return {"error": str(e)}

    def save_recovery(self, codes):
        """Save as .txt: into your Downloads folder (never the sheet, never Drive)."""
        try:
            folder = os.path.join(os.path.expanduser("~"), "Downloads")
            if not os.path.isdir(folder):
                folder = os.path.expanduser("~")
            path = os.path.join(folder, "Masterlog recovery codes.txt")
            text = ("Masterlog recovery codes\n\nEach code adds one device once, if your phone with the authenticator app is lost.\n"
                    "Keep this file somewhere safe and offline (a USB stick, a password manager, or printed). Not in your sheet or Drive.\n\n"
                    + "\n".join(str(c)[:12] for c in (codes or [])[:8]) + "\n")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return {"ok": True, "path": path}
        except Exception as e:
            return {"error": str(e)}

    def pair_code(self, code):
        """This device asks to join with a code from your authenticator app (or a recovery code)."""
        link = (self._settings.get("sheet_url") or "").strip()
        try:
            c = sheet.ScriptClient(link)
            if not self._vault.get("device"):
                self._vault.set("device", pair.new_device())
            out = c._call(body={"action": "pair", "name": socket.gethostname()[:60], "pub": self._vault.get("device")["pub"],
                                "kind": "deck" if sys.platform.startswith("linux") else "pc", "code": (code or "").strip()})
        except Exception as e:
            return {"error": str(e), "code": getattr(e, "code", None)}
        if not out.get("key"):
            return {"error": out.get("error") or "That didn't work."}
        self._settings["sheet_key"] = out["key"]
        self._settings["joined"] = True
        self._settings["take_key"] = True        # rejoining after a lockdown: the key your other devices send replaces the old one
        self._settings.pop("pair_pending", None)
        self._settings.pop("script_info", None)
        self._client = None
        self._write_settings()
        self._cloud.soon(0.5)
        return {"ok": True, "title": out.get("title"), "recovery_left": out.get("recovery_left")}

    def device_revoke(self, device_id, code=""):
        try:
            return self._call({"action": "device_revoke", "id": device_id, "code": (code or "").strip()})
        except Exception as e:
            return {"error": str(e)}

    def lockdown(self, code=""):
        """Lock everyone out: every other device's key stops working, and the encryption key changes, so files
        they already have can't open anything sent from now on. This device stays connected with a new key."""
        try:
            out = self._call({"action": "lockdown", "code": (code or "").strip()})
            if out.get("error"):
                return out
            self._settings["sheet_key"] = out["key"]
            self._settings["joined"] = False
            self._settings.pop("state_meta", None)
            self._client = None
            self._vault.set("sync", {"key": base64.b64encode(os.urandom(32)).decode()})
            self._store.set_meta("cloud_seen", {}, local=True)
            self._cloud.seen = {}
            self._write_settings()
            self._cloud.touch()
            return {"ok": True}
        except Exception as e:
            return {"error": str(e)}

    def library_everywhere(self):
        """One-time choice: this device's library, covers, banners and settings become every device's. The
        others swap theirs for it at their next sync, after keeping a snapshot of what they had."""
        try:
            if not self._store.ready:
                return {"error": "This device has no library yet."}
            if not self._cloud.key():
                return {"error": "This device doesn't have the encryption key yet, so it can't send its library."}
            out = self._store.take_over()
            meta = self._settings.setdefault("state_meta", {})
            for name in self._state_sections():
                meta[name] = {"hash": None, "t": time.time()}   # counts as changed here now: newest, so it wins everywhere
            self._write_settings()
            self._cloud.touch()
            self._cloud.hurry()
            return out
        except Exception as e:
            return {"error": str(e) or "Couldn't send this library to your other devices."}

    def phone_link(self):
        """Add a phone: a QR code for the phone version. It carries only your connection link, which opens
        nothing without a code from your authenticator app; the part after # never leaves the phone."""
        try:
            client = self._need_script()
            # ask the script itself: the daily note of what it can do may be older than turning codes on
            if not self._call({"action": "devices"}, client).get("totp"):
                return {"error": "Turn on authenticator codes first: the phone joins with one."}
            url = WEB_APP + "#c=" + base64.urlsafe_b64encode(client.url.encode()).decode().rstrip("=")
            self._cloud.hurry()          # the phone gets its key from this PC: send it within seconds, not at the next sync
            return {"ok": True, "url": url, "qr": _qr(url)}
        except Exception as e:
            return {"error": str(e)}

    def _daily_snapshot(self):
        if self._store.ready and snapshots.due(self._dir):
            snapshots.save(self._dir, self._store.snapshot())

    def snapshot_list(self):
        return {"device": snapshots.listing(self._dir)[:40], "drive": (self._store.meta.get("drive_snaps") or {})}

    def snapshot_restore(self, name, where="device"):
        try:
            if where == "drive":
                client = self._script()
                if not client or not re.fullmatch(r"ml-snap-\d\d\.bin", name or ""):
                    raise ValueError("No such snapshot.")
                data = (client.file_get(name) or {}).get("data")
                snap = cloud.unseal(self._cloud.key(), base64.b64decode(data))
            else:
                snap = snapshots.load(self._dir, name)
            snapshots.save(self._dir, self._store.snapshot(), "before-restore")
            n = self._store.restore_snapshot(snap)
            return {"ok": True, "rows": n}
        except Exception as e:
            return {"error": str(e) or "Couldn't restore that snapshot."}

    def export_csv(self):
        """Export: a zip with every tab as a CSV file (opens in Excel or Google Sheets), in the backups folder."""
        try:
            b = backup.make(self._dir, self.sync(), {k: self._settings.get(k) for k in SHARED_PREFS})
            self.open_backups()
            return {"ok": True, "file": b["file"]}
        except Exception as e:
            return {"error": str(e)}

    def export_sheet(self):
        """Export to sheet: your library written into your sheet's tabs (changed cells only; nothing deleted)."""
        try:
            client = self._need_script()
            if not (self._script_info(client) or {}).get("sheet", True):
                raise ValueError("Your connection has no sheet. Use Save as CSV instead.")
            done = {}
            for tab in storemod.TABS:
                headers, rows = self._store.table(tab)
                out = self._call({"action": "sheet_write", "tab": tab, "headers": headers, "rows": rows}, client)
                if out.get("error"):
                    raise ValueError(out["error"])
                done[tab] = {"changed": out.get("changed", 0), "added": out.get("added", 0)}
            return {"ok": True, "tabs": done}
        except Exception as e:
            return {"error": str(e)}

    # ----- the tray (tray.py): closing hides Masterlog there when you've chosen so -----
    def _wants_tray(self):
        import tray
        return bool(self._settings.get("close_to_tray")) and tray.available() and not getattr(self, "_quitting", False)

    def _tray_start(self):
        import tray
        if getattr(self, "_tray", None) is None:
            self._tray = tray.Tray(resource("icon.png"), self._show_window, self.quit_app, now=self._tray_line, on_game=self._tray_open_game)
        return self._tray.start()

    def _tray_line(self):
        if self._settings.get("tray_now_playing") is False:
            return {}
        import tray
        now = self.now_playing()
        return {"text": tray.now_text(now, self._last_session), "game": (now or self._last_session or {}).get("game")}

    def _tray_refresh(self):
        t = getattr(self, "_tray", None)
        if t:
            threading.Thread(target=t.refresh, daemon=True).start()

    def _tray_open_game(self, game):
        self._show_window()
        if game and self._window:
            try:
                self._window.evaluate_js(f"window.openGameByName && openGameByName({json.dumps(game)})")
            except Exception:
                pass

    def _tray_stop(self):
        t = getattr(self, "_tray", None)
        if t:
            t.stop()
        self._tray = None

    def _hide_to_tray(self):
        if not self._tray_start():
            return self.quit_app()
        try:
            self._window.hide()
        except Exception:
            pass
        self._hidden = True
        self._cloud.soon(0.2)          # in the tray: send what's waiting now
        self._page_background(True)
        self._tray.tell_once()

    def _show_window(self):
        w = self._window
        if not w:
            return
        try:
            w.show()
            w.restore()
        except Exception:
            pass
        self._start_hidden = self._hidden = False
        self._page_background(False)
        c = getattr(self, "_chrome", None)
        try:
            if c:
                c.maximize()
                c.to_front()
        except Exception:
            pass
        if not self._settings.get("close_to_tray"):
            self._tray_stop()   # the icon was only there for a start with Windows

    def _on_closing(self, *_):
        """The window's own close (Alt+F4, Windows' title bar, Windows shutting down): to the tray instead, when
        you've chosen so. Changes not yet on your other devices go up first; if they can't, Masterlog stays open
        and says so (Windows then offers to shut down anyway)."""
        if self._wants_tray():
            threading.Thread(target=self._hide_to_tray, daemon=True).start()
            return False
        if not getattr(self, "_quit_anyway", False) and not self._cloud.flush(6):
            threading.Thread(target=self._warn_close, daemon=True).start()
            return False
        return True

    def _warn_close(self):
        self._show_window()
        try:
            self._window.evaluate_js("window.closeWarning && closeWarning()")
        except Exception:
            pass

    def cloud_status(self):
        return self._cloud.status()

    def cloud_now(self):
        """The sync light, clicked: send and fetch now."""
        ok = self._cloud.run()
        return {**self._cloud.status(), "ok": ok}

    def cloud_nudge(self):
        self._cloud.nudge()
        return True

    def quit_app(self, force=False):
        """Quit (tray menu, close button, Close anyway). Changes still waiting go up first, for up to 8 seconds;
        if they can't, the page asks: Retry, Close anyway or Keep open."""
        if not force and self._cloud.pending:
            if not self._cloud.flush(8):
                threading.Thread(target=self._warn_close, daemon=True).start()
                return {"warn": True, **self._cloud.status()}
        self._quit_anyway = True
        self._quitting = True
        try:
            self._cards.shutdown()
        except Exception:
            pass
        self._tray_stop()
        inst = getattr(self, "_instance", None)
        if inst:
            inst.release()
        try:
            if self._window:
                self._window.destroy()
        except Exception:
            pass
        return True

    # ----- the sheet's connection script keeps itself up to date (version 6 and later) -----
    def _script_bundled(self):
        try:
            with open(resource(os.path.join("ui", "connect.gs")), encoding="utf-8") as f:
                code = f.read()
            m = re.search(r"^\s*script: (\d+),", code, re.M)
            return (int(m.group(1)) if m else 0), code
        except OSError:
            return 0, ""

    def _maybe_update_script(self, client, current, force=False):
        """Sends a newer connection script to the sheet. If Google refuses (most often: the script hasn't been
        allowed to update itself yet), Masterlog keeps working with the script it has, says so only in
        Settings → Sheet, and quietly tries again at most once a day (or when you press Try again)."""
        self._script_current = current
        bundled, code = self._script_bundled()
        last = self._settings.get("script_update") or {}
        if current < 6 or bundled <= current:
            if last:                                  # caught up (pasted by hand, or updated from another PC)
                self._settings.pop("script_update", None)
                self._write_settings()
            return
        if not force:
            if getattr(self, "_script_tried", 0) >= bundled:
                return                                # once per version per run
            if last.get("version") == bundled and last.get("from") == current and time.time() - (last.get("at") or 0) < SCRIPT_RETRY:
                return
        self._script_tried = bundled
        def run():
            try:
                client.self_update(code, bundled)
                self._settings.pop("script_update", None)
                self._script_note = {"ok": True, "version": bundled}
            except Exception as e:                    # kept for Settings; never a pop-up
                self._settings["script_update"] = {"version": bundled, "from": current, "at": time.time(), "error": str(e)[:500]}
            try:
                self._write_settings()
            except OSError:
                pass
        if force:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def _script_status(self):
        """For Settings → Sheet: the script is behind and couldn't update itself."""
        last = self._settings.get("script_update")
        if not last:
            return None
        e = last.get("error") or ""
        if "script.external_request" in e or "UrlFetchApp" in e:
            problem = "Google hasn't allowed the script to update itself yet."
        elif "Apps Script API" in e:
            problem = "The Google Apps Script API is switched off."
        elif "manifest" in e:
            problem = "The script doesn't have Masterlog's manifest yet."
        else:
            problem = e
        return {"current": getattr(self, "_script_current", None) or last.get("from"), "bundled": last.get("version"), "problem": problem}

    def retry_script_update(self):
        """Settings → Sheet → Try again."""
        client = self._script()
        if not client:
            return {"error": "Set up the connection script first (Settings → Sync & security)."}
        current = (self._script_info(client, force=True) or {}).get("v") or 10
        bundled = self._script_bundled()[0]
        if current >= bundled:
            return {"ok": True, "version": current}
        self._maybe_update_script(client, current, force=True)
        if self._settings.get("script_update"):
            return {"error": self._script_status()["problem"]}
        self._script_note = None                      # this answer already says so
        return {"ok": True, "version": bundled}

    def waves(self):
        """Masterlog's updates, grouped into named waves (waves.json, bundled with the app), newest first."""
        try:
            with open(resource("waves.json"), encoding="utf-8") as f:
                waves = json.load(f)
        except Exception:
            return {"waves": [], "current": VERSION}
        try:
            n = int(VERSION.split(".")[2]) if VERSION.startswith("1.0.") else None   # 1.0.54, or a hotfix of it: 1.0.54.1
        except Exception:
            n = None
        for w in waves:
            if w.get("major"):      # 2.0 and later count their own builds: 2.0.0, 2.0.1…
                mine = VERSION.startswith(w["major"] + ".")
                w["current"] = mine
                w["versions"] = f"{w['major']}.0" + (f" – {'.'.join(VERSION.split('.')[:3])}" if mine and VERSION.split(".")[2:3] != ["0"] else "")
            else:
                w["current"] = n is not None and w["from"] <= n <= (w["to"] or 10 ** 9)
                w["versions"] = f"1.0.{w['from']}" + (f" – 1.0.{w['to']}" if w.get("to") and w["to"] != w["from"] else "" if w.get("to") else f" – 1.0.{n}" if n and n > w["from"] else "")
            for k, h in enumerate(w.get("hotfixes") or [], 1):
                h["n"] = k
                h["current"] = h.get("v") == VERSION
        return {"waves": list(reversed(waves)), "current": VERSION}

    def connection_manifest(self):
        with open(resource(os.path.join("ui", "appsscript.json")), encoding="utf-8") as f:
            return f.read()

    def connection_script(self):
        with open(resource(os.path.join("ui", "connect.gs")), encoding="utf-8") as f:
            return f.read()

    # ----- updates -----
    def update_check(self):
        try:
            return self._updater.check()
        except Exception as e:
            return {"error": str(e), "current": VERSION}

    def update_apply(self):
        err = self._updater.apply()
        if err:
            return {"error": err}
        threading.Timer(0.8, self._quit).start()
        return {"ok": True}

    def update_progress(self):
        return self._updater.progress

    # ----- your other PCs: copy everything once over your network, then keep in step through the sheet -----
    def _bundle(self):
        if not self._vault.get("sync"):   # the key your PCs use to seal account keys they share through the sheet
            self._vault.set("sync", {"key": base64.b64encode(os.urandom(32)).decode()})
        saver.flush()   # anything still waiting to be written goes in too
        files = {"accounts.json": base64.b64encode(json.dumps(self._accounts.state).encode()).decode(),
                 "names.json": base64.b64encode(json.dumps(self._names).encode()).decode()}
        for name in ("dlc_owned.json", "last_sync.json"):
            try:
                with open(os.path.join(self._dir, name), "rb") as f:
                    files[name] = base64.b64encode(f.read()).decode()
            except OSError:
                pass
        audio = None
        p = self._ambience_file()
        if p and os.path.getsize(p) <= 60 * 1024 * 1024:
            with open(p, "rb") as f:
                audio = {"ext": os.path.splitext(p)[1].lower(), "data": base64.b64encode(f.read()).decode()}
        return {"v": 1, "from": socket.gethostname(), "t": time.time(), "version": VERSION,
                "settings": {k: v for k, v in self._settings.items() if k not in MACHINE_ONLY},
                "vault": {k: v for k, v in self._vault._data.items() if k != "device"}, "files": files, "covers": self._art.mine(with_files=True), "audio": audio}

    def _apply_bundle(self, b):
        if b.get("v") != 1:
            raise ValueError("That PC runs a different Masterlog. Update both and try again.")
        for name, data in (b.get("files") or {}).items():
            if name not in ("accounts.json", "names.json", "dlc_owned.json", "last_sync.json"):
                continue
            tmp = os.path.join(self._dir, name + ".tmp")
            with open(tmp, "wb") as f:
                f.write(base64.b64decode(data))
            os.replace(tmp, os.path.join(self._dir, name))
        for k, v in (b.get("vault") or {}).items():
            self._vault.set(k, v)          # sealed again with this PC's own Windows protection
        covers = 0
        for k, item in (b.get("covers") or {}).items():
            covers += bool(_safe(self._art.adopt, k, item))
        incoming = {k: v for k, v in (b.get("settings") or {}).items() if k not in MACHINE_ONLY}
        self._settings.update(incoming)
        a = b.get("audio")
        if a and a.get("ext") in AUDIO_TYPES:
            folder = os.path.join(self._dir, "audio")
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, "ambience" + a["ext"])
            with open(dest, "wb") as f:
                f.write(base64.b64decode(a["data"]))
            self._settings["ambience_path"] = dest
        self._settings.pop("state_meta", None)
        self._write_settings()
        self._client = None
        saver.flush()
        return {"from": b.get("from"), "keys": sorted(k for k in (b.get("vault") or {}) if k != "sync"), "covers": covers, "audio": bool(a),
                "sheet": bool(incoming.get("sheet_key"))}

    def share_start(self):
        if not getattr(self, "_share", None):
            self._share = pair.Share(self._bundle)
        try:
            return self._share.start()
        except OSError as e:
            return {"stage": "error", "error": f"Couldn't open the network for sharing ({e})."}

    def share_status(self):
        return getattr(self, "_share", None) and self._share.state or {"stage": "off"}

    def share_decide(self, ok):
        if getattr(self, "_share", None):
            self._share.decide(ok)
        return True

    def share_stop(self):
        if getattr(self, "_share", None):
            self._share.stop()
        return True

    def receive_find(self):
        try:
            return {"pcs": pair.discover()}
        except OSError as e:
            return {"pcs": [], "error": str(e)}

    def receive_start(self, ip, port=None):
        if not getattr(self, "_receive", None):
            self._receive = pair.Receive(self._apply_bundle)
        try:
            return self._receive.start((ip or "").strip(), port or pair.PORT)
        except ValueError as e:
            return {"stage": "error", "error": str(e)}

    def receive_status(self):
        return getattr(self, "_receive", None) and self._receive.state or {"stage": "off"}

    def restart_app(self):
        """After copying from another PC: start again so every account and key is picked up."""
        if platforms.relaunch():
            threading.Timer(0.6, self._quit).start()
        return True

    # keeping your PCs in step: small things only, through your sheet's script; account keys go encrypted
    def _state_sections(self):
        out = {"prefs": {k: self._settings.get(k) for k in SHARED_PREFS if k in self._settings},
               "blacklist": sorted(self._accounts.state.get("blacklist") or []),
               "dlc": self.dlc_marks(), "names": self._names,
               "covers": {k: {kk: v[kk] for kk in ("src", "url", "t")} for k, v in self._art.mine().items() if v.get("url")},
               "files": self._files_local()}
        sync = (self._vault.get("sync") or {}).get("key")
        if sync:
            secret = {k: v for k, v in self._vault._data.items() if k not in ("sync", "device", "steam_family")}
            if self._settings.get("sgdb_key"):
                secret["_sgdb"] = self._settings["sgdb_key"]          # the SteamGridDB key travels the same sealed way
            out["secrets"] = {"blob": base64.b64encode(pair.seal(base64.b64decode(sync), secret, b"masterlog secrets")).decode(),
                              "hash": hashlib.sha256(json.dumps(secret, sort_keys=True).encode()).hexdigest()}
        return out

    def _apply_section(self, name, data):
        if name == "prefs":
            self._settings.update({k: v for k, v in (data or {}).items() if k in SHARED_PREFS})
            self._write_settings()
        elif name == "blacklist":
            self._accounts.state["blacklist"] = sorted(set(data or []))
            self._accounts._save()
        elif name == "dlc":
            tmp = self._dlc_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data or {}, f, ensure_ascii=False)
            os.replace(tmp, self._dlc_path())
        elif name == "names":
            self._names = data or {}
            saver.save_later(self._names_path, lambda: self._names)
        elif name == "covers":
            for k, item in (data or {}).items():
                _safe(self._art.adopt, k, item)
        elif name == "files":
            self._files_pull(self._script(), data)
        elif name == "secrets":
            sync = (self._vault.get("sync") or {}).get("key")
            if not sync:
                raise ValueError("no sealing key yet")
            if sync and data and data.get("blob"):
                secret = pair.unseal(base64.b64decode(sync), base64.b64decode(data["blob"]), b"masterlog secrets")
                sg = secret.pop("_sgdb", None)
                if sg and sg != self._settings.get("sgdb_key"):
                    self._settings["sgdb_key"] = sg
                    self._art.sgdb_key = sg
                    self._write_settings()
                for k in set(self._vault._data) - set(secret) - {"sync", "device"}:
                    self._vault.set(k, None)
                for k, v in secret.items():
                    if k not in ("sync", "device"):
                        self._vault.set(k, v)
                feeds.REDDIT_APP["id"] = (self._vault.get("reddit") or {}).get("id")

    def _files_local(self):
        out = {}
        p = self._ambience_file()
        if p and os.path.getsize(p) <= 20 * 1024 * 1024:
            out["ambience" + os.path.splitext(p)[1].lower()] = {"t": int(os.path.getmtime(p)), "size": os.path.getsize(p)}
        for k, e in self._art.mine().items():
            if e.get("src") == "custom":
                path = os.path.join(self._art.dir, e["file"])
                if os.path.exists(path) and os.path.getsize(path) <= 20 * 1024 * 1024:
                    out["cover-" + hashlib.sha1(k.encode()).hexdigest()[:16] + os.path.splitext(e["file"])[1]] = {"t": int(e.get("t") or 0), "size": os.path.getsize(path), "key": k}
        out.update(self._logos.local_files())
        return out

    def _files_push(self, client, local, remote):
        for name, f in local.items():
            r = remote.get(name)
            if r and r.get("t", 0) >= f["t"]:
                continue
            path = (self._ambience_file() if name.startswith("ambience") else self._logos.path_of(name) if name.startswith("logo-")
                    else os.path.join(self._art.dir, self._art.index[f["key"]]["file"]))
            with open(path, "rb") as fh:
                data = base64.b64encode(fh.read()).decode()
            ext = os.path.splitext(name)[1]
            mime = AUDIO_TYPES.get(ext) or {".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml"}.get(ext, "image/jpeg")
            client.file_put(name, data, mime)

    def _files_pull(self, client, remote):
        local = self._files_local()
        for name, f in (remote or {}).items():
            mine = local.get(name)
            if mine and mine.get("t", 0) >= f.get("t", 0):
                continue
            data = (client.file_get(name) or {}).get("data")
            if not data:
                continue
            if name.startswith("ambience"):
                ext = os.path.splitext(name)[1]
                if ext not in AUDIO_TYPES:
                    continue
                folder = os.path.join(self._dir, "audio")
                os.makedirs(folder, exist_ok=True)
                for old in os.listdir(folder):
                    if old.startswith("ambience"):
                        try:
                            os.remove(os.path.join(folder, old))
                        except OSError:
                            pass
                dest = os.path.join(folder, "ambience" + ext)
                with open(dest, "wb") as fh:
                    fh.write(base64.b64decode(data))
                os.utime(dest, (f["t"], f["t"]))
                self._settings["ambience_path"] = dest
                self._write_settings()
            elif name.startswith("logo-") and f.get("plat"):
                self._logos.adopt(name, f, data)
            elif f.get("key"):
                self._art.adopt(f["key"], {"src": "custom", "data": data, "t": f.get("t")})

    def _state_sync(self, client, got=None):
        if not self._vault.get("sync") and not self._settings.get("joined"):
            self._vault.set("sync", {"key": base64.b64encode(os.urandom(32)).decode()})
        meta = self._settings.setdefault("state_meta", {})      # section -> {"hash", "t"} as this PC last knew it
        got = got if got is not None else (client.state_get() or {})
        remote = {k: v for k, v in (got.get("state") or {}).items() if not k.startswith(cloud.PREFIX)}
        local = self._state_sections()
        now = time.time()
        for name, data in local.items():
            h = data["hash"] if name == "secrets" else hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            if name not in meta:
                # first time this PC takes part: what your other PCs already shared wins over this PC's blank slate
                meta[name] = {"hash": h, "t": 0 if name in remote else now}
            elif meta[name].get("hash") != h:
                meta[name] = {"hash": h, "t": now}             # changed here since last time
        # a PC you allowed in the sheet gets the sealing key from one of your other PCs, wrapped for it alone
        if (not self._vault.get("sync") or self._settings.get("take_key")) and got.get("wrapped") and self._vault.get("device"):
            try:
                self._vault.set("sync", {"key": base64.b64encode(pair.unwrap(got["wrapped"], self._vault.get("device"))).decode()})
                self._settings.pop("take_key", None)
                local = self._state_sections()
                meta.pop("secrets", None)
            except Exception:
                pass
        if self._vault.get("sync"):
            for want in got.get("keys_wanted") or []:
                try:
                    client.device_wrap(want["id"], pair.wrap(base64.b64decode(self._vault.get("sync")["key"]), want["pub"]))
                except Exception:
                    continue
        push, changed = {}, False
        for name in set(local) | set(remote):
            mine, theirs = meta.get(name), remote.get(name)
            if theirs and (not mine or theirs.get("t", 0) > mine.get("t", 0)):
                try:
                    self._apply_section(name, theirs.get("data"))
                    applied = self._state_sections().get(name)
                    h = applied["hash"] if name == "secrets" else hashlib.sha256(json.dumps(applied, sort_keys=True).encode()).hexdigest()
                    meta[name] = {"hash": h, "t": theirs.get("t", 0)}
                    changed = True
                except Exception:
                    continue
            elif mine and name in local and (not theirs or mine.get("t", 0) > theirs.get("t", 0)):
                push[name] = {"t": mine["t"], "data": local[name]}
        if "files" in push:
            try:
                self._files_push(client, local["files"], (remote.get("files") or {}).get("data") or {})
            except Exception:
                push.pop("files")
        if push:
            client.state_put(push)
        self._write_settings()
        return changed

    def _quit(self):
        saver.flush()   # os._exit skips the usual on-close writes
        # whatever happens to the window, this process ends: a Masterlog that lingers keeps its .exe open, and the
        # next update then can't move it
        threading.Timer(3.0, lambda: os._exit(0)).start()
        try:
            self._cards.shutdown()
        except Exception:
            pass
        self._tray_stop()
        inst = getattr(self, "_instance", None)
        if inst:
            inst.release()
        try:
            if self._window:
                self._window.destroy()
        finally:
            os._exit(0)


# changes to these reach your other devices a few seconds later (settings, your covers and banners, logos, marks)
TOUCHES = ("save_settings", "set_pref", "pick_cover", "set_cover", "clear_cover", "pick_book_cover", "set_book_cover",
           "clear_book_cover", "set_logo", "remove_logo", "mark_dlc", "hide_games", "choose_ambience", "clear_ambience",
           "set_price_alert", "undo_rename")


def _touching(fn):
    @functools.wraps(fn)
    def call(self, *a, **k):
        out = fn(self, *a, **k)
        try:
            self._cloud.touch()
        except Exception:
            pass
        return out
    call.__signature__ = inspect.signature(fn)      # pywebview reads the arguments from here
    return call


for _n in TOUCHES:
    setattr(Api, _n, _touching(getattr(Api, _n)))


def _qr(text):
    """A QR code as an SVG data link (segno: small, pure Python)."""
    import segno
    # svg_data_uri keeps the xmlns attribute an <img> needs (svg_inline leaves it out, so 2.1 showed a broken image)
    return segno.make(text, error="m").svg_data_uri(scale=5, dark="#0b1020", light="#ffffff", border=2)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def selftest():
    """CI check for the built app: the GUI toolkit and every module it needs are inside the bundle."""
    if platforms.LINUX:
        os.environ.setdefault("QT_API", "pyqt6")
    import webview  # noqa: F401
    if platforms.LINUX:
        from webview.platforms import qt  # noqa: F401  (Qt WebEngine)
    if platforms.WINDOWS:
        import tray
        import pystray  # noqa: F401  (the tray icon, with its Windows backend)
        from pystray import _win32  # noqa: F401
        if not tray.available() or not os.path.exists(resource("icon.png")):
            print("selftest: the tray icon isn't in the bundle")
            return 1
    for f in ("waves.json", "top100.txt"):
        if not os.path.exists(resource(f)):
            print(f"selftest: {f} isn't in the bundle")
            return 1
    print("selftest ok", VERSION, sys.platform)
    return 0


def smoketest():
    """CI check: open the real window with the real page, wait for the page to talk to Python, then quit."""
    if platforms.LINUX:
        os.environ.setdefault("QT_API", "pyqt6")
    import webview
    result = {"ok": False}

    class Probe:
        def hello(self):
            result["ok"] = True
            threading.Timer(0.5, lambda: os._exit(0)).start()
            return True

    win = webview.create_window("Masterlog smoke test", resource(os.path.join("ui", "index.html")), js_api=Probe(), width=1024, height=700)

    def watch():
        end = time.time() + 90
        while time.time() < end:
            time.sleep(1)
            try:
                win.evaluate_js("window.pywebview && window.pywebview.api && window.pywebview.api.hello && window.pywebview.api.hello(); 1")
            except Exception:
                pass
        print("smoketest: the page never reached Python")
        os._exit(1)
    webview.start(watch, gui="edgechromium" if platforms.WINDOWS else "qt" if platforms.LINUX else None, http_server=True)
    os._exit(0 if result["ok"] else 1)


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--smoketest" in sys.argv:
        smoketest()
    import tray
    # one Masterlog at a time, settled before anything else starts: opening it again brings the running one to the
    # front. After an update (--takeover) the old copy has already let go, so this one simply takes over.
    inst = tray.Instance(data_dir())
    if not inst.claim():
        sys.exit(0)
    inst.serve()
    platforms.BEFORE_RELAUNCH[:] = [inst.release]
    try:
        tray.keep_startup_current()          # Start with Windows names this Masterlog.exe, not a moved or older one
    except Exception:
        pass
    api = Api()
    threading.Thread(target=lambda: (time.sleep(20), updater.clean_leftovers()), daemon=True).start()
    api._instance = inst
    # started with Windows: no window and no intro, just the tray icon until you open it (unless you already asked)
    api._start_hidden = "--tray" in sys.argv and tray.available() and not inst.wanted
    # let the startup sound and ambience play without waiting for a click; scroll smoothly on the graphics card
    flags = ["--autoplay-policy=no-user-gesture-required",
             "--disable-smooth-scrolling" if api._settings.get("smooth_scroll") is False else "--enable-smooth-scrolling"]
    import startguard
    guard = api._guard = startguard.Guard(api._dir)
    if guard.safe_drawing():
        flags.append("--disable-gpu")     # two starts in a row never drew the page: leave the graphics card out of it
    # set, not kept: a copy started by the last one (after an update) must not inherit its safe start without the graphics card
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(flags)
    if platforms.LINUX:
        # Qt WebEngine (Chromium) draws the page; the controller is read straight from the system (linuxpad)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(flags + ["--enable-gpu-rasterization", "--ignore-gpu-blocklist"])
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")   # Gaming Mode runs X apps through XWayland
        os.environ.setdefault("QT_API", "pyqt6")
    import webview  # imported here so the rest can be tested without a GUI
    ui_url = getattr(api, "_ui_url", None)
    # on the Steam Deck's Gaming Mode the app fills the screen, like a game
    full = bool(api._settings.get("big_picture")) or platforms.game_mode()
    # zoomable: without it the window adds a wheel listener of its own, which takes every scroll off the
    # graphics card and onto the page's main thread, and scrolling stutters whenever the page is busy
    kw = dict(width=1480, height=920, min_size=(1024, 640) if platforms.LINUX else (1100, 700), background_color="#0A1430",
              fullscreen=full, zoomable=True)
    try:
        # always opens maximized (the Steam Deck's Gaming Mode and Big Picture fill the screen instead)
        api._window = webview.create_window("Masterlog", ui_url or resource(os.path.join("ui", "index.html")), js_api=api,
                                            maximized=not full and not api._start_hidden, hidden=api._start_hidden, **kw)
    except TypeError:   # an older pywebview without 'maximized'
        api._window = webview.create_window("Masterlog", ui_url or resource(os.path.join("ui", "index.html")), js_api=api, hidden=api._start_hidden, **kw)
    api._fullscreen = full
    inst.on_show = api._show_window
    if api._start_hidden and inst.wanted:   # you opened Masterlog while this one was still making its window
        threading.Thread(target=api._show_window, daemon=True).start()
    api._window.events.closed += lambda *a: (api._cards.shutdown(), api._tray_stop(), inst.release())
    api._window.events.closing += api._on_closing
    if api._start_hidden or api._settings.get("close_to_tray"):
        api._tray_start()
    # minimized or hidden in the tray: the page rests (see setBackground in the page)
    for ev, on in (("minimized", True), ("restored", False), ("maximized", False), ("shown", False)):
        e = getattr(api._window.events, ev, None)
        if e is not None:
            e += (lambda on: lambda *a: api._page_background(on))(on)
    if platforms.WINDOWS:
        api._window.events.shown += api._setup_chrome
    # served over http://127.0.0.1 rather than file://, so embedded YouTube trailers know where they're playing
    # windows remember sign-ins (Steam Family, Reddit) between runs, in a profile inside the app's own data folder
    if not api._start_hidden:
        threading.Thread(target=_watch_start, args=(api, guard), daemon=True).start()
    webview.start(gui="edgechromium" if platforms.WINDOWS else "qt" if platforms.LINUX else None, http_server=not ui_url,
                  private_mode=False, storage_path=guard.profile())


def _watch_start(api, guard):
    """A window that stays blank (its page never loads) restarts itself one step safer (startguard.py)."""
    import startguard
    end = time.time() + startguard.WAIT
    while time.time() < end:
        if guard.ready:
            threading.Thread(target=_tidy_profiles, args=(api._dir, guard.profile()), daemon=True).start()
            return
        time.sleep(0.5)
    if guard.ready:
        return
    try:
        import diag
        diag.note("startup", f"The window didn't load its page within {startguard.WAIT} s (try {int(guard.state.get('fails') or 0) + 1}).")
    except Exception:
        pass
    if guard.failed() and platforms.relaunch():
        api._quit()


def _tidy_profiles(data_dir, keep):
    """Web profiles set aside after a blank start are deleted once a start works."""
    import shutil
    time.sleep(60)
    for n in os.listdir(data_dir):
        p = os.path.join(data_dir, n)
        if n.startswith("webview-") and n.endswith("-old") and p != keep and os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)


if __name__ == "__main__":
    main()
