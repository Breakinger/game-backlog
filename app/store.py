"""Your games, replays, books and ranking, kept in a small database on this device (2.1).

Reads and edits are instant and work offline. cloud.py keeps your devices in step; the Google Sheet is no longer
read on every start, only imported once and written again when you export to it.

Every row has a lasting id (uid) shared by all your devices, plus a local row number for the page. Each field
remembers when it was last changed and on which device, so two devices that changed different fields of the same
game both keep their change, and for the same field the newest edit wins. A delete is remembered too, so it
reaches the other devices; Undo (or a later edit somewhere else) brings the row back.

The sheet's own formulas live on here: finish and drop dates fill in when the status changes, Runs and Beaten on
add up from your replays, and Run # counts a game's replays.
"""
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid

import sheet

# the headers as they read in the sheet; any extra column found at import is kept too
HEADERS = {
    "games": ["Game", "Status", "Priority", "✓ Completed", "✗ Dropped", "↺ 2nd chance", "Platform", "Play on", "Format",
              "Upgrade", "DLC owned", "DLC done", "100% / Plat", "Modded", "Runs", "Beaten on", "Hours", "Score", "Genre",
              "Developer", "Publisher", "Migrate to", "Notes", "Store link", "Type", "Upgrade owned", "Release date"],
    "plays": ["Game", "Run #", "Platform", "Play on", "Modded", "With DLC", "100% / Plat", "✓ Finished", "Finished on", "Hours",
              "Notes", "Run type", "Run status", "Priority", "Run for"],
    "books": ["Book", "Author", "Series", "#", "Status", "Priority", "✓ Finished", "Format", "Score", "Notes", "Store link"],
}
FIRST = {"games": "game", "plays": "game", "books": "book"}
COMPUTED = {"games": ("runs", "beaten on"), "plays": ("run",), "books": ()}
CHECKBOXES = {"games": {"2nd chance", "dlc owned", "dlc done", "100% plat", "modded", "upgrade owned"},
              "plays": {"modded", "with dlc", "100% plat", "finished"}, "books": set()}
# date filled in by the sheet's formulas: (tab, date column, the column that sets it, the value that sets it)
STAMPS = (("games", "completed", "status", "Completed"), ("games", "dropped", "status", "Dropped"),
          ("plays", "finished on", "finished", "TRUE"), ("books", "finished", "status", "Read"))
FALLBACK_OPTIONS = {
    "games": {"Status": ["Library", "Wishlist", "Playing", "Paused", "Completed", "Dropped"],
              "Priority": ["Low", "Medium", "High", "Extreme"], "Format": ["Digital", "Physical"]},
    "plays": {"Run type": list(sheet.RUN_KINDS), "Run status": list(sheet.RUN_STATES), "Priority": ["Low", "Medium", "High", "Extreme"]},
    "books": {"Status": ["To read", "Reading", "Read", "Dropped"], "Priority": ["Low", "Medium", "High", "Extreme"],
              "Format": ["Physical", "E-book", "Audiobook"]},
}
TABS = tuple(HEADERS)
LOG = "log:"               # meta "log:<device>": the sessions this device saw (2.2 Play timeline)
LOG_MAX = 6000
MAX_TEXT = 20000           # one cell; the sheet's own limit is 50,000
MAX_ROWS = 50000


_last = [0]


def _now():
    """Milliseconds, never the same twice in one run, so an edit right after a delete (Undo) always counts as later."""
    _last[0] = max(int(time.time() * 1000), _last[0] + 1)
    return _last[0]


def today():
    return time.strftime("%Y-%m-%d")


