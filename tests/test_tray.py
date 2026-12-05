"""One Masterlog at a time, and the startup entry only for the built app."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import tray


def test_second_launch_asks_the_first_to_show(tmp_path):
    first = tray.Instance(str(tmp_path))
    assert not first.ask_running_to_show()      # nobody running yet
    shown = []
    first.on_show = lambda: shown.append(1)
    first.serve()
    second = tray.Instance(str(tmp_path))
    assert second.ask_running_to_show()
    time.sleep(0.2)
    assert shown == [1]
    first.release()
    assert not os.path.exists(tmp_path / "instance.json")
    assert not tray.Instance(str(tmp_path)).ask_running_to_show()


def test_wrong_token_is_ignored(tmp_path):
    import json, socket
    first = tray.Instance(str(tmp_path))
    shown = []
    first.on_show = lambda: shown.append(1)
    first.serve()
    port = json.load(open(tmp_path / "instance.json"))["port"]
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(b"nope show\n")
        assert s.recv(16) == b""
    assert shown == []
    first.release()


def test_startup_only_from_the_built_app():
    assert tray.startup_command() is None     # running from source
    if sys.platform != "win32":
        assert tray.set_startup(True) and not tray.available()


def test_takeover_waits_for_the_old_copy_to_let_go(tmp_path):
    old = tray.Instance(str(tmp_path))
    old.serve()
    t0 = time.time()
    import threading
    threading.Timer(0.6, old.release).start()       # the old copy closes a moment later
    tray.Instance(str(tmp_path)).wait_for_previous(seconds=5)
    assert 0.4 < time.time() - t0 < 3


def test_update_moves_an_old_copy_that_is_still_open(tmp_path, monkeypatch):
    """Windows won't delete an .exe that's running but will rename it; the updater used to give up instead."""
    import updater, platforms, os
    exe = tmp_path / "Masterlog.exe"; exe.write_bytes(b"MZ old")
    (tmp_path / "Masterlog.old.exe").write_bytes(b"MZ older, still open")
    real_remove = os.remove
    def locked(p):
        if str(p).endswith("Masterlog.old.exe"):
            raise PermissionError("in use")
        return real_remove(p)
    monkeypatch.setattr(os, "remove", locked)
    monkeypatch.setattr(platforms, "WINDOWS", True)
    monkeypatch.setattr(platforms, "installed", lambda: str(exe))
    monkeypatch.setattr(platforms, "relaunch", lambda: True)
    monkeypatch.setattr(updater, "frozen", lambda: True)
    class R:
        headers = {"Content-Length": "6"}
        def __init__(self): self.d = [b"MZ new", b""]
        def read(self, n): return self.d.pop(0)
        def __enter__(self): return self
        def __exit__(self, *a): pass
    class Sigs(R):
        def __init__(self): self.d = [b'{"version": "1.0.54.2"}']
        def read(self, n=-1): return self.d.pop(0)
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda req, **k: Sigs() if "signatures" in getattr(req, "full_url", req) else R())
    monkeypatch.setattr(updater, "verify", lambda *a, **k: True)     # signing has its own tests (test_signed_updates.py)
    u = updater.Updater()
    u.latest = {"version": "1.0.54.2", "url": "https://x/Masterlog.exe", "size": 6, "sigs": "https://x/signatures.json"}
    assert u.apply() is None, u.progress
    assert exe.read_bytes() == b"MZ new"
    assert (tmp_path / "Masterlog.old.exe").read_bytes() == b"MZ old"
    assert any(p.name.startswith("Masterlog.old-") for p in tmp_path.iterdir())
