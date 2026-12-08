"""2.1: the library on each device (store.py) and keeping devices in step through Drive (cloud.py)."""
import base64
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import cloud  # noqa: E402
import snapshots  # noqa: E402
import store  # noqa: E402

RAW = {"games": (store.HEADERS["games"], [(3, ["Alan Wake", "Completed", "", "2017-05-20", "", "FALSE", "Steam", "PC", "Digital"]),
                                          (4, ["Alien: Isolation", "Library", "Low", "", "", "FALSE", "Steam"])]),
       "plays": (store.HEADERS["plays"], [(2, ["Alan Wake", "", "PS4", "", "FALSE", "FALSE", "FALSE", "TRUE", "unknown date"])]),
       "books": (store.HEADERS["books"], [(2, ["Dune", "Frank Herbert", "Dune", "1", "To read"])])}


class FakeScript:
    """Your connection script and its Drive folder, as cloud.py sees them (same rules as connect.gs)."""
    def __init__(self):
        self.files, self.state, self.url, self.key, self.offline, self.calls = {}, {}, "https://script.google.com/macros/s/x/exec", "k", False, 0

    def _net(self):
        self.calls += 1
        if self.offline:
            raise OSError("urlopen error [Errno 11001] getaddrinfo failed")

    def state_get(self):
        self._net()
        return {"state": {k: dict(v) for k, v in self.state.items()}}

    def state_put(self, sections):
        self._net()
        for k, sec in sections.items():
            if k not in self.state or sec["t"] > self.state[k]["t"]:
                self.state[k] = sec

    def file_put(self, name, data, mime):
        self._net()
        self.files[name] = data

    def file_get(self, name):
        self._net()
        if name not in self.files:
            raise RuntimeError("No such file.")         # the real client turns an {error} answer into this
        return {"data": self.files[name]}


class FakeVault(dict):
    def get(self, k, d=None):
        return super().get(k, d)


class Device:
    def __init__(self, tmp, name, script, key):
        self._vault = FakeVault(sync={"key": base64.b64encode(key).decode()})
        self.script, self.dir = script, str(tmp / name)
        os.makedirs(self.dir)
        self.store = store.Store(self.dir, name)
        self.cloud = cloud.Cloud(self, self.store, name, name)

    def _script(self):
        return self.script

    def _state_sync(self, client, got):
        return False

    def _daily_snapshot(self):
        if snapshots.due(self.dir):
            snapshots.save(self.dir, self.store.snapshot())

    def games(self):
        return {g["name"]: g for g in self.store.read()["games"]}


@pytest.fixture
def pair_of(tmp_path):
    script, key = FakeScript(), os.urandom(32)
    pc, laptop = Device(tmp_path, "pc", script, key), Device(tmp_path, "laptop", script, key)
    for d in (pc, laptop):
        if d.cloud.timer:
            d.cloud.timer.cancel()
    return script, pc, laptop


def test_import_keeps_the_sheets_formulas_working():
    import tempfile
    s = store.Store(tempfile.mkdtemp(), "pc")
    s.import_sheet(RAW, ["Alan Wake"], "Backlog", {"games": {"Platform": ["Steam", "PS4"]}})
    d = s.read()
    wake = d["games"][0]
    assert (wake["runs"], wake["beaten_on"], wake["completed"]) == (2, ["Steam", "PS4"], "2017-05-20")
    assert d["plays"][0]["run"] == 2 and d["ranking"][0]["game"] == "Alan Wake" and d["books"][0]["name"] == "Dune"
    alien = d["games"][1]
    s.update("games", alien["row"], alien["name"], {"status": "Completed"})
    assert s.read()["games"][1]["completed"] == store.today()          # finish date fills in by itself
    s.update("games", alien["row"], alien["name"], {"status": "Library"})
    assert s.read()["games"][1]["completed"] is None                   # and goes when the status moves on
    s.update("games", alien["row"], alien["name"], {"status": "Completed", "completed": "2020-01-02"}, force=["completed"])
    s.update("games", alien["row"], alien["name"], {"status": "Paused"})
    assert s.read()["games"][1]["completed"] == "2020-01-02"           # a date you picked stays
    s.add("games", {"name": "Hades", "platform": "itch.io"})
    assert "itch.io" in s.read()["games_options"]["platform"]
    with pytest.raises(store.DuplicateError):
        s.add("games", {"name": "hades"})
    with pytest.raises(ValueError):
        s.update("games", alien["row"], alien["name"], {"modded": "maybe"})