def cell(v):
    """A value from the page as the sheet would show it."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (int, float)):
        return str(v)
    return str(v)[:MAX_TEXT]


def import_uid(tab, row, name):
    """The same sheet row gets the same id on every device that imports it, so two imports merge instead of doubling."""
    return hashlib.sha1(f"{tab}|{row}|{name.strip().lower()}".encode()).hexdigest()[:20]


class DuplicateError(ValueError):
    pass


class Store:
    def __init__(self, data_dir, device=""):
        self.path = os.path.join(data_dir, "library.db")
        self.device = device or "local"
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS rows (row INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE NOT NULL, tab TEXT NOT NULL, rec TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        self.rows = {}       # uid -> {"row", "tab", "f": {field: value}, "ft": {field: [t, device]}, "del": t}
        self.by_row = {}
        for row, uid, tab, rec in self.db.execute("SELECT row, uid, tab, rec FROM rows"):
            r = json.loads(rec)
            r.update(row=row, tab=tab)
            self.rows[uid] = r
            self.by_row[row] = uid
        self.meta = {k: json.loads(v) for k, v in self.db.execute("SELECT k, v FROM meta")}
        self.headers = {}     # the page asks for these before an edit (ScriptClient did); kept for the same calls
        self.on_change = None
        self.version = 0      # goes up with every change, local or merged in

    # ---------- plumbing ----------
    @property
    def ready(self):
        return bool(self.meta.get("imported")) or any(True for _ in self.rows)

    def _save_row(self, uid):
        r = self.rows[uid]
        rec = json.dumps({"f": r["f"], "ft": r["ft"], "del": r.get("del", 0)}, ensure_ascii=False, separators=(",", ":"))
        if r.get("row"):
            self.db.execute("UPDATE rows SET rec=? WHERE row=?", (rec, r["row"]))
        else:
            cur = self.db.execute("INSERT INTO rows (uid, tab, rec) VALUES (?, ?, ?)", (uid, r["tab"], rec))
            r["row"] = cur.lastrowid
            self.by_row[r["row"]] = uid

    def set_meta(self, k, v, local=False):
        """Ranking, dropdown lists and the sheet's title. Shared ones carry their time so the newest wins everywhere."""
        if not local:
            v = {"v": v, "t": _now(), "d": self.device}
        self.meta[k] = v
        self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))

    def log(self):
        """Every device's sessions together: [[day, game, minutes, via, started], …]."""
        out = []
        for k, m in self.meta.items():
            if k.startswith(LOG) and isinstance(m, dict) and isinstance(m.get("v"), list):
                out += m["v"]
        return out

    def log_add(self, day, game, minutes, via, start=0):
        with self.lock:
            mine = list(self.shared(LOG + self.device, []) or [])
            mine.append([day, str(game)[:300], round(min(float(minutes), 24 * 60), 1), str(via)[:40], int(start or 0)])
            self.set_meta(LOG + self.device, mine[-LOG_MAX:])
        self._changed()

    def shared(self, k, default=None):
        m = self.meta.get(k)
        return m.get("v", default) if isinstance(m, dict) and "t" in m else default

    def _changed(self, local=True):
        self.version += 1
        if local and self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    @staticmethod
    def alive(r):
        last = max((t[0] for t in r["ft"].values()), default=0)
        return not r.get("del") or last > r["del"]

    def _live(self, tab):
        out = [r for r in self.rows.values() if r["tab"] == tab and self.alive(r)]
        out.sort(key=lambda r: (float(r["f"].get("_pos") or 0), r["row"]))
        return out

    def _find(self, tab, row, name):
        """By row number, checked against the name; by name when the row moved (same as the sheet's script did)."""
        uid = self.by_row.get(int(row or 0))
        name = (name or "").strip()
        if uid:
            r = self.rows[uid]
            if r["tab"] == tab and self.alive(r) and (not name or r["f"].get(FIRST[tab], "").strip() == name):
                return uid
        if name:
            for r in self._live(tab):
                if r["f"].get(FIRST[tab], "").strip() == name:
                    return self.by_row[r["row"]]
        raise LookupError(f'Couldn\'t find "{name}". Sync and try again.')

    # ---------- the sheet's formulas ----------
    def _stamp(self, tab, f, ft, before, force, t):
        if tab == "games" and f.get("status") == "Playing" and not f.get("_started") and "_started" not in force:
            f["_started"], ft["_started"] = today(), [t, self.device]
        for stab, date, by, when in STAMPS:
            if stab != tab or date in force:
                continue
            on = (f.get(by, "") == when)
            was_on = (before.get(by, "") == when)
            if on and not f.get(date):
                f[date] = today()
                ft[date] = [t, self.device]
                f.pop("_m_" + date, None)
            elif not on and was_on and f.get(date) and not f.get("_m_" + date):
                f[date] = ""                  # the formula empties the date when the status moves on
                ft[date] = [t, self.device]

    def _write(self, uid, tab, values, force=(), t=None):
        t = t or _now()
        r = self.rows[uid]
        f, ft = r["f"], r["ft"]
        before = dict(f)
        force = {"_started" if x == "started" else sheet.TABS[tab].get(x, x) for x in force or ()}
        for k, v in values.items():
            k = "_started" if tab == "games" and k == "started" else sheet.norm_header(k) if k not in sheet.TABS[tab] else sheet.TABS[tab][k]
            if k in COMPUTED[tab]:
                continue
            v = cell(v)
            if k in CHECKBOXES[tab]:
                if v not in ("", "TRUE", "FALSE") and not re.fullmatch(r"(?i)true|false", v):
                    raise ValueError(f"{k} is a yes/no box, so it can't hold \"{v}\".")
                v = "TRUE" if v.upper() == "TRUE" else "FALSE"
            if f.get(k, "") != v:
                f[k], ft[k] = v, [t, self.device]
            if k in {d for _, d, _, _ in STAMPS} and k in force:
                f["_m_" + k], ft["_m_" + k] = ("1" if v else ""), [t, self.device]
        self._stamp(tab, f, ft, before, force, t)
        self._grow(tab, values)
        self._save_row(uid)

    def _grow(self, tab, values):
        """A platform Masterlog knows but your list doesn't yet joins the dropdown (the script did this in the sheet)."""
        opts = self.shared("options", {}) or {}
        mine = opts.get(tab) or {}
        changed = False
        for field in sheet.GROW_FIELDS:
            v = cell(values.get(field)).strip()
            header = next((h for h in mine if sheet.norm_header(h) == sheet.TABS[tab].get(field)), None)
            if v and header and isinstance(mine[header], list) and v not in mine[header]:
                mine[header] = mine[header] + [v]
                changed = True
        if changed:
            opts[tab] = mine
            self.set_meta("options", opts)

    # ---------- what the page calls (the same calls the sheet's script answered) ----------
    def read(self):
        with self.lock:
            out = {"title": self.shared("title", "") or ""}
            games = self._live("games")
            plays = self._live("plays")
            completed = {}
            for g in games:
                completed.setdefault(g["f"].get("game", "").strip(), g["f"].get("status") == "Completed")
            finished = {}
            for p in plays:
                if p["f"].get("finished") == "TRUE":
                    finished.setdefault(p["f"].get("game", "").strip(), []).append(p["f"].get("platform", ""))
            opts = self.shared("options", {}) or {}
            for tab, rows, parse in (("games", games, sheet.parse_games), ("plays", plays, sheet.parse_playthroughs),
                                     ("books", self._live("books"), sheet.parse_books)):
                headers = list(HEADERS[tab])
                extra = []
                for r in rows:
                    for k in r["f"]:
                        if not k.startswith("_") and k not in extra and k not in (sheet.norm_header(h) for h in headers):
                            extra.append(k)
                headers += extra
                keys = [sheet.norm_header(h) for h in headers]
                seen = {}
                table = []
                for r in rows:
                    f = dict(r["f"])
                    name = f.get(FIRST[tab], "").strip()
                    if tab == "games":
                        n = (1 if f.get("status") == "Completed" else 0) + len(finished.get(name, []))
                        f["runs"] = str(n) if name else ""
                        if n:
                            plats = ([f.get("platform", "")] if f.get("status") == "Completed" else []) + finished.get(name, [])
                            f["beaten on"] = ", ".join(dict.fromkeys(p for p in plats if p))
                    elif tab == "plays" and name:
                        seen[name] = seen.get(name, 0) + 1
                        f["run"] = str(seen[name] + (1 if completed.get(name) else 0))
                    table.append((r["row"], [f.get(k, "") for k in keys]))
                self.headers[tab] = headers
                out[tab] = parse(headers, table)
                if tab == "games":
                    for g, r in zip(out[tab], rows):
                        g["started"] = r["f"].get("_started") or None
                tab_opts = {**FALLBACK_OPTIONS.get(tab, {}), **(opts.get(tab) or {})}
                out[tab + "_options"] = sheet.options_for(tab, tab_opts)
            out["ranking"] = [{"rank": i + 1, "game": n} for i, n in enumerate(self.shared("ranking", []) or [])]
            return out

    def update(self, tab, row, name, changes, force=None):
        with self.lock:
            uid = self._find(tab, row, name)
            new = cell((changes or {}).get("name")).strip() if "name" in (changes or {}) else None
            if new == "":
                raise ValueError("A name is required.")
            self._write(uid, tab, changes or {}, force or ())
            self._changed()
            return {"ok": True, "row": self.rows[uid]["row"], "skipped": []}

    def add(self, tab, values, finished_unknown=False, force=None, uid=None):
        with self.lock:
            name = cell((values or {}).get("name") or (values or {}).get("game")).strip()
            if not name:
                raise ValueError("A name is required.")
            if tab != "plays" and any(r["f"].get(FIRST[tab], "").strip().lower() == name.lower() for r in self._live(tab)):
                raise DuplicateError(f'"{name}" is already in your {"books" if tab == "books" else "games"}.')
            if sum(1 for _ in self.rows) >= MAX_ROWS:
                raise ValueError("That's more rows than Masterlog keeps.")
            uid = uid or uuid.uuid4().hex[:20]
            t = _now()
            last = max((float(r["f"].get("_pos") or 0) for r in self._live(tab)), default=0)
            self.rows[uid] = {"tab": tab, "f": {"_pos": cell(last + 1)}, "ft": {"_pos": [t, self.device]}, "del": 0, "row": None}
            vals = dict(values)
            if finished_unknown and tab == "games":
                vals["completed"] = "unknown date"
                force = list(force or []) + ["completed"]
            self._write(uid, tab, vals, force or (), t)
            self._changed()
            return {"ok": True, "row": self.rows[uid]["row"], "skipped": []}

    def delete(self, tab, row, name):
        with self.lock:
            uid = self._find(tab, row, name)
            self.rows[uid]["del"] = _now()
            self._save_row(uid)
            self._changed()
            return {"ok": True, "deleted": {"tab": tab, "uid": uid}}

    def restore(self, deleted):
        with self.lock:
            uid = (deleted or {}).get("uid")
            r = self.rows.get(uid)
            if not r:
                raise ValueError("Nothing to put back.")
            t = _now()
            r["del"] = 0
            for k in r["ft"]:
                r["ft"][k] = [t, self.device]     # newer than the delete, on every device
            self._save_row(uid)
            self._changed()
            return {"ok": True, "row": r["row"]}

    def rank(self, names):
        with self.lock:
            self.set_meta("ranking", [n.strip() for n in names if (n or "").strip()])
            self._changed()
            return {"ok": True, "count": len(names)}

    # ---------- the one-time import from your sheet ----------
    def import_sheet(self, raw, ranking=None, title="", options=None):
        """raw: {tab: (headers, [(sheet_row, values)])} as the sheet has them. Rows already here are left alone."""
        with self.lock:
            t = _now()
            n = 0
            self.db.execute("BEGIN")
            try:
                for tab, (headers, rows) in raw.items():
                    keys = [sheet.norm_header(h) for h in headers]
                    for pos, (sheet_row, values) in enumerate(rows):
                        name = str(values[0]).strip() if values else ""
                        if not name:
                            continue
                        uid = import_uid(tab, sheet_row, name)
                        if uid in self.rows:
                            continue
                        f = {"_pos": str(pos + 1)}
                        for k, v in zip(keys, values):
                            if k and k not in COMPUTED[tab] and str(v).strip() != "":
                                f[k] = str(v)[:MAX_TEXT]
                        for stab, date, by, when in STAMPS:      # a date kept after the status moved on was typed in
                            if stab == tab and f.get(date) and f.get(by, "") != when:
                                f["_m_" + date] = "1"
                        self.rows[uid] = {"tab": tab, "f": f, "ft": {k: [0, "sheet"] for k in f}, "del": 0, "row": None}
                        self._save_row(uid)
                        n += 1
                # the sheet's copies count as oldest of all, so any edit made on a 2.1 device wins over them
                for k, v in (("ranking", ranking), ("title", title), ("options", options)):
                    if v and self.shared(k) is None:
                        self.meta[k] = {"v": v, "t": 0, "d": "sheet"}
                        self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(self.meta[k], ensure_ascii=False)))
                self.set_meta("imported", {"t": t, "rows": n}, local=True)
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            self._changed()
            return n

    # ---------- keeping devices in step (cloud.py) ----------
    def snapshot(self):
        with self.lock:
            rows = [{"u": uid, "tab": r["tab"], "f": dict(r["f"]), "ft": dict(r["ft"]), "del": r.get("del", 0)} for uid, r in self.rows.items()]
            meta = {k: v for k, v in self.meta.items() if (k in ("ranking", "options", "title", "epoch") or k.startswith(LOG)) and isinstance(v, dict) and "t" in v}
            return {"rows": rows, "meta": meta}

    def merge(self, snap):
        """Takes another device's copy in, field by field. Returns how many rows changed here."""
        changed = 0
        sm = snap.get("meta") if isinstance(snap.get("meta"), dict) else {}
        theirs, mine_e = _epoch(sm.get("epoch")), _epoch(self.meta.get("epoch"))
        if theirs < mine_e:
            return 0          # that device hasn't taken the library you chose yet: what it sends is from before
        if theirs > mine_e:
            return self._adopt(snap)
        with self.lock:
            self.db.execute("BEGIN")
            try:
                for item in valid_rows(snap.get("rows")):
                    uid = item["u"]
                    mine = self.rows.get(uid)
                    if mine is None:
                        self.rows[uid] = {"tab": item["tab"], "f": dict(item["f"]), "ft": dict(item["ft"]), "del": item["del"], "row": None}
                        self._save_row(uid)
                        changed += 1
                        continue
                    if mine["tab"] != item["tab"]:
                        continue
                    hit = False
                    for k, tt in item["ft"].items():
                        cur = mine["ft"].get(k)
                        if cur is None or (tt[0], str(tt[1])) > (cur[0], str(cur[1])):
                            if mine["f"].get(k) != item["f"].get(k, "") or cur != tt:
                                mine["f"][k] = item["f"].get(k, "")
                                mine["ft"][k] = tt
                                hit = True
                    if item["del"] > (mine.get("del") or 0):
                        mine["del"] = item["del"]
                        hit = True
                    if hit:
                        self._save_row(uid)
                        changed += 1
                for k, m in (snap.get("meta") or {}).items():
                    if k not in ("ranking", "options", "title") and not k.startswith(LOG) or not isinstance(m, dict):
                        continue
                    if k == LOG + self.device:
                        continue                 # this device's own play log is only ever written here
                    cur = self.meta.get(k)
                    if not isinstance(cur, dict) or "t" not in cur or (m.get("t", 0), str(m.get("d", ""))) > (cur["t"], str(cur.get("d", ""))):
                        if valid_meta(k, m.get("v")):
                            self.meta[k] = {"v": m["v"], "t": int(m.get("t") or 0), "d": str(m.get("d", ""))[:40]}
                            self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(self.meta[k], ensure_ascii=False)))
                            changed += 1
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        if changed:
            self._changed(local=False)
        return changed

    # ---------- "Use this device's library everywhere" ----------
    def take_over(self):
        """This device's library becomes everyone's: every field stamped now, and a new library "epoch" that
        tells the other devices to swap theirs for this one (their own rows go, after a snapshot)."""
        with self.lock:
            t = _now()
            self.db.execute("BEGIN")
            try:
                for uid, r in self.rows.items():
                    if self.alive(r):
                        for k in r["f"]:
                            r["ft"][k] = [t, self.device]
                    else:
                        r["del"] = t + 1
                    self._save_row(uid)
                for k in ("ranking", "options", "title"):
                    if isinstance(self.meta.get(k), dict) and "t" in self.meta[k]:
                        self.set_meta(k, self.meta[k].get("v"))
                self.set_meta("epoch", {"id": uuid.uuid4().hex, "from": self.device})
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        self._changed()
        return {"ok": True, "rows": sum(1 for r in self.rows.values() if self.alive(r))}

    def _adopt(self, snap):
        """Another device's library was chosen for everyone: this one is swapped for it (a snapshot of what was
        here is kept first, so nothing is lost for good)."""
        m = snap["meta"]["epoch"]
        if not valid_meta("epoch", m.get("v")) or not isinstance(snap.get("rows"), list):
            return 0
        try:
            import snapshots
            snapshots.save(os.path.dirname(self.path), self.snapshot(), "before-swap-" + time.strftime("%Y-%m-%d-%H%M"))
        except Exception:
            pass
        theirs = {item["u"]: item for item in valid_rows(snap.get("rows"))}
        with self.lock:
            self.db.execute("BEGIN")
            try:
                for uid, r in self.rows.items():
                    if uid not in theirs and (self.alive(r) or not r.get("del")):
                        r["del"] = max([int(m.get("t") or 0)] + [x[0] for x in r["ft"].values()]) + 1
                        self._save_row(uid)
                for uid, item in theirs.items():
                    r = self.rows.get(uid)
                    if r is None:
                        r = self.rows[uid] = {"tab": item["tab"], "f": {}, "ft": {}, "del": 0, "row": None}
                    elif r["tab"] != item["tab"]:
                        continue
                    r["f"], r["ft"], r["del"] = dict(item["f"]), dict(item["ft"]), item["del"]
                    self._save_row(uid)
                for k, v in snap["meta"].items():
                    if (k in ("ranking", "options", "title") or k.startswith(LOG)) and k != LOG + self.device \
                            and isinstance(v, dict) and valid_meta(k, v.get("v")):
                        self.meta[k] = {"v": v["v"], "t": int(v.get("t") or 0), "d": str(v.get("d", ""))[:40]}
                        self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, json.dumps(self.meta[k], ensure_ascii=False)))
                self.meta["epoch"] = {"v": m["v"], "t": int(m.get("t") or 0), "d": str(m.get("d", ""))[:40]}
                self.db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", ("epoch", json.dumps(self.meta["epoch"])))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        self._changed()          # sent back up soon, so this device's copy is the chosen library too
        return len(theirs) or 1

    def restore_snapshot(self, snap):
        """Back to a snapshot, as a new edit (so it wins on every device): its rows come back as they were,
        rows added since are removed."""
        with self.lock:
            t = _now()
            keep = {}
            for item in valid_rows(snap.get("rows")):
                if item["del"] and max((x[0] for x in item["ft"].values()), default=0) <= item["del"]:
                    continue
                keep[item["u"]] = item
            self.db.execute("BEGIN")
            try:
                for uid, r in list(self.rows.items()):
                    if uid not in keep and self.alive(r):
                        r["del"] = t
                        self._save_row(uid)
                for uid, item in keep.items():
                    r = self.rows.get(uid)
                    if r is None:
                        r = self.rows[uid] = {"tab": item["tab"], "f": {}, "ft": {}, "del": 0, "row": None}
                    for k in set(r["f"]) | set(item["f"]):
                        r["f"][k] = item["f"].get(k, "")
                        r["ft"][k] = [t, self.device]
                    r["del"] = 0
                    self._save_row(uid)
                for k, m in (snap.get("meta") or {}).items():
                    if k in ("ranking", "options") and isinstance(m, dict) and valid_meta(k, m.get("v")):
                        self.set_meta(k, m["v"])
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            self._changed()
            return len(keep)

    def table(self, tab):
        """A tab as the sheet lays it out (Export to sheet): headers and each row's values, formulas left out."""
        with self.lock:
            headers = [h for h in HEADERS[tab] if sheet.norm_header(h) not in COMPUTED[tab]]
            keys = [sheet.norm_header(h) for h in headers]
            return headers, [[r["f"].get(k, "") for k in keys] for r in self._live(tab)]


