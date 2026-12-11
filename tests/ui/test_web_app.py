"""2.1 phone version (web/): joins with an authenticator code, gets the encryption key wrapped by a PC, reads the
PC's sealed library, and an edit on the phone reaches the PC. Real crypto on both sides (Python and the browser);
only Google's script is stood in for."""
import base64
import functools
import http.server
import json
import os
import pathlib
import sys
import threading

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tests"))
import cloud  # noqa: E402
import pair  # noqa: E402
import store  # noqa: E402
from test_cloud import RAW, Device, FakeScript  # noqa: E402

LINK = "https://script.google.com/macros/s/AKfycbTESTtestTESTtestTEST123/exec"


class Script(FakeScript):
    """Adds what the phone uses: pairing with a code, keys per device, the sealing key wrapped for the phone."""
    def __init__(self):
        super().__init__()
        self.devices, self.wrapped = {"main": "pc-key"}, {}

    def answer(self, body):
        a = body.get("action")
        if a == "pair":
            if body.get("code") != "123456":
                return {"error": "That code isn't right.", "code": "bad_code"}
            self.devices["phone"] = "phone-key-" + "x" * 40
            self.phone_pub = body["pub"]
            return {"key": self.devices["phone"], "device": "phone"}
        who = next((d for d, k in self.devices.items() if k == body.get("key")), None)
        if not who:
            return {"error": "not connected", "code": "auth"}
        if a == "state_get":
            return {**self.state_get(), "wrapped": self.wrapped.get(who, "")}
        if a == "state_put":
            self.state_put(body["sections"]); return {"ok": True}
        if a == "file_put":
            self.file_put(body["name"], body["data"], body.get("mime")); return {"ok": True}
        if a == "file_get":
            return self.file_get(body["name"])
        return {"error": "Unknown action: " + str(a)}