def test_a_change_on_one_device_shows_up_on_the_other(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW, ["Alan Wake"], "Backlog")
    assert pc.cloud.pending and pc.cloud.run()
    assert not pc.cloud.pending
    assert all(v.startswith("ML1") is False for v in script.files.values())        # base64 of sealed bytes
    blob = base64.b64decode(script.files[cloud.file_name("pc")])
    assert b"Alan Wake" not in blob and blob[:3] == b"ML1"                           # sealed: Drive sees noise
    laptop.cloud.run()
    assert set(laptop.games()) == {"Alan Wake", "Alien: Isolation"}
    # different fields of the same game on two devices: both kept; the same field: newest wins
    a = laptop.games()["Alien: Isolation"]
    laptop.store.update("games", a["row"], a["name"], {"hours": 12})
    b = pc.games()["Alien: Isolation"]
    pc.store.update("games", b["row"], b["name"], {"priority": "High"})
    laptop.cloud.run(); pc.cloud.run(); laptop.cloud.run()
    for d in (pc, laptop):
        g = d.games()["Alien: Isolation"]
        assert (g["hours"], g["priority"]) == (12, "High")
    # custom games, runs and books travel too; a delete reaches the other device, and Undo brings it back
    pc.store.add("games", {"name": "Hades", "platform": "Steam"})
    pc.store.add("plays", {"game": "Alan Wake", "platform": "Steam", "finished": True})
    pc.store.add("books", {"name": "Dune Messiah", "author": "Frank Herbert"})
    pc.cloud.run(); laptop.cloud.run()
    d = laptop.store.read()
    assert "Hades" in laptop.games() and len(d["plays"]) == 2 and {b["name"] for b in d["books"]} == {"Dune", "Dune Messiah"}
    gone = laptop.store.delete("games", laptop.games()["Hades"]["row"], "Hades")
    laptop.cloud.run(); pc.cloud.run()
    assert "Hades" not in pc.games()
    laptop.store.restore(gone["deleted"])
    laptop.cloud.run(); pc.cloud.run()
    assert "Hades" in pc.games()


def test_offline_changes_wait_and_go_up_later(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)
    script.offline = True
    assert not pc.cloud.run()
    st = pc.cloud.status()
    assert st["state"] == "offline" and st["pending"] and st["error"] == "No internet connection."
    if pc.cloud.timer:
        pc.cloud.timer.cancel()
    assert not pc.cloud.flush(2)                       # closing now would leave changes behind: the app warns
    script.offline = False
    assert pc.cloud.flush(5)
    laptop.cloud.run()
    assert "Alan Wake" in laptop.games()


def test_pending_survives_a_restart(pair_of, tmp_path):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)
    again = store.Store(pc.dir, "pc")
    assert again.meta.get("cloud_pending")


def test_a_damaged_or_foreign_file_is_skipped(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)
    pc.cloud.run()
    script.files[cloud.file_name("pc")] = base64.b64encode(b"ML1" + os.urandom(64)).decode()
    script.state["sync:pc"]["t"] += 1
    laptop.cloud.run()
    assert laptop.games() == {}
    bad = {"rows": [{"u": "../../x", "tab": "games", "f": {"game": "x"}, "ft": {"game": [1, "a"]}},
                    {"u": "abcdef0123", "tab": "nope", "f": {}, "ft": {}},
                    {"u": "abcdef0123", "tab": "games", "f": {"game": "<img src=x onerror=alert(1)>", "bad key!": "y"},
                     "ft": {"game": [5, "z"], "bad key!": [5, "z"]}}],
           "meta": {"ranking": {"v": "not a list", "t": 9}}}
    laptop.store.merge(bad)
    rows = list(laptop.store.rows.values())
    assert len(rows) == 1 and "bad key!" not in rows[0]["f"] and laptop.store.shared("ranking") is None


