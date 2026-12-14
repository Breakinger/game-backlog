"""How a build picks its version (dev/release_version.py), and the release list it reads (app/waves.json)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "dev"))
import release_version as rv  # noqa: E402

WAVES = [
    {"n": 17, "title": "Mod Menu", "from": 82, "to": 92, "major": "2.3", "hotfixes": [{"v": "2.3.1", "notes": ["a"]}, {"v": "2.3.2", "notes": ["b"]}]},
    {"n": 18, "title": "Rewind", "from": 93, "to": None, "major": "2.4", "highlights": ["Retro Bay"], "hotfixes": [{"v": "2.4.1", "notes": ["c"]}]},
]


def test_the_first_hotfix_without_a_tag_is_this_build():
    tags = {"v2.3.0", "v2.3.1", "v2.3.2", "v2.4.0"}
    assert rv.pick(WAVES, tags, 95) == ("2.4.1", "Masterlog 2.4.1 · Wave 18: Rewind · Hotfix 1", ["c"])


def test_a_build_with_no_new_hotfix_counts_its_waves_builds():
    tags = {"v2.3.0", "v2.3.1", "v2.3.2", "v2.4.0", "v2.4.1", "v", "v2.4.1^{}"}
    assert rv.pick(WAVES, tags, 96) == ("2.4.2", "Masterlog 2.4.2 · Wave 18: Rewind", ["Retro Bay"])


def test_a_hotfix_older_than_the_newest_release_is_refused():
    """2026-12-11: 2.3.9 was filed under the 2.3 wave after 2.4.1 was out, and released where no copy would take it."""
    waves = json.loads(json.dumps(WAVES))
    waves[0]["hotfixes"].append({"v": "2.3.9", "notes": ["late"]})
    tags = {"v2.3.0", "v2.3.1", "v2.3.2", "v2.4.0", "v2.4.1"}
    assert rv.stale(waves, tags) and "2.3.9" in rv.stale(waves, tags)[0]
    with pytest.raises(ValueError, match="2.3.9"):
        rv.pick(waves, tags, 97)


def test_a_build_never_reuses_or_goes_back_on_a_version():
    tags = {"v2.3.0", "v2.3.1", "v2.3.2", "v2.4.0", "v2.4.1", "v2.5.0"}
    with pytest.raises(ValueError, match="v2.5.0 is already out"):
        rv.pick(WAVES, tags, 97)


def test_the_release_list_only_goes_forward():
    waves = json.load(open(os.path.join(ROOT, "app", "waves.json"), encoding="utf-8"))
    seen = []
    for w in waves:
        for h in w.get("hotfixes") or []:
            if w.get("major"):
                assert h["v"].startswith(w["major"] + "."), f"{h['v']} sits in wave {w['n']} ({w['major']})"
            assert not seen or rv.vkey(h["v"]) > rv.vkey(seen[-1]), f"{h['v']} comes after {seen[-1]}"
            seen.append(h["v"])
    assert waves[-1]["to"] is None, "the last wave stays open"
    assert all(a["n"] < b["n"] for a, b in zip(waves, waves[1:]))
