"""Started with Windows into the tray: the hidden window must stay hidden until you open it. Maximizing it with
ShowWindow showed it behind the web view's back, and the web view never drew: a blank blue window (2.3.6)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import chrome  # noqa: E402
import main  # noqa: E402


class User32:
    def __init__(self, visible):
        self.visible, self.calls = visible, []

    def IsWindowVisible(self, h):
        return self.visible

    def IsZoomed(self, h):
        return False

    def ShowWindow(self, h, cmd):
        self.calls.append(cmd)


def test_a_hidden_window_is_never_maximized_into_view(monkeypatch):
    monkeypatch.setattr(chrome, "ok", True)
    for visible, expect in ((False, []), (True, [chrome.SW_MAXIMIZE])):
        u = User32(visible)
        monkeypatch.setattr(chrome, "user32", u, raising=False)
        c = chrome.Chrome(None)
        c.hwnd = 42
        c.maximize()
        assert u.calls == expect


def test_start_with_windows_leaves_the_window_in_the_tray(monkeypatch):
    made = []

    class Fake:
        applied = True

        def __init__(self, w):
            made.append(self)
            self.maxed = 0

        def apply(self):
            return True

        def tint(self):
            pass

        def maximize(self):
            self.maxed += 1

    monkeypatch.setattr(main.chrome, "Chrome", Fake)
    api = main.Api.__new__(main.Api)
    api._window, api._settings, api._fullscreen = object(), {}, False
    api._start_hidden = True
    api._setup_chrome()
    assert made[-1].maxed == 0            # stays hidden in the tray
    api._start_hidden = False
    api._setup_chrome()
    assert made[-1].maxed == 1            # a normal start opens maximized