@pytest.fixture
def served():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "web"))
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def test_phone_joins_reads_and_edits(served, tmp_path):
    script, key = Script(), os.urandom(32)
    pc = Device(tmp_path, "pc", script, key)
    if pc.cloud.timer:
        pc.cloud.timer.cancel()
    pc.store.import_sheet(RAW, ["Alan Wake"], "Backlog", {"games": {"Status": ["Library", "Playing", "Completed", "Wishlist"]}})
    pc.cloud.run()
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 390, "height": 844})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "Content Security Policy" in m.text and errors.append(m.text))
        pg.route("https://script.google.com/**", lambda route: route.fulfill(
            status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
            body=json.dumps(script.answer(json.loads(route.request.post_data or "{}")))))
        bad = base64.urlsafe_b64encode(b"https://evil.example/exec").decode().rstrip("=")
        pg.goto(served + "#c=" + bad)
        pg.wait_for_timeout(800)
        assert pg.locator("#linkForm").count(), "a link that isn't a Google script is refused"
        pg.goto(served + "#c=" + base64.urlsafe_b64encode(LINK.encode()).decode().rstrip("="))
        pg.reload()
        pg.wait_for_timeout(800)
        pg.fill("#code", "000000"); pg.press("#code", "Enter"); pg.wait_for_timeout(500)
        assert "isn't right" in pg.locator("#err").inner_text()
        pg.fill("#code", "123 456"); pg.press("#code", "Enter"); pg.wait_for_timeout(1500)
        assert "#c=" not in pg.url, "the link leaves the address bar once used"
        assert "Waiting for your PC" in pg.locator("#syncText").inner_text()
        # the PC's next sync wraps the encryption key for the phone (pair.wrap, as main.py does for keys_wanted)
        script.wrapped["phone"] = pair.wrap(key, script.phone_pub)
        pg.click("#syncBtn"); pg.wait_for_timeout(2500)
        pg.click("[data-view=all]"); pg.wait_for_timeout(300)
        names = pg.locator(".list b").all_inner_texts()
        assert names == ["Alan Wake", "Alien: Isolation"], names
        assert pg.locator("#syncText").inner_text() == "Synced"
        pg.locator(".list button", has_text="Alien").click(); pg.wait_for_timeout(300)
        pg.select_option("#editForm select[name=status]", "Playing")
        pg.fill("#editForm [name=hours]", "7.5")
        pg.fill("#editForm [name=notes]", "<script>alert(1)</script>")
        pg.click("#editForm button[value=save]"); pg.wait_for_timeout(4500)
        assert not pg.locator(".list script").count()
        pc.cloud.run()
        alien = {g["name"]: g for g in pc.store.read()["games"]}["Alien: Isolation"]
        assert (alien["status"], alien["hours"], alien["notes"]) == ("Playing", 7.5, "<script>alert(1)</script>")
        # "Use this device's library everywhere" on the PC: the phone swaps its copy for the PC's
        pg.evaluate("""() => { S.lib.rows["0123456789abcdef"] = { tab: "games", f: { game: "Only on the phone" }, ft: { game: [1, "phone"] }, del: 0 }; render(); }""")
        pc.store.add("games", {"name": "Hades"})
        pc.store.take_over()
        pc.cloud.run()
        pg.click("#syncBtn"); pg.wait_for_timeout(2500)
        pg.click("[data-view=all]"); pg.wait_for_timeout(300)
        names = pg.locator(".list b").all_inner_texts()
        assert names == ["Alan Wake", "Alien: Isolation", "Hades"], names
        assert pg.evaluate("S.lib.meta.epoch.v.from") == "pc"
        assert not pg.locator("#syncNote").is_visible()
        pg.evaluate("setStatus('error', 'DriveApp.getFoldersByName-თან დასარეკად ნებართვა არ გაქვთ'); 1")
        assert "pick doGet" in pg.locator("#syncNote").inner_text()      # Google's raw answer becomes the fix
        b.close()
    pc.cloud.run()
    assert "Only on the phone" not in {g["name"] for g in pc.store.read()["games"]}
    assert pc.store.meta["epoch"]["v"]["from"] == "pc"
    assert not errors, errors


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_phone_covers_arrive_side_by_side_and_a_game_opens_without_its_status_list(served, tmp_path):
    """2.3.8: covers come down several at a time and show as each arrives (they came one by one, all at the end),
    the ones already on the phone show at once on the next open, and opening a game doesn't open the Status picker."""
    script, key = Script(), os.urandom(32)
    pc = Device(tmp_path, "pc", script, key)
    if pc.cloud.timer:
        pc.cloud.timer.cancel()
    pc.store.import_sheet(RAW, ["Alan Wake"], "Backlog", {"games": {"Status": ["Library", "Playing", "Completed", "Wishlist"]}})
    pc.cloud.run()
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 390, "height": 844})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.add_init_script("""(() => { const f = window.fetch; window.inflight = 0; window.most = 0;
          window.fetch = async (u, o) => { const g = String(o?.body || "").includes('"file_get"');
            if (g) { inflight++; most = Math.max(most, inflight); }
            try { return await f(u, o); } finally { if (g) inflight--; } }; })();""")
        online = {"on": True}

        def answer(route):
            if not online["on"]:
                return route.abort()
            route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
                          body=json.dumps(script.answer(json.loads(route.request.post_data or "{}"))))
        pg.route("https://script.google.com/**", answer)
        pg.goto(served + "#c=" + base64.urlsafe_b64encode(LINK.encode()).decode().rstrip("="))
        pg.reload(); pg.wait_for_timeout(800)
        pg.fill("#code", "123456"); pg.press("#code", "Enter"); pg.wait_for_timeout(1500)
        names = ["Alan Wake", "Alien: Isolation", "Hades", "Celeste", "Doom", "Inside"]
        keys = pg.evaluate("ns => ns.map(norm)", names)
        script.state["files"] = {"t": 1, "data": {f"cover-{i}.png": {"key": k, "t": 5} for i, k in enumerate(keys)}}
        for i in range(len(keys)):
            script.files[f"cover-{i}.png"] = PNG
        script.wrapped["phone"] = pair.wrap(key, script.phone_pub)
        pg.click("#syncBtn"); pg.wait_for_timeout(2500)
        pg.click("[data-view=all]"); pg.wait_for_timeout(300)
        assert pg.locator(".list b").all_inner_texts() == ["Alan Wake", "Alien: Isolation"]
        assert pg.locator(".list .cv img").count() == 2
        assert pg.evaluate("most") >= 3, "covers are fetched side by side"
        # opening a game focuses its title, not the Status list (on iPhone a focused list opens its picker)
        pg.locator(".list button", has_text="Alien").click(); pg.wait_for_timeout(300)
        assert pg.evaluate("document.activeElement.id") == "sheetTitle"
        pg.click("#editForm button[value=cancel]")
        # next open, offline: the covers already on the phone show straight away
        online["on"] = False
        pg.reload(); pg.wait_for_timeout(800)
        pg.click("[data-view=all]"); pg.wait_for_timeout(300)
        assert pg.locator(".list .cv img").count() == 2
        b.close()
    assert not errors, errors


