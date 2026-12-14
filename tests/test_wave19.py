"""2.5 "Clean Save", the fixes that came out of Luka's diagnostics report (2026-12-14): YouTube keeps working when
Google refuses the key, a failure nothing asked again isn't an outage, the report says which pywebview it runs on,
and an expired PlayStation sign-in stops being retried."""
import os
import sys
import time
import urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "..", "app"))
import accounts  # noqa: E402
import diag  # noqa: E402
import health  # noqa: E402
import youtube  # noqa: E402


def refused(url, code):
    return urllib.error.HTTPError(url, code, "nope", None, None)


# ---------- YouTube: a key Google refuses doesn't stop the videos ----------

def test_youtube_reads_the_page_when_google_refuses_the_key(monkeypatch):
    calls = {"api": 0, "page": 0}

    def api(q, key, limit=10):
        calls["api"] += 1
        raise refused("https://www.googleapis.com/youtube/v3/search", 429)

    def page(q, limit=10):
        calls["page"] += 1
        return [{"id": "abc123", "title": "Hades Gameplay Trailer", "channel": "Supergiant Games", "verified": True, "seconds": 120, "published": ""}]
    monkeypatch.setattr(youtube, "search_api", api)
    monkeypatch.setattr(youtube, "search_page", page)
    monkeypatch.setattr(youtube, "_api_rest_until", 0.0)
    assert [v["youtube"] for v in youtube.videos("Hades", api_key="KEY", limit=4)] == ["abc123"]
    assert calls["api"] == 1   # refused once: the key rests instead of being asked again for every search
    youtube.trailers("Hades", ["Gameplay Trailer"], api_key="KEY")
    assert calls["api"] == 1 and calls["page"] >= 3
    # hours later the key gets another chance
    monkeypatch.setattr(youtube, "_api_rest_until", time.time() - 1)
    youtube.videos("Hades", api_key="KEY", limit=4)
    assert calls["api"] == 2


def test_youtube_uses_the_key_while_google_takes_it(monkeypatch):
    monkeypatch.setattr(youtube, "_api_rest_until", 0.0)
    monkeypatch.setattr(youtube, "search_api", lambda q, key, limit=10: [{"id": "k1", "title": "Hades Official Trailer", "channel": "x", "verified": False, "seconds": None, "published": ""}])
    monkeypatch.setattr(youtube, "search_page", lambda q, limit=10: (_ for _ in ()).throw(AssertionError("the page isn't needed")))
    assert [v["youtube"] for v in youtube.videos("Hades", api_key="KEY", limit=4)] == ["k1"]


# ---------- Source status: old news isn't an outage ----------

def test_a_failure_nothing_asked_again_is_old_news(tmp_path):
    h = health.Health(str(tmp_path))
    h.record("https://rmg.app/", False, "the site turned the app away (403)")
    h.record("https://www.cheapshark.com/api", False, "the site turned the app away (403)")
    week = time.time() - 6 * 86400
    h.data["rmg.app"].update(fail_t=week, fail_since=week)   # an icon fetch six days ago, nothing since
    h.data["cheapshark"].update(fail_since=time.time() - 3 * 86400)   # failing for days and still being asked
    r = h.report()
    by = {s["name"]: s for s in r["sources"]}
    assert by["rmg.app"]["status"] == "stale" and by["rmg.app"]["err"]
    assert by["CheapShark"]["status"] == "failing"
    assert r["alert"]   # CheapShark still counts
    del h.data["cheapshark"]
    assert not h.report()["alert"]   # the old one alone doesn't light up Settings


def test_diagnostics_mark_old_failures_and_name_pywebview(tmp_path):
    diag.install(str(tmp_path))
    week = time.time() - 6 * 86400
    sources = {"sources": [{"name": "rmg.app", "status": "stale", "fail_t": week, "since": week, "err": "the site turned the app away (403)"},
                           {"name": "YouTube", "status": "failing", "since": week, "fail_t": time.time(), "err": "too many requests for now (429)"}]}
    r = diag.report("2.5.0", {}, {}, sources, {})
    assert "OLD rmg.app, failed 6d ago and not tried since" in r
    assert "BAD YouTube for 6d" in r
    assert "pywebview ?" not in r


# ---------- PlayStation: a sign-in Sony turned down isn't retried every half hour ----------

class Vault(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_expired_playstation_sign_in_stops_asking_sony(monkeypatch):
    calls = []

    def refresh(tok):
        calls.append(tok)
        raise refused("https://ca.account.sony.com/api/authz/v3/oauth/token", 400)
    monkeypatch.setattr(accounts.PSN, "refresh", staticmethod(refresh))
    a = accounts.Accounts.__new__(accounts.Accounts)
    a.vault = Vault(psn={"access": "old", "access_until": 0, "refresh": "dead-token"})
    for _ in range(3):
        try:
            a._psn_access()
        except PermissionError as e:
            assert "Link it again" in str(e)
    assert calls == ["dead-token"]   # asked once; after Sony's no, it waits for a fresh code
    assert a.vault["psn"].get("access") == "old" and "refresh" not in a.vault["psn"]


def test_a_network_hiccup_keeps_the_playstation_sign_in(monkeypatch):
    monkeypatch.setattr(accounts.PSN, "refresh", staticmethod(lambda tok: (_ for _ in ()).throw(urllib.error.URLError("offline"))))
    a = accounts.Accounts.__new__(accounts.Accounts)
    a.vault = Vault(psn={"access": "old", "access_until": 0, "refresh": "good-token"})
    try:
        a._psn_access()
    except PermissionError:
        pass
    assert a.vault["psn"]["refresh"] == "good-token"


def test_diagnostics_lists_what_you_use():
    """2.5: the window sends one line of tab and feature names with counts (Settings → About), and it's printed once."""
    import diag
    use = "since 2026-12-15 (3 d): Library 12, Home 9; never: Friends, Walk the shelves"
    out = diag.report("2.5.0", {}, {}, {}, {"view": "home", "use": use})
    assert f"Use on this PC: {use}" in out
    window = next(line for line in out.splitlines() if line.startswith("Window:"))
    assert "Library 12" not in window
    assert "Use on this PC" not in diag.report("2.5.0", {}, {}, {}, {"view": "home", "use": ""})
