import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import startguard  # noqa: E402


def test_blank_starts_move_the_profile_then_draw_safely_then_stop(tmp_path):
    d = str(tmp_path)
    os.makedirs(os.path.join(d, "webview"))
    g = startguard.Guard(d)
    assert g.profile() == os.path.join(d, "webview") and not g.safe_drawing()
    assert g.failed(now=100)                                   # 1st blank start: fresh profile, old one set aside
    assert os.path.isdir(os.path.join(d, "webview-100-old"))
    g = startguard.Guard(d)
    assert g.profile() == os.path.join(d, "webview-100") and not g.safe_drawing()
    assert g.failed(now=200)                                   # 2nd: fresh again, and without the graphics card
    g = startguard.Guard(d)
    assert g.safe_drawing() and g.profile().endswith("webview-200")
    assert not g.failed(now=300)                               # 3rd: stop restarting


def test_a_start_that_loads_resets_the_count(tmp_path):
    d = str(tmp_path)
    g = startguard.Guard(d)
    g.failed(now=100)
    g = startguard.Guard(d)
    g.loaded()
    g = startguard.Guard(d)
    assert g.state["fails"] == 0 and g.profile().endswith("webview-100") and not g.safe_drawing()


def test_a_damaged_state_file_starts_clean(tmp_path):
    (tmp_path / "startup.json").write_text("[1, 2")
    g = startguard.Guard(str(tmp_path))
    assert g.profile().endswith("webview") and g.state["fails"] == 0
    (tmp_path / "startup.json").write_text('{"profile": "../../evil", "fails": 0}')
    assert startguard.Guard(str(tmp_path)).profile() == os.path.join(str(tmp_path), "webview")