def test_snapshots_restore_everywhere(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)
    pc.cloud.run(); laptop.cloud.run()
    assert snapshots.listing(pc.dir) and any(k.startswith("ml-snap-") for k in script.files)
    snap = snapshots.load(pc.dir, snapshots.listing(pc.dir)[0]["name"])
    pc.store.add("games", {"name": "Mistake"})
    a = pc.games()["Alien: Isolation"]
    pc.store.update("games", a["row"], a["name"], {"status": "Dropped"})
    pc.cloud.run(); laptop.cloud.run()
    assert "Mistake" in laptop.games()
    pc.store.restore_snapshot(snap)
    pc.cloud.run(); laptop.cloud.run()
    assert "Mistake" not in laptop.games() and laptop.games()["Alien: Isolation"]["status"] == "Library"


def test_review_pass_fixes(pair_of, tmp_path):
    script, pc, laptop = pair_of
    # nothing goes up before the library is filled (first start), not even an empty copy or snapshot
    assert pc.cloud.run() and not script.files
    pc.store.import_sheet(RAW, ["Alan Wake"], "Backlog", {"games": {"Platform": ["Steam"]}})
    # the sheet's ranking counts as oldest: a ranking changed on a 2.1 device wins over a later sheet import
    pc.cloud.run(); laptop.cloud.run()
    laptop.store.rank(["Alien: Isolation"])
    laptop.cloud.run()
    deck = Device(tmp_path, "deck", script, base64.b64decode(pc._vault["sync"]["key"]))
    deck.store.import_sheet(RAW, ["Alan Wake"], "Backlog")
    deck.cloud.run(); pc.cloud.run()
    assert pc.store.shared("ranking") == deck.store.shared("ranking") == ["Alien: Isolation"]
    # an edit made while an upload is under way still goes up
    real = script.file_put
    def slow(name, data, mime):
        real(name, data, mime)
        if name.startswith("ml-sync-pc"):
            script.file_put = real
            g = pc.games()["Alan Wake"]
            pc.store.update("games", g["row"], g["name"], {"priority": "High"})
    pc.store.update("games", 1, "Alan Wake", {"priority": "Low"})
    script.file_put = slow
    pc.cloud.run()
    assert pc.cloud.pending
    pc.cloud.run(); laptop.cloud.run()
    assert laptop.games()["Alan Wake"]["priority"] == "High"
    # a device whose sync file is gone doesn't stop everyone else's rounds
    script.state["sync:lost-phone"] = {"t": 9e12, "data": {"n": "ml-sync-lost-phone.bin", "name": "Phone"}}
    assert laptop.cloud.run() and laptop.cloud.state == "ok"
    # with no sync set up, closing never waits or warns
    pc.store.update("games", 1, "Alan Wake", {"priority": "Low"})
    pc.script = None
    assert pc.cloud.flush(1)


def test_a_joining_phone_makes_the_pc_check_in_often(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)
    assert pc.cloud.fast_until == 0
    pc.cloud.hurry(60)
    assert pc.cloud.wake.is_set() and pc.cloud.fast_until > __import__("time").time() + 50
    assert cloud.FAST <= 15


