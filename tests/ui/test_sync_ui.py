"""2.1 on screen: the sync light, the warning when closing with changes not yet sent, Settings → Sync & security
(authenticator codes and recovery codes, devices, adding a phone, lock out), snapshots, and joining with a code."""
import os
import pathlib

import pytest
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[2]
URL = (ROOT / "dev" / "preview.html").as_uri()


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        exe = os.environ.get("CHROME")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch(args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.goto(URL)
        pg.wait_for_timeout(2500)
        yield pg
        b.close()


def ok(pg):
    assert not pg.errors, pg.errors
    pg.errors.clear()


def test_sync_light_says_where_your_changes_are(page):
    page.wait_for_timeout(4500)
    assert page.locator("#syncText").inner_text().startswith("Synced")
    page.evaluate("window.__cloud = { state: 'offline', pending: true }; 1")
    page.wait_for_timeout(4500)
    assert page.locator("#syncText").inner_text() == "Offline · changes saved here, will sync"
    assert "err" in page.locator("#syncBtn").get_attribute("class")
    ok(page)


def test_closing_with_changes_waiting_asks_first(page):
    page.evaluate("window.__cloud = { state: 'offline', pending: true }; closeApp(); 1")
    page.wait_for_timeout(600)
    assert page.locator("#closeDialog").is_visible()
    assert "no internet" in page.locator("#closeWhy").inner_text().lower()
    page.click("#closeRetry")
    page.wait_for_timeout(500)
    assert page.locator("#closeDialog").is_visible()            # still offline: still asking
    page.click("#closeKeep")
    assert not page.locator("#closeDialog").is_visible() and not page.evaluate("!!window.__closed")
    page.evaluate("closeWarning(); 1")
    page.click("#closeAnyway")
    page.wait_for_timeout(200)
    assert page.evaluate("window.__closed === true")
    page.evaluate("window.__closed = false; window.__cloud = {}; 1")
    ok(page)


def test_authenticator_codes_and_recovery_codes(page):
    page.evaluate("openSettings(false, 'sheet'); 1")
    page.wait_for_timeout(900)
    assert page.locator("#secBox .devlist li").count() == 2
    assert page.locator("#syncBox").inner_text().count("Sync")
    page.click("[data-totp=on]")
    page.wait_for_timeout(600)
    assert page.locator("#pairDialog img.qr").is_visible()
    page.fill("#codeIn", "000000")
    page.press("#codeIn", "Enter")
    page.wait_for_timeout(500)
    assert "isn't right" in page.locator("#codeErr").inner_text()
    page.fill("#codeIn", "123 456")
    page.press("#codeIn", "Enter")
    page.wait_for_timeout(600)
    assert page.locator("ol.recov li").count() == 8
    assert "Not in your Google Sheet" in page.locator("#pairBody").inner_text()
    page.click("#recSave")
    page.wait_for_timeout(200)
    assert "Downloads" in page.locator("#toast").inner_text()
    page.click("#recDone")
    page.wait_for_timeout(800)
    ok(page)


def test_disconnect_a_device_and_add_a_phone(page):
    page.evaluate("window.__sec = { totp: true }; openSettings(false, 'sheet'); 1")
    page.wait_for_timeout(900)
    page.click("[data-phone]")
    page.wait_for_timeout(500)
    assert page.locator("#phoneBox img.qr").is_visible()
    assert "Add to Home Screen" in page.locator("#phoneBox").inner_text()
    page.click("[data-revoke=d1]")
    page.wait_for_timeout(300)
    page.fill("#codeIn", "123456")
    page.press("#codeIn", "Enter")
    page.wait_for_timeout(700)
    assert "Disconnected" in page.locator("#toast").inner_text()
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_older_copies_of_a_phone_can_be_disconnected_together(page):
    """2.3.9: a phone that lost its pairing was added again each time; the older copies are marked and go in one
    go (one fresh code each, since the script takes each code once)."""
    page.evaluate("""() => { const h = 3600e3, now = Date.now();
      window.__sec = { totp: true, devices: [{ id: "d1", name: "STEAMDECK", kind: "deck", last: now - h },
        { id: "p1", name: "iPhone", kind: "phone", last: now - 13 * h }, { id: "p2", name: "iPhone", kind: "phone", last: now - 22 * h },
        { id: "p3", name: "iPhone", kind: "phone", last: now - 50 * h }] };
      window.revoked = []; const o = api.device_revoke; api.device_revoke = (id, code) => { revoked.push([id, code]); return o(id, code); };
      openSettings(false, 'sheet'); }""")
    page.wait_for_timeout(900)
    rows = page.locator("#secBox .devlist li").all_inner_texts()
    assert [("older copy" in r) for r in rows] == [False, False, True, True], rows
    page.click("[data-oldcopies]")
    page.wait_for_timeout(300)
    assert "1 of 2" in page.locator("#pairTitle").inner_text()
    page.fill("#codeIn", "000000"); page.press("#codeIn", "Enter"); page.wait_for_timeout(500)
    assert "isn't right" in page.locator("#codeErr").inner_text()
    page.fill("#codeIn", "123456"); page.press("#codeIn", "Enter"); page.wait_for_timeout(500)
    assert "2 of 2" in page.locator("#pairTitle").inner_text()
    page.fill("#codeIn", "123456"); page.press("#codeIn", "Enter"); page.wait_for_timeout(700)
    assert "Disconnected 2 older copies" in page.locator("#toast").inner_text()
    assert [r[0] for r in page.evaluate("revoked")] == ["p2", "p2", "p3"]
    page.evaluate("delete window.__sec; $('#settings').open && $('#settings').close(); 1")
    ok(page)


def test_snapshots_restore_takes_two_clicks(page):
    page.evaluate("openSettings(false, 'sheet'); 1")
    page.wait_for_timeout(900)
    page.evaluate("document.querySelector('#snapBox details').open = true; 1")
    b = page.locator("[data-restore='2026-12-04']")
    b.click()
    assert b.inner_text() == "Click again to restore"
    b.click()
    page.wait_for_timeout(500)
    assert "Restored" in page.locator("#toast").inner_text()
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_use_this_devices_library_everywhere_takes_two_clicks(page):
    page.evaluate("openSettings(false, 'sheet'); 1")
    page.wait_for_timeout(900)
    b = page.locator("[data-everywhere]")
    b.scroll_into_view_if_needed()
    b.click()
    assert b.inner_text().startswith("Click again")
    b.click()
    page.wait_for_timeout(600)
    assert "take this library (412 items)" in page.locator("#toast").inner_text()
    assert b.inner_text() == "Sent to your other devices" and b.is_disabled()
    page.evaluate("$('#settings').close(); 1")
    ok(page)


def test_sync_box_with_a_long_error_stays_readable(page):
    page.evaluate("window.__cloud = { state: 'error', fix: 'drive', error: 'Your connection script isn\\'t allowed to use your Google Drive yet ' + 'x'.repeat(300) }; openSettings(false, 'sheet'); 1")
    page.wait_for_timeout(1500)
    page.evaluate("api.cloud_status().then(c => { state.cloud = c; paintSyncBox(); }); 1")
    page.wait_for_timeout(300)
    line = page.locator("#syncBox .syncline")
    for sel in ("b", "[data-syncnow]", "[data-openscript]"):
        box = line.locator(sel).bounding_box()
        assert box["height"] < 40, (sel, box)        # one line, not stacked letter by letter
    assert "Google Drive" in line.inner_text()
    page.evaluate("window.__opened = []; api.open = u => window.__opened.push(u); 1")
    line.locator("[data-openscript]").click()
    assert page.evaluate("window.__opened") == ["https://script.google.com/home"]
    page.evaluate("window.__cloud = {}; $('#settings').close(); 1")
    ok(page)


def test_a_new_device_joins_with_a_code(page):
    page.evaluate("afterConnect({ need_code: 'Backlog' }); 1")
    page.wait_for_timeout(400)
    page.fill("#codeIn", "123456")
    page.press("#codeIn", "Enter")
    page.wait_for_timeout(600)
    assert "This device is connected" in page.locator("#pairBody").inner_text()
    page.evaluate("$('#pairDialog').close(); 1")
    ok(page)
