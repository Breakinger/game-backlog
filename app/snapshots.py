"""Daily snapshots of your library (2.1): one a day on this device and one in your Drive, the last 30 of each.

On the device: snapshots/YYYY-MM-DD.json.gz next to the settings. In Drive: ml-snap-NN.bin in the private
"Masterlog (app files)" folder, sealed like the sync files; NN goes round 0–29, so the 31st day replaces the 1st.
Restoring brings every game, replay, book and your ranking back to how they were that day, on all your devices
(the restore counts as a new edit, so it wins everywhere); what was added after that day is removed. A snapshot
of right now is kept first, so a restore can itself be undone.
"""
import glob
import gzip
import json
import os
import re
import time

KEEP = 30


def folder(data_dir):
    return os.path.join(data_dir, "snapshots")


def listing(data_dir):
    out = []
    for p in sorted(glob.glob(os.path.join(folder(data_dir), "*.json.gz")), reverse=True):
        name = os.path.basename(p)[:-8]
        try:
            out.append({"name": name, "t": os.path.getmtime(p), "size": os.path.getsize(p), "where": "device"})
        except OSError:
            continue
    return out


def save(data_dir, snap, name=None):
    os.makedirs(folder(data_dir), exist_ok=True)
    name = name or time.strftime("%Y-%m-%d")
    path = os.path.join(folder(data_dir), name + ".json.gz")
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)
    days = [x for x in listing(data_dir) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x["name"])]
    for old in days[KEEP:]:
        try:
            os.remove(os.path.join(folder(data_dir), old["name"] + ".json.gz"))
        except OSError:
            pass
    return name


def load(data_dir, name):
    if not re.fullmatch(r"[\w-]{1,40}", name or ""):
        raise ValueError("No such snapshot.")
    with gzip.open(os.path.join(folder(data_dir), name + ".json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)


def due(data_dir):
    return not os.path.exists(os.path.join(folder(data_dir), time.strftime("%Y-%m-%d") + ".json.gz"))


def drive_slot(day=None):
    """Which of the 30 Drive files today goes in."""
    day = day or time.time()
    return f"ml-snap-{int(day // 86400) % KEEP:02d}.bin"