def test_add_your_phone_asks_the_script_whether_codes_are_on():
    """2.3.1: the daily note of what the script can do said codes were off after Luka turned them on."""
    import types
    import main
    seen = {}
    stub = types.SimpleNamespace(
        _settings={"script_info": {"v": 11, "totp": False, "t": 9e12}},
        _need_script=lambda: types.SimpleNamespace(url="https://script.google.com/macros/s/x/exec", key="k"),
        _call=lambda body, client=None: seen.setdefault("asked", body) and {"totp": True},
        _cloud=types.SimpleNamespace(hurry=lambda *a: seen.setdefault("hurry", True)))
    out = main.Api.phone_link(stub)
    assert out.get("ok") and out["qr"].startswith("data:image/svg+xml") and seen["asked"]["action"] == "devices" and seen["hurry"]
    stub._call = lambda body, client=None: {"totp": False}
    assert "authenticator codes" in main.Api.phone_link(stub)["error"]


def test_use_this_devices_library_everywhere(pair_of, tmp_path):
    """Laptop connected first with its own copy; Luka picks the PC's library for every device (one time)."""
    script, pc, laptop = pair_of
    laptop.store.import_sheet(RAW)
    laptop.store.add("games", {"name": "Only on the laptop"})
    a = laptop.games()["Alien: Isolation"]
    laptop.store.update("games", a["row"], a["name"], {"status": "Dropped", "hours": 99})
    laptop.cloud.run()
    pc.store.import_sheet(RAW)
    pc.store.add("games", {"name": "Hades"})
    pc.store.delete("games", pc.games()["Alan Wake"]["row"], "Alan Wake")
    deck = Device(tmp_path, "deck", script, base64.b64decode(pc._vault["sync"]["key"]))
    deck.cloud.run()                                   # the deck took the laptop's copy before the choice
    out = pc.store.take_over()
    assert out == {"ok": True, "rows": 4}             # Alien, Hades, the Alan Wake replay, Dune
    pc.cloud.run()
    assert set(pc.games()) == {"Alien: Isolation", "Hades"}      # the laptop's older copy is ignored on the PC
    laptop.cloud.run()
    assert set(laptop.games()) == {"Alien: Isolation", "Hades"}  # swapped: its own extra game and edits are gone
    assert laptop.games()["Alien: Isolation"]["status"] == "Library"
    assert any(x["name"].startswith("before-swap-") for x in snapshots.listing(laptop.dir))     # what it had is kept
    # the deck still sends its pre-choice copy: nobody takes it; then it swaps too
    deck.store.add("games", {"name": "Deck leftovers"})
    assert deck.cloud.pending and deck.cloud.run(push_only=True)
    pc.cloud.run(); laptop.cloud.run()
    assert "Deck leftovers" not in pc.games() and "Deck leftovers" not in laptop.games()
    deck.cloud.seen = {}
    deck.cloud.run()
    assert set(deck.games()) == {"Alien: Isolation", "Hades"}
    # from now on edits flow both ways as usual
    h = laptop.games()["Hades"]
    laptop.store.update("games", h["row"], h["name"], {"priority": "High"})
    laptop.cloud.run(); pc.cloud.run(); deck.cloud.run()
    assert pc.games()["Hades"]["priority"] == "High" and deck.games()["Hades"]["priority"] == "High"
    for d in (pc, laptop, deck):
        if d.cloud.timer:
            d.cloud.timer.cancel()


def test_a_script_without_drive_permission_says_how_to_fix_it(pair_of):
    script, pc, laptop = pair_of
    pc.store.import_sheet(RAW)

    def refused(*a):
        raise RuntimeError("DriveApp.getFoldersByName-თან დასარეკად ნებართვა არ გაქვთ. (https://www.googleapis.com/auth/drive.readonly || https://www.googleapis.com/auth/drive)")
    script.file_put = refused
    assert not pc.cloud.run()
    if pc.cloud.timer:
        pc.cloud.timer.cancel()
    st = pc.cloud.status()
    assert st["fix"] == "drive" and "doGet" in st["error"] and "DriveApp" not in st["error"]
    del script.file_put
    assert pc.cloud.run() and pc.cloud.status()["fix"] == ""
