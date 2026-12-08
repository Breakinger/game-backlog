"""2.3.3: Masterlog's browser switches stay with the copy that set them. A safe start without the graphics card
(--disable-gpu) must not carry over into the Masterlog that starts after an update, or into a launcher it opens."""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "app"))
import platforms  # noqa: E402


def test_the_next_program_doesnt_inherit_the_browser_switches(monkeypatch):
    monkeypatch.setenv("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required --disable-gpu")
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
    env = platforms.clean_env()
    assert "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS" not in env and "QTWEBENGINE_CHROMIUM_FLAGS" not in env
    assert env.get("PATH") == os.environ.get("PATH")


def test_main_sets_the_switches_fresh_each_start():
    src = (pathlib.Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    assert 'os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = ' in src
    assert 'setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"' not in src
