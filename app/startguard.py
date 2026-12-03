"""Startup guard: a window that never draws its page gets fixed on the next try instead of staying blank.

The page tells Python it's alive with its first call (get_settings). If that doesn't happen in time, Masterlog
notes it and restarts itself one step safer each time:
  1. a fresh web profile (the old one is set aside: another process may still hold it, or it may be damaged);
  2. the same, with the graphics card left out of drawing the page (--disable-gpu);
then it stops trying. A start that loads resets the count, and the safe drawing stays off only while it's needed."""
import json
import os
import time

WAIT = 30            # seconds a page gets to say it's alive
MAX_TRIES = 2        # recoveries before giving up (so a broken PC never restarts forever)


class Guard:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.path = os.path.join(data_dir, "startup.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.state = json.load(f)
            if not isinstance(self.state, dict):
                raise ValueError
        except Exception:
            self.state = {}
        self.state.setdefault("fails", 0)
        self.state.setdefault("profile", "webview")
        self.ready = False

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.state, f)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def profile(self):
        """The web profile folder to use (it moves after a start that never drew the page)."""
        name = str(self.state.get("profile") or "webview")
        if not name.startswith("webview") or os.sep in name or "/" in name:
            name = "webview"
        return os.path.join(self.dir, name)

    def safe_drawing(self):
        return self.state.get("fails", 0) >= 2

    def loaded(self):
        """The page made its first call: this start worked."""
        if self.ready:
            return
        self.ready = True
        if self.state.get("fails"):
            self.state["fails"] = 0
            self.state["recovered"] = time.strftime("%Y-%m-%d %H:%M")
        self.state.pop("pending", None)
        self._save()

    def failed(self, now=None):
        """The page didn't load in time. Sets up the next, safer start; returns False when there's nothing left to try."""
        n = int(self.state.get("fails") or 0) + 1
        self.state["fails"] = n
        self.state["last_fail"] = time.strftime("%Y-%m-%d %H:%M")
        if n > MAX_TRIES:
            self._save()
            return False
        old = self.profile()
        new = f"webview-{int(now or time.time())}"
        try:   # set the old profile aside; if it's still held open, just start a new folder next to it
            if os.path.isdir(old):
                os.replace(old, os.path.join(self.dir, new + "-old"))
        except OSError:
            pass
        self.state["profile"] = new
        self._save()
        return True
