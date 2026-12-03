"""Weekly backups of your sheet, on this PC: a zip with every tab as a CSV file (opens in Excel or Google Sheets,
File → Import) plus the whole thing as JSON. The last eight are kept; Google Sheets' own version history stays
the main way back, this is the copy that doesn't need Google."""
import csv
import glob
import io
import json
import os
import time
import zipfile

EVERY = 7 * 24 * 3600
KEEP = 8


def folder(data_dir):
    return os.path.join(data_dir, "backups")


def listing(data_dir):
    out = []
    for p in sorted(glob.glob(os.path.join(folder(data_dir), "masterlog-*.zip")), reverse=True):
        try:
            out.append({"file": os.path.basename(p), "path": p, "t": os.path.getmtime(p), "size": os.path.getsize(p)})
        except OSError:
            continue
    return out


def _csv(rows):
    rows = [r for r in rows or [] if isinstance(r, dict)]
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else "" if v is None else v for v in (r.get(c) for c in cols)])
    return "﻿" + buf.getvalue()      # the mark tells Excel it's UTF-8


def make(data_dir, data, shared=None, now=None):
    """Writes one backup now. data: the sheet as Masterlog last read it. Returns the new file's entry."""
    if not data or not (data.get("games") or data.get("books")):
        raise ValueError("There's nothing to back up yet: Masterlog hasn't read your sheet on this PC.")
    now = now or time.time()
    os.makedirs(folder(data_dir), exist_ok=True)
    name = time.strftime("masterlog-%Y-%m-%d", time.localtime(now))
    path = os.path.join(folder(data_dir), name + ".zip")
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for key, rows in data.items():
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                z.writestr(f"{key.capitalize()}.csv", _csv(rows))
        z.writestr("masterlog.json", json.dumps({"sheet": data, "settings": shared or {}, "made": now}, ensure_ascii=False, indent=1))
    os.replace(tmp, path)
    for old in listing(data_dir)[KEEP:]:
        try:
            os.remove(old["path"])
        except OSError:
            pass
    return {"file": os.path.basename(path), "path": path, "t": now, "size": os.path.getsize(path)}


def due(data_dir, now=None):
    last = listing(data_dir)
    return not last or (now or time.time()) - last[0]["t"] > EVERY
