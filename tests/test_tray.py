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
    assert old.claim(wait=0)
    old.serve()
    old.closed = True                               # closing: it no longer answers, but still holds the lock
    t0 = time.time()
    import threading
    threading.Timer(0.6, old.release).start()       # the old copy closes a moment later
    new = tray.Instance(str(tmp_path))
    assert new.claim(wait=5)
    assert 0.4 < time.time() - t0 < 3
    new.release()


def test_only_one_copy_holds_the_lock(tmp_path):
    first = tray.Instance(str(tmp_path))
    assert first.claim(wait=0)
    shown = []
    first.on_show = lambda: shown.append(1)
    first.serve()
    second = tray.Instance(str(tmp_path))
    assert not second.claim(wait=2)                 # it asked the first one to show itself instead
    time.sleep(0.2)
    assert shown == [1]
    first.release()
    assert not tray.Instance(str(tmp_path)).ask_running_to_show()   # a closed copy never answers
    third = tray.Instance(str(tmp_path))
    assert third.claim(wait=0)                      # free again once the first one quits
    third.release()


def test_a_copy_still_starting_is_waited_for(tmp_path):
    """The running copy holds the lock but hasn't started answering yet (it's busy waking up with the PC)."""
    first = tray.Instance(str(tmp_path))
    assert first.claim(wait=0)
    import threading
    threading.Timer(0.8, first.serve).start()
    t0 = time.time()
    assert not tray.Instance(str(tmp_path)).claim(wait=10)
    assert 0.6 < time.time() - t0 < 5
    time.sleep(0.2)
    assert first.wanted                             # asked before its window existed: it opens visible
    first.release()


def test_a_copy_that_never_answers_does_not_lock_you_out(tmp_path):
    first = tray.Instance(str(tmp_path))
    assert first.claim(wait=0)
    t0 = time.time()
    assert tray.Instance(str(tmp_path)).claim(wait=0.6)
    assert time.time() - t0 < 3
    first.release()


def test_two_started_at_the_same_moment_only_one_runs(tmp_path):
    """Start with Windows and you opening Masterlog at once: before, both could pass the check and both ran."""
    import subprocess, textwrap
    app = os.path.join(os.path.dirname(__file__), "..", "app")
    code = textwrap.dedent(f"""
        import sys, time; sys.path.insert(0, {app!r}); import tray
        go = float(sys.argv[1])
        while time.time() < go: pass
        i = tray.Instance({str(tmp_path)!r})
        if not i.claim(wait=8):
            print("handed over"); sys.exit(0)
        i.serve(); print("running", flush=True); time.sleep(3); i.release()
    """)
    go = str(time.time() + 1.5)
    procs = [subprocess.Popen([sys.executable, "-c", code, go], stdout=subprocess.PIPE, text=True) for _ in range(4)]
    outs = [p.communicate(timeout=30)[0].strip() for p in procs]
    assert outs.count("running") == 1, outs
    assert outs.count("handed over") == 3, outs


def test_start_with_windows_follows_the_exe_you_opened(monkeypatch):
    import types
    reg = {"Masterlog": r'"C:\Users\me\Downloads\Masterlog.exe" --tray'}
    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): pass
    w = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1, OpenKey=lambda *a: Key(),
                              QueryValueEx=lambda k, n: (reg[n], 1) if n in reg else (_ for _ in ()).throw(FileNotFoundError(n)), SetValueEx=lambda k, n, _, t, v: reg.__setitem__(n, v),
                              DeleteValue=lambda k, n: reg.pop(n))
    monkeypatch.setitem(sys.modules, "winreg", w)
    monkeypatch.setattr(tray, "WINDOWS", True)
    monkeypatch.setattr(tray, "startup_command", lambda: r'"D:\Games\Masterlog.exe" --tray')
    assert tray.keep_startup_current()
    assert reg["Masterlog"] == r'"D:\Games\Masterlog.exe" --tray'
    assert not tray.keep_startup_current()          # already right: left alone
    reg.clear()
    assert not tray.keep_startup_current()          # Start with Windows is off: stays off
    assert not reg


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
