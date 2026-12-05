"""Recent games on Home: when you last played, from every account and from Steam's own files on this PC."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import accounts  # noqa: E402
import launch  # noqa: E402


def test_played_ts_reads_seconds_and_iso_dates():
    assert accounts.played_ts(1700000000) == 1700000000
    assert accounts.played_ts("2026-12-04T10:00:00Z") == accounts.played_ts("2026-12-04T10:00:00+00:00") == 1796378400
    assert accounts.played_ts("2026-12-04T10:00:00") == 1796378400     # Xbox: no zone, taken as UTC
    assert accounts.played_ts(None) == accounts.played_ts("") == accounts.played_ts("not a date") == 0


def test_steam_manifest_gives_last_played(tmp_path):
    apps = tmp_path / "steamapps"
    apps.mkdir()
    (apps / "appmanifest_367520.acf").write_text('"AppState"\n{\n\t"appid"\t\t"367520"\n\t"name"\t\t"Hollow Knight"\n\t"StateFlags"\t\t"4"\n'
                                                 '\t"installdir"\t\t"Hollow Knight"\n\t"LastPlayed"\t\t"1796378400"\n}\n')
    (apps / "appmanifest_1.acf").write_text('"AppState"\n{\n\t"appid"\t\t"1"\n\t"name"\t\t"Old"\n\t"StateFlags"\t\t"4"\n}\n')
    got = {g["name"]: g for g in launch.steam_installed(str(tmp_path))}
    assert got["Hollow Knight"]["last"] == 1796378400
    assert got["Old"]["last"] == 0