# ---------- checking what another device sent before it touches your data ----------
_FIELD = re.compile(r"^[a-z0-9%_ ]{1,40}$")


def valid_rows(rows):
    if not isinstance(rows, list):
        return
    for item in rows[:MAX_ROWS]:
        if not isinstance(item, dict):
            continue
        uid, tab, f, ft, d = item.get("u"), item.get("tab"), item.get("f"), item.get("ft"), item.get("del", 0)
        if not (isinstance(uid, str) and re.fullmatch(r"[0-9a-f]{8,40}", uid) and tab in TABS and isinstance(f, dict) and isinstance(ft, dict)):
            continue
        if not isinstance(d, int) or d < 0:
            d = 0
        clean_f, clean_ft = {}, {}
        for k, tt in list(ft.items())[:80]:
            v = f.get(k, "")
            if not (isinstance(k, str) and _FIELD.match(k) and isinstance(v, str) and isinstance(tt, list) and len(tt) == 2
                    and isinstance(tt[0], int) and tt[0] >= 0 and isinstance(tt[1], str)):
                continue
            clean_f[k], clean_ft[k] = v[:MAX_TEXT], [tt[0], tt[1][:40]]
        yield {"u": uid, "tab": tab, "f": clean_f, "ft": clean_ft, "del": d}


