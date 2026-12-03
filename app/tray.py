"""Masterlog in the tray (Windows): the icon by the clock, what closing the window does, starting with Windows, and
making sure only one Masterlog runs (opening it again brings the running one to the front).

- Closing the window either quits, or (your choice in Settings) hides Masterlog in the tray, where it rests: the page
  stops animating and checking, while card idling carries on.
- "Start with Windows" adds Masterlog to your own startup list (HKCU\\...\\Run, no admin rights needed), launched with
  --tray: no window, no intro, just the icon until you open it.
- A second launch finds the first through a small file in Masterlog's folder (a local port and a random token) and
  asks it to show itself, then exits."""
import json
import os
import secrets
import socket
import sys
import threading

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
        self.on_show = None
        self.sock = None

    def ask_running_to_show(self):
        """True when another Masterlog is running and has been asked to come to the front."""
        try:
            with open(self.path, encoding="utf-8") as f:
                info = json.load(f)
            with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=1.5) as s:
                s.sendall((str(info["token"]) + " show\n").encode())
                return s.recv(16).startswith(b"ok")
        except Exception:
            return False

    def wait_for_previous(self, seconds=8):
        """After an update: give the old copy a moment to close (it lets go of the lock before starting this one)."""
        import time
        end = time.time() + seconds
        while time.time() < end and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    port = int(json.load(f)["port"])
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            except Exception:
                return          # nothing answers: the old copy is gone
            time.sleep(0.25)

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
                    if line == token + " show":
                        conn.sendall(b"ok")
                        if self.on_show:
                            self.on_show()
                except Exception:
                    pass
                finally:
                    conn.close()
        threading.Thread(target=loop, daemon=True, name="single instance").start()

    def release(self):
        try:
            if self.sock:
                self.sock.close()
            with open(self.path, encoding="utf-8") as f:
                if json.load(f).get("pid") == os.getpid():
                    os.remove(self.path)
        except Exception:
            pass


# ---------------------------------------------------------------- the icon

class Tray:
    def __init__(self, icon_path, on_open, on_quit):
        self.icon = None
        self.icon_path, self.on_open, self.on_quit = icon_path, on_open, on_quit
        self.told = False

    def start(self):
        if self.icon or not available():
            return bool(self.icon)
        import pystray
        from PIL import Image
        try:
            image = Image.open(self.icon_path)
        except Exception:
            image = Image.new("RGBA", (64, 64), (20, 70, 168, 255))
        menu = pystray.Menu(pystray.MenuItem("Open Masterlog", lambda *a: self.on_open(), default=True),
                            pystray.Menu.SEPARATOR,
                            pystray.MenuItem("Quit Masterlog", lambda *a: self.on_quit()))
        self.icon = pystray.Icon("Masterlog", image, "Masterlog", menu)
        self.icon.run_detached()
        return True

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
