"""Decides a build's version and release name from app/waves.json. CI runs it before every release, and on every
pull request with --check.

A hotfix listed under a wave keeps that wave's version line (2.4.1, 2.4.2…), and the first hotfix that has no tag
yet is the one this build releases. A new wave's first build is its x.y.0 (the oldest waves used the build number,
1.0.N). A build with neither, like a dependency update, publishes nothing (2.5): it is tested like any other, and
it reaches everyone with the next hotfix. Before, it went out as 2.4.N with nothing new in it, and took the number
the next hotfix had been given, so that hotfix's notes never showed.

The guard (2.4.3): a version is never reused, and never older than the newest release. On 2026-12-11 a hotfix
filed as 2.3.9 under the 2.3 wave went out after 2.4.1, so no installed copy took it, and the next build failed on
the same tag. Now a hotfix older than the newest release is refused with a clear message (on the pull request,
before it merges), and a build that would not be newer stops before anything is published.

Usage:
  RUN=<run number> python dev/release_version.py     writes version, title and notes to $GITHUB_OUTPUT
  python dev/release_version.py --check              only checks app/waves.json against the releases out there
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def vkey(v):
    return tuple(int(x) for x in v.split("."))


def newest(tags):
    """The newest version among tags like v2.4.2 (other tags, like the stray "v", don't count)."""
    return max((t[1:] for t in tags if re.fullmatch(r"v\d+(\.\d+)+", t)), key=vkey, default=None)


def stale(waves, tags):
    """Hotfixes without a tag that are older than the newest release: they would never reach an installed copy."""
    top = newest(tags)
    return [f"Hotfix {h['v']} (wave {w['n']}, {w['title']}) is older than the newest release, v{top}. "
            f"Give it the next version after v{top} and put it in the last wave of app/waves.json."
            for w in waves for h in w.get("hotfixes") or []
            if "v" + h["v"] not in tags and top and vkey(h["v"]) <= vkey(top)]


def pick(waves, tags, run):
    """(version, title, notes) for this build, or None when there is nothing new to publish.
    Raises ValueError when it would reuse or go back on a version."""
    bad = stale(waves, tags)
    if bad:
        raise ValueError(" ".join(bad))
    top = newest(tags)
    for w in waves:
        for k, h in enumerate(w.get("hotfixes") or [], 1):
            if "v" + h["v"] not in tags:
                return h["v"], f"Masterlog {h['v']} · Wave {w['n']}: {w['title']} · Hotfix {k}", h.get("notes") or []
    w = waves[-1]
    if w.get("major"):
        if any(re.fullmatch(r"v" + re.escape(w["major"]) + r"\.\d+", t) for t in tags):
            return None                                   # the wave is out and no new hotfix is listed
        version = f"{w['major']}.0"                       # a new wave's first build
    else:
        w = next((x for x in waves if x["from"] <= run <= (x["to"] or 10**9)), w)
        version = f"1.0.{run}"
    if top and vkey(version) <= vkey(top):
        raise ValueError(f"This build would be {version}, but v{top} is already out. "
                         f"Add a hotfix to the last wave in app/waves.json, or start a new wave.")
    return version, f"Masterlog {version} · Wave {w['n']}: {w['title']}", w.get("highlights") or []


def remote_tags():
    out = subprocess.run(["git", "ls-remote", "--tags", "origin"], capture_output=True, text=True, check=True, cwd=ROOT).stdout
    tags = {line.split("\t", 1)[1].removeprefix("refs/tags/") for line in out.splitlines() if "\t" in line}
    if not tags:
        raise RuntimeError("Couldn't read the release tags from GitHub, so the version can't be decided safely.")
    return tags


def main(argv):
    waves = json.load(open(os.path.join(ROOT, "app", "waves.json"), encoding="utf-8"))
    try:
        tags = remote_tags()
        if "--check" in argv:
            bad = stale(waves, tags)
            for b in bad:
                print(f"::error file=app/waves.json::{b}")
            print("Release versions: " + ("problems above" if bad else f"fine (newest release v{newest(tags)})"))
            return 1 if bad else 0
        picked = pick(waves, tags, int(os.environ["RUN"]))
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        print(f"::error file=app/waves.json::{e}")
        return 1
    if picked is None:
        print("Nothing new to publish: app/waves.json lists no new hotfix or wave. Every test ran; this change goes out "
              "with the next hotfix.")
        return write("publish=no\n")
    version, title, points = picked
    msg = subprocess.run(["git", "log", "-1", "--format=%B"], capture_output=True, text=True, cwd=ROOT).stdout.split("Co-Authored-By")[0].strip()
    body = "## " + title.split(" · ", 1)[1] + "\n\n" + "".join(f"- {p}\n" for p in points) + (f"\n### In this build\n{msg}\n\n" if msg else "\n")
    print(f"This build: {title}")
    return write(f"publish=yes\nversion={version}\ntitle={title}\nnotes<<EOF_NOTES\n{body}\nEOF_NOTES\n")


def write(lines):
    """Hands the outputs to the next jobs ($GITHUB_OUTPUT), or prints them when run by hand."""
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(lines)
    else:
        print(lines, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