def _epoch(m):
    """Which "library everywhere" choice a copy belongs to, comparable: (time, device)."""
    return (int(m.get("t") or 0), str(m.get("d", ""))) if isinstance(m, dict) and isinstance(m.get("t"), int) else (0, "")


def valid_meta(k, v):
    if k == "epoch":
        return isinstance(v, dict) and isinstance(v.get("id"), str) and len(v["id"]) <= 40 and isinstance(v.get("from"), str) and len(v["from"]) <= 40
    if isinstance(k, str) and k.startswith(LOG):
        return (len(k) <= 60 and isinstance(v, list) and len(v) <= LOG_MAX and all(
            isinstance(e, list) and len(e) == 5 and isinstance(e[0], str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", e[0])
            and isinstance(e[1], str) and 0 < len(e[1]) <= 300 and isinstance(e[2], (int, float)) and 0 < e[2] <= 24 * 60
            and isinstance(e[3], str) and len(e[3]) <= 40 and isinstance(e[4], int) and e[4] >= 0 for e in v))
    if k == "ranking":
        return isinstance(v, list) and len(v) <= 2000 and all(isinstance(x, str) and len(x) <= 300 for x in v)
    if k == "title":
        return isinstance(v, str) and len(v) <= 300
    if k == "options":
        if not isinstance(v, dict):
            return False
        for tab, opts in v.items():
            if tab not in TABS or not isinstance(opts, dict):
                return False
            for h, vals in opts.items():
                if not isinstance(h, str) or not (vals == "checkbox" or (isinstance(vals, list) and len(vals) <= 500 and all(isinstance(x, str) and len(x) <= 200 for x in vals))):
                    return False
        return True
    return False


def raw_from_script(client):
    """The sheet as the connection script returns it, for the import (headers, rows and dropdown lists)."""
    out = client._call(body={"action": "read", "key": client.key}, timeout=120)
    raw, options = {}, {}
    for tab in TABS:
        t = out.get(tab)
        if not t:
            continue
        raw[tab] = (t["headers"], [(r["row"], r["values"]) for r in t["rows"]])
        options[tab] = {h: v for h, v in (t.get("options") or {}).items() if v}
    ranking = [r.get("game") for r in (out.get("ranking") or []) if r.get("game")] if out.get("ranking") is not None else None
    return raw, ranking, out.get("title", ""), options


def raw_from_csv(link):
    raw = {}
    for tab, gid in (("games", sheet.GAMES_GID), ("plays", sheet.PLAYTHROUGHS_GID), ("books", sheet.BOOKS_GID)):
        try:
            header, rows = sheet._table(sheet.fetch_csv(sheet.csv_url(link, gid)))
            raw[tab] = (header, rows)
        except Exception:
            if tab == "games":
                raise
    return raw
