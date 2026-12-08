"""Keeps your devices in step through your own Google Drive, without you doing anything (2.1).

How it works: each device writes its whole library (store.py) as one sealed file in the private "Masterlog (app
files)" folder of your Drive, through your connection script, and notes the file's time in the script. Every
other device reads the files that changed since it last looked and merges them in, field by field, newest edit
wins. A device only ever writes its own file, so two devices saving at once can't overwrite each other.

The file is encrypted on the device (AES-GCM, with the key your devices already share for account keys), so
Google, the script and anyone who gets hold of the file see only noise.

When: a few seconds after each change, when Masterlog opens or comes back to the front, every couple of minutes
while it's open, and once more on close, quit, tray quit or Windows shutting down. Offline, changes wait on the
device (they're saved there at once) and go up as soon as Google answers again.
"""
import base64
import gzip
import json
import os
import re
import threading
import time

import snapshots

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

LABEL = b"masterlog library v1"
PREFIX = "sync:"
# Google's answer when the script was never allowed to use your Drive (it comes in your Google language)
DRIVE_FIX = ("Your connection script isn't allowed to use your Google Drive yet, and your library syncs through it. "
             "One time, about a minute: open the script, pick doGet at the top, click Run, then Review permissions → "
             "your account → Advanced → Go to the script → Allow.")


def no_drive(msg):
    return bool(re.search(r"DriveApp\.|auth/drive", msg or ""))


SNAPS = PREFIX + "~snaps"
DEBOUNCE = 3.0
FAST = 10                  # seconds between check-ins while a phone is joining
POLL = 120
BACKOFF = (10, 30, 60, 120, 300)
MAX_FILE = 40 * 1024 * 1024


def seal(key: bytes, obj) -> bytes:
    nonce = os.urandom(12)
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
    return b"ML1" + nonce + AESGCM(key).encrypt(nonce, raw, LABEL)


def unseal(key: bytes, blob: bytes):
    if blob[:3] != b"ML1" or len(blob) > MAX_FILE:
        raise ValueError("Not a Masterlog sync file.")
    raw = AESGCM(key).decrypt(blob[3:15], blob[15:], LABEL)
    out = json.loads(gzip.decompress(raw)[:200 * 1024 * 1024].decode("utf-8"))
    if not isinstance(out, dict):
        raise ValueError("Not a Masterlog sync file.")
    return out


def file_name(device):
    return "ml-sync-" + "".join(c for c in device if c.isalnum())[:32] + ".bin"


