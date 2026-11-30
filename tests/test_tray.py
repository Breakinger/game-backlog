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