def test_phone_stays_paired_after_it_closes(served, tmp_path):
    """2.3.9: Safari can't read a stored X25519 key back (WebKit bug 312279), which lost the whole pairing, so the
    phone asked for a code on every start and was added again each time. Nothing of that kind is stored now."""
    script, key = Script(), os.urandom(32)
    pc = Device(tmp_path, "pc", script, key)
    if pc.cloud.timer:
        pc.cloud.timer.cancel()
    pc.store.import_sheet(RAW, ["Alan Wake"], "Backlog", {"games": {"Status": ["Library", "Playing", "Completed", "Wishlist"]}})
    pc.cloud.run()
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 390, "height": 844})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.route("https://script.google.com/**", lambda route: route.fulfill(
            status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
            body=json.dumps(script.answer(json.loads(route.request.post_data or "{}")))))
        pg.goto(served + "#c=" + base64.urlsafe_b64encode(LINK.encode()).decode().rstrip("="))
        pg.reload(); pg.wait_for_timeout(800)
        pg.fill("#code", "123456"); pg.press("#code", "Enter"); pg.wait_for_timeout(1500)
        stored = """async () => { const out = [];
          const walk = (v, path) => { if (v instanceof CryptoKey) out.push(path + ":" + v.algorithm.name);
            else if (v && typeof v === "object") for (const [k, x] of Object.entries(v)) walk(x, path + "." + k); };
          for (const k of ["conf", "keys", "probe"]) walk(await idb.get(k), k);
          return out; }"""
        assert pg.evaluate(stored) == ["keys.lock:AES-GCM"], "no X25519 key object is stored"
        # closed before the PC sent the encryption key, then opened again: still paired, no code asked
        pg.reload(); pg.wait_for_timeout(1200)
        assert not pg.locator("#code").count()
        assert "Waiting for your PC" in pg.locator("#syncText").inner_text()
        script.wrapped["phone"] = pair.wrap(key, script.phone_pub)
        pg.click("#syncBtn"); pg.wait_for_timeout(2500)
        pg.click("[data-view=all]"); pg.wait_for_timeout(300)
        assert pg.locator(".list b").all_inner_texts() == ["Alan Wake", "Alien: Isolation"]
        assert sorted(pg.evaluate(stored)) == ["keys.lock:AES-GCM", "keys.seal:AES-GCM"]
        pg.reload(); pg.wait_for_timeout(1500)
        assert pg.locator("#syncText").inner_text() == "Synced"
        # a pairing saved by 2.3.8 or older (the key in the same record) still opens
        pg.evaluate("""async () => { const c = await idb.get("conf"), k = await idb.get("keys");
          await idb.set("conf", { ...c, seal: k.seal }); await idb.set("keys", null); }""")
        pg.reload(); pg.wait_for_timeout(1500)
        assert pg.locator("#syncText").inner_text() == "Synced"
        assert len(script.devices) == 2, "the phone was added once"
        b.close()
    assert not errors, errors