class Cloud:
    """api: the app's Api (gives the script client, the store, the sealing key and the shared-settings sync)."""

    def __init__(self, api, store, device, name=""):
        self.api, self.store, self.device, self.name = api, store, device, name
        self.lock = threading.Lock()          # one sync at a time
        self.timer = None
        self.state = "idle"
        self.error = ""
        self.last_ok = 0
        self.last_took = 0
        self.fails = 0
        self.seen = dict(store.meta.get("cloud_seen") or {})       # other device -> time of its file we merged
        self.devices = {}                                          # what the script says each device last sent
        self.others = []                                           # other devices that already sync their library
        self.stopped = False
        self.fast_until = 0                                        # until then, check in every FAST seconds
        self.edits = 0                                             # changes made since this run started
        self.fix = ""                                              # "drive": the script may not use your Drive yet
        self.wake = threading.Event()
        store.on_change = self.touch

    # ---------- what changed here ----------
    @property
    def pending(self):
        return bool(self.store.meta.get("cloud_pending"))

    def touch(self):
        """A change on this device: it's already saved here; send it up in a few seconds."""
        self.edits += 1           # an upload already under way doesn't carry this one
        if not self.store.meta.get("cloud_pending"):
            self.store.set_meta("cloud_pending", int(time.time()), local=True)
        self.soon(DEBOUNCE)

    def soon(self, delay=0.5):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(delay, self.run)
        self.timer.daemon = True
        self.timer.start()

    # ---------- one round: take in what's new, send what's changed ----------
    def key(self):
        k = (self.api._vault.get("sync") or {}).get("key")
        return base64.b64decode(k) if k else None

    def run(self, push_only=False):
        if not self.lock.acquire(timeout=30):
            return False
        t0 = time.time()
        try:
            client = self.api._script()
            if not client:
                self.state = "off"
                return False
            self.state = "busy"
            got = client.state_get() or {}
            self.others = [k[len(PREFIX):] for k in (got.get("state") or {}) if k.startswith(PREFIX) and k[len(PREFIX):] not in (self.device,) and not k[len(PREFIX):].startswith("~")]
            try:
                if self.api._state_sync(client, got):      # settings, covers, banners, logos, sealed keys
                    self.api._state_changed = True
            except Exception:
                pass
            key = self.key()
            if key and not push_only:
                self._pull(client, got.get("state") or {}, key)
            if not key:
                self.state = "nokey"      # a device you allowed waits for one of your others to send the key
                self.error = ("Waiting for one of your other devices to send the encryption key. Open Masterlog there." if self.others else
                              "None of your other devices has sent your library yet, so none can send the key. If your first device is gone, use Lock out every other device in Settings → Sync & security: this PC starts fresh with a new key.")
                return False
            if not self.store.ready:      # first start: nothing to send until the library is filled
                self.state, self.error = "ok", ""
                return True
            if self.pending or not (got.get("state") or {}).get(PREFIX + self.device):
                self._push(client, key)
            if not push_only:
                self._daily(client, key, (got.get("state") or {}).get(SNAPS))
            self.state, self.error, self.fails, self.fix = "ok", "", 0, ""
            self.last_ok, self.last_took = time.time(), round(time.time() - t0, 1)
            return True
        except Exception as e:
            self.fails += 1
            msg = str(e) or e.__class__.__name__
            offline = isinstance(e, OSError) or "urlopen" in msg.lower() or "timed out" in msg.lower()
            self.state = "offline" if offline else "error"
            self.error = "No internet connection." if offline else msg
            if getattr(e, "code", None) == "auth":
                self.error = "This device was disconnected. Connect it again in Settings → Sync."
            elif no_drive(msg):
                self.error, self.fix = DRIVE_FIX, "drive"
            if self.pending and not self.stopped:
                self.soon(BACKOFF[min(self.fails - 1, len(BACKOFF) - 1)])
            return False
        finally:
            self.lock.release()

    def _pull(self, client, remote, key):
        self.devices = {}
        merged = 0
        for name, sec in remote.items():
            if not name.startswith(PREFIX) or not isinstance(sec, dict):
                continue
            dev = name[len(PREFIX):]
            if dev.startswith("~"):
                continue
            info = sec.get("data") if isinstance(sec.get("data"), dict) else {}
            self.devices[dev] = {"name": str(info.get("name", ""))[:60], "t": sec.get("t", 0), "kind": str(info.get("kind", ""))[:10]}
            if dev == self.device or sec.get("t", 0) <= self.seen.get(dev, 0):
                continue
            fname = info.get("n")
            if not isinstance(fname, str) or not fname.startswith("ml-sync-"):
                continue
            try:
                data = (client.file_get(fname) or {}).get("data")
                snap = unseal(key, base64.b64decode(data)) if data else None
            except Exception:
                continue        # missing, sealed with a key this device doesn't have (yet), or damaged: skip it
            if not snap:
                continue
            merged += self.store.merge(snap)
            self.seen[dev] = sec.get("t", 0)
        self.store.set_meta("cloud_seen", self.seen, local=True)
        return merged

    def _push(self, client, key):
        with self.store.lock:
            stamp = self.edits
            snap = self.store.snapshot()
        # always later than this device's last upload, so others never skip it as already seen (two uploads in one millisecond)
        t = max(int(time.time() * 1000), int(self.store.meta.get("cloud_t") or 0) + 1)
        snap.update(v=1, dev=self.device, name=self.name, t=t)
        name = file_name(self.device)
        client.file_put(name, base64.b64encode(seal(key, snap)).decode(), "application/octet-stream")
        client.state_put({PREFIX + self.device: {"t": t, "data": {"n": name, "name": self.name, "kind": "pc"}}})
        self.store.set_meta("cloud_t", t, local=True)
        if self.edits == stamp:      # nothing new came in while it was uploading
            self.store.meta.pop("cloud_pending", None)
            self.store.db.execute("DELETE FROM meta WHERE k='cloud_pending'")

    def _daily(self, client, key, remote):
        """Once a day: a snapshot on this device and one in your Drive (the last 30 of each)."""
        try:
            self.api._daily_snapshot()
        except Exception:
            pass
        known = dict(self.store.meta.get("drive_snaps") or {})
        theirs = (remote or {}).get("data") if isinstance(remote, dict) else None
        if isinstance(theirs, dict):
            known.update({k: v for k, v in theirs.items() if isinstance(k, str) and isinstance(v, str) and k.startswith("ml-snap-")})
        today = time.strftime("%Y-%m-%d")
        if today not in known.values():
            slot = snapshots.drive_slot()
            client.file_put(slot, base64.b64encode(seal(key, self.store.snapshot())).decode(), "application/octet-stream")
            known[slot] = today
            client.state_put({SNAPS: {"t": int(time.time() * 1000), "data": known}})
        self.store.set_meta("drive_snaps", known, local=True)

    # ---------- the background loop ----------
    def start(self):
        def loop():
            while not self.stopped:
                busy = getattr(self.api, "_hidden", False)
                every = max(60, int(float(getattr(self.api, "_settings", {}).get("refresh_minutes") or 2) * 60))
                every *= 3 if busy else 1
                if time.time() < self.fast_until:      # a phone is joining: it waits for the key this PC sends
                    every = FAST
                self.wake.wait(every)
                self.wake.clear()
                if not self.stopped:
                    self.run()
        threading.Thread(target=loop, daemon=True).start()
        self.soon(1.5)

    def hurry(self, seconds=600):
        """Check in every few seconds for a while (a new phone waits on this PC for the encryption key)."""
        self.fast_until = time.time() + seconds
        self.wake.set()

    def nudge(self):
        """Masterlog came back to the front: look for news from your other devices now."""
        if time.time() - self.last_ok > 20:
            self.soon(0.3)

    def flush(self, timeout=10.0):
        """Before closing: send what's waiting, for at most `timeout` seconds. True when nothing is left behind."""
        if not self.pending or not self.api._script():       # nothing waiting, or no sync set up: nothing to send
            return True
        if self.timer:
            self.timer.cancel()
        done = threading.Event()
        result = {}

        def go():
            result["ok"] = self.run(push_only=True)
            done.set()
        threading.Thread(target=go, daemon=True).start()
        done.wait(timeout)
        if self.state == "nokey":       # kept here; goes up once another device sends the key, nothing to do at close
            return True
        return bool(result.get("ok")) and not self.pending

    def status(self):
        return {"state": self.state, "error": self.error, "fix": self.fix, "pending": self.pending, "since": self.store.meta.get("cloud_pending") or 0,
                "last_ok": self.last_ok, "took": self.last_took, "version": self.store.version,
                "devices": [{"id": k, **v} for k, v in self.devices.items()]}

    def stop(self):
        self.stopped = True
        self.wake.set()
        if self.timer:
            self.timer.cancel()
