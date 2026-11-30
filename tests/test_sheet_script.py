"""The sheet's connection script (app/ui/connect.gs), run against a stand-in for Google Sheets."""
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(__file__)
CHECK = os.path.join(HERE, "sheet_script", "check.js")


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_saving_release_dates_upgrade_owned_and_new_platforms():
    out = subprocess.run(["node", CHECK], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all good" in out.stdout
