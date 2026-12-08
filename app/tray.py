"""Masterlog in the tray (Windows): the icon by the clock, what closing the window does, starting with Windows, and
making sure only one Masterlog runs (opening it again brings the running one to the front).

- Closing the window either quits, or (your choice in Settings) hides Masterlog in the tray, where it rests: the page
  stops animating and checking, while card idling carries on.
- "Start with Windows" adds Masterlog to your own startup list (HKCU\\...\\Run, no admin rights needed), launched with
  --tray: no window, no intro, just the icon until you open it.
- The first thing a Masterlog does is take a lock file in its data folder (instance.lock). Only one can hold it, so
  two copies started at the same moment (Start with Windows and you opening it while the PC is still waking up)
  can't both run. The one without the lock finds the running one through a small file next to it (a local port and a
  random token), asks it to show itself, then exits. If the running one is still starting, it keeps asking for a while.
- Start with Windows always points at the Masterlog.exe you last opened, so a moved or re-downloaded copy doesn't
  leave Windows starting an old one somewhere else."""
import json
import os
import secrets
import socket
import sys
import threading
import time

WINDOWS = sys.platform == "win32"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Masterlog"


def available():
    if not WINDOWS:
        return False
    try:
        import pystray  # noqa: F401
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- start with Windows

def startup_command():
    if not getattr(sys, "frozen", False):
        return None   # only the built app can start with Windows
    return f'"{sys.executable}" --tray'


def startup_enabled():
    if not WINDOWS:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            v = winreg.QueryValueEx(k, RUN_NAME)[0]
        return bool(v) and "masterlog" in v.lower()
    except OSError:
        return False


def keep_startup_current():
    """Start with Windows is on but names another Masterlog.exe (moved, re-downloaded, or an old copy): point it here."""
    cmd = startup_command()
    if not (WINDOWS and cmd and startup_enabled()):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if winreg.QueryValueEx(k, RUN_NAME)[0] == cmd:
                return False
    except OSError:
        return False
    return set_startup(True) is None


def set_startup(on):
    """Adds or removes Masterlog in your own startup list. Returns an error message or None."""
    if not WINDOWS:
        return "Starting with the computer is only on Windows."
    import winreg
    cmd = startup_command()
    if on and not cmd:
        return "Only the installed Masterlog.exe can start with Windows."
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return None
    except OSError as e:
        return f"Windows didn't allow it: {e}"


# ---------------------------------------------------------------- one Masterlog at a time

class Instance:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "instance.json")
        self.lock_path = os.path.join(data_dir, "instance.lock")
        self.wanted = False          # someone asked this one to show itself before its window was made
        self.on_show = lambda: setattr(self, "wanted", True)
        self.sock = None
        self.closed = False
        self._lock = None

    def _take_lock(self):
        """True when this Masterlog now holds the lock (Windows and Linux both let go of it when the process ends)."""
        if self._lock is not None:
            return True
        fd = None
        try:
            fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            if WINDOWS:
                import msvcrt
                os.lseek(fd, 0, 0)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            if fd is not None:
                os.close(fd)
            return False
        self._lock = fd
        return True

    def claim(self, wait=20.0):
        """True when this copy should run. Otherwise another Masterlog is running and has been asked to come to the
        front. A copy that's still starting may not answer yet, so keep asking for a while instead of opening a second."""
        end = time.time() + wait
        while True:
            if self._take_lock():
                return True
            if self.ask_running_to_show():
                return False
            if time.time() > end:
                return True      # it holds the lock but never answers: don't leave you without a Masterlog
            time.sleep(0.25)

    def ask_running_to_show(self):
        """True when another Masterlog is running and has been asked to come to the front."""
        try:
            with open(self.path, encoding="utf-8") as f:
                info = json.load(f)
            with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=1.5) as s:
                s.settimeout(5)      # a copy that's busy starting can take a moment to answer
                s.sendall((str(info["token"]) + " show\n").encode())
                return s.recv(16).startswith(b"ok")
        except Exception:
            return False

    def serve(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        token = secrets.token_hex(16)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"port": self.sock.getsockname()[1], "token": token, "pid": os.getpid()}, f)
        os.replace(tmp, self.path)

        def loop():
            while True:
                try:
                    conn, _ = self.sock.accept()
                except OSError:
                    return
                try:
                    conn.settimeout(2)
                    line = conn.recv(128).decode("utf-8", "replace").strip()
                    if line == token + " show" and not self.closed:     # a closing copy doesn't answer
                        conn.sendall(b"ok")
                        if self.on_show:
                            self.on_show()
                except Exception:
                    pass
                finally:
                    conn.close()
        threading.Thread(target=loop, daemon=True, name="single instance").start()

    def release(self):
        self.closed = True
        try:
            if self.sock:
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)   # wakes the waiting accept (closing alone doesn't on Linux)
                except OSError:
                    pass
                self.sock.close()
            with open(self.path, encoding="utf-8") as f:
                if json.load(f).get("pid") == os.getpid():
                    os.remove(self.path)
        except Exception:
            pass
        fd, self._lock = self._lock, None
        if fd is not None:
            try:
                if WINDOWS:
                    import msvcrt
                    os.lseek(fd, 0, 0)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                os.close(fd)
            except OSError:
                pass


