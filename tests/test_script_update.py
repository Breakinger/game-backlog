"""The sheet's connection script updating itself: a failed update (Google hasn't allowed it yet) must not
nag on every start. It's kept quietly, retried at most once a day, and shown only in Settings."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import main

DENIED = ("UrlFetchApp.fetch-თან დასარეკად ნებართვა არ გაქვთ. საჭირო ნებართვები: "
          "https://www.googleapis.com/auth/script.external_request")


class Client:
    def __init__(self, fail=True):
        self.fail, self.calls = fail, 0

    def self_update(self, code, version):
        self.calls += 1
        if self.fail:
            raise RuntimeError(DENIED)
        return {"ok": True}


class Now:                      # runs the background update straight away
    def __init__(self, target, daemon=None):
        self.target = target

    def start(self):
        self.target()


def start(tmp_path, monkeypatch):
    """One start of Masterlog, reading the settings the last start left."""
    monkeypatch.setattr(main.threading, "Thread", Now)
    api = main.Api.__new__(main.Api)
    api._settings_path = str(tmp_path / "settings.json")
    api._settings = dict(main.DEFAULTS)
    if os.path.exists(api._settings_path):
        with open(api._settings_path, encoding="utf-8") as f:
            api._settings.update(json.load(f))
    return api


def bundled():
    return main.Api._script_bundled(None)[0]


def test_a_refused_update_never_nags(tmp_path, monkeypatch):
    have = bundled() - 1
    c = Client()
    for _ in range(3):                                   # three starts in a row
        api = start(tmp_path, monkeypatch)
        api._maybe_update_script(c, have)
        assert getattr(api, "_script_note", None) is None   # no error for the page to show
    assert c.calls == 1                                  # tried once, not on every start
    st = start(tmp_path, monkeypatch)
    st._script_current = have
    s = st._script_status()
    assert s["current"] == have and s["bundled"] == bundled()
    assert "hasn't allowed" in s["problem"]


def test_retried_quietly_a_day_later(tmp_path, monkeypatch):
    have = bundled() - 1
    c = Client()
    start(tmp_path, monkeypatch)._maybe_update_script(c, have)
    api = start(tmp_path, monkeypatch)
    api._settings["script_update"]["at"] = time.time() - 25 * 3600
    c.fail = False
    api._maybe_update_script(c, have)
    assert c.calls == 2
    assert api._script_note == {"ok": True, "version": bundled()}
    assert "script_update" not in start(tmp_path, monkeypatch)._settings


def test_caught_up_clears_the_note(tmp_path, monkeypatch):
    c = Client()
    start(tmp_path, monkeypatch)._maybe_update_script(c, bundled() - 1)
    api = start(tmp_path, monkeypatch)
    api._maybe_update_script(c, bundled())               # the script was updated by hand
    assert "script_update" not in api._settings and api._script_status() is None


def test_try_again_from_settings(tmp_path, monkeypatch):
    have = bundled() - 1
    c = Client()
    api = start(tmp_path, monkeypatch)
    api._maybe_update_script(c, have)
    api._script = lambda: c
    api._script_current = have
    r = api.retry_script_update()
    assert c.calls == 2 and "hasn't allowed" in r["error"]
    c.fail = False
    assert api.retry_script_update() == {"ok": True, "version": bundled()}
    assert getattr(api, "_script_note", None) is None    # no second "updated" toast on the next sync