# ---------------------------------------------------------------- the icon

def now_text(now, last=None, t=None):
    """The Now playing line: "Shadow of the Colossus · 42 min in PCSX2", or the last session for an hour after it."""
    import time
    t = t or time.time()
    if now and now.get("game"):
        mins = max(0, int((t - (now.get("since") or t)) // 60))
        took = f"{mins // 60} h {mins % 60:02d} min" if mins >= 60 else f"{mins} min"
        return f"{now['game']} · {took}" + (f" in {now['via']}" if now.get("via") and now["via"] != "Steam" else "")
    if last and t - (last.get("t") or 0) < 3600:
        m = int(last.get("minutes") or 0)
        return f"Last played {last['game']} · {m // 60} h {m % 60:02d} min" if m >= 60 else f"Last played {last['game']} · {m} min"
    return ""


class Tray:
    def __init__(self, icon_path, on_open, on_quit, now=None, on_game=None):
        self.icon = None
        self.icon_path, self.on_open, self.on_quit = icon_path, on_open, on_quit
        self.now, self.on_game = now, on_game      # () -> {"text", "game"} for the Now playing line; open a game's page
        self.told = False
        self._line = {}

    def start(self):
        if self.icon or not available():
            return bool(self.icon)
        import pystray
        from PIL import Image
        try:
            image = Image.open(self.icon_path)
        except Exception:
            image = Image.new("RGBA", (64, 64), (20, 70, 168, 255))
        menu = pystray.Menu(pystray.MenuItem(lambda item: "▶ " + (self._line.get("text") or ""), lambda *a: self.on_game and self.on_game(self._line.get("game")),
                                             visible=lambda item: bool(self._line.get("text"))),
                            pystray.MenuItem("Open Masterlog", lambda *a: self.on_open(), default=True),
                            pystray.Menu.SEPARATOR,
                            pystray.MenuItem("Quit Masterlog", lambda *a: self.on_quit()))
        self.icon = pystray.Icon("Masterlog", image, "Masterlog", menu)
        self.icon.run_detached()
        self.refresh()
        threading.Thread(target=self._tick, daemon=True, name="tray now playing").start()
        return True

    def refresh(self):
        """Now playing: the first line of the menu and the tooltip, updated every half minute."""
        if not self.icon or not self.now:
            return
        try:
            line = self.now() or {}
        except Exception:
            line = {}
        self._line = line
        try:
            self.icon.title = ("Masterlog · " + line["text"])[:127] if line.get("text") else "Masterlog"
            self.icon.update_menu()
        except Exception:
            pass

    def _tick(self):
        import time
        while self.icon:
            time.sleep(30)
            self.refresh()

    def notify(self, text, title="Masterlog"):
        """A desktop notification from the tray icon (price alerts while Masterlog is in the tray)."""
        if self.icon:
            try:
                self.icon.notify(text, title)
                return True
            except Exception:
                pass
        return False

    def tell_once(self):
        """The first time Masterlog hides itself, say where it went."""
        if self.icon and not self.told:
            self.told = True
            try:
                self.icon.notify("Masterlog is still running here. Open it from this icon, or quit it from its menu.", "Masterlog")
            except Exception:
                pass

    def stop(self):
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
