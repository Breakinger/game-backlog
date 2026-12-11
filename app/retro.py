"""Retro Bay (2.4): your PS2 and PS1 games on the PS2's own drive, burned copies of your own discs, a sharper picture
(GSM), save backups, and a check that a copy of your disc is perfect.

Masterlog only works with discs and files you already have. It never downloads a game, a BIOS or Sony's PS1 emulator
file, and it never changes the image you give it (a burn patches a temporary copy).

  The drive    Open PS2 Loader (OPL) reads a FAT32 or exFAT drive (a USB stick, an SD card in an MX4SIO, or the
               internal hard drive formatted exFAT) laid out as DVD/ CD/ ART/ CFG/ CHT/ VMC/ APPS/ POPS/.
               Games are named the old way, "SLUS_203.12.Title.iso", which every OPL version reads.
  Covers       ART/<SLUS_203.12>_COV.png, 140 x 200, from the cover Masterlog already shows.
  Picture      OPL's own per-game GSM settings in CFG/<SLUS_203.12>.cfg ($GSMSource, $EnableGSM, $GSMVMode).
  Widescreen   OPL's cheat engine with CHT/<SLUS_203.12>.cht, from the PS2-Widescreen project's OPL cheats.
  Burning      Windows' own disc burner (IMAPI2) through PowerShell. PS2 DVD games get the ESR patch (from esrtool,
               MIT licence) so FreeMcBoot can start them with ESR.
  PS1          A BIN/CUE becomes a POPStarter .VCD (the layout cue2pops writes), or goes to EmuDeck's psx folder.
  Rip check    The copy's MD5 against Redump's list of perfect dumps (just the list of checksums).
"""
import base64
import binascii
import hashlib
import io
import json
import os
import re
import shutil
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from art import _norm, same_title

WIN = sys.platform == "win32"
SECTOR = 2048
RAW = 2352
UA = {"User-Agent": "Masterlog (personal game library app)"}
GB = 1024 ** 3
FAT32_MAX = 4 * GB - 1

OPL_DIRS = ("DVD", "CD", "ART", "CFG", "CHT", "VMC", "APPS", "POPS")
# OPL's GSM video modes ($GSMVMode is the index in this list), the ones that make sense on a TV
GSM_MODES = {0: "NTSC", 2: "PAL", 4: "PAL 60 Hz", 8: "480p", 9: "576p", 10: "720p", 11: "1080i"}
# what "Try another" cycles through for a game: 480p is the safest on TVs and converters, then 576p, 1080i, 720p
GSM_ORDER = [8, 9, 11, 10]


class RetroError(Exception):
    """Something the person can fix, said plainly."""


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- disc images ----------------------------------------
class Image:
    """Reads 2048-byte sectors from an .iso (cooked) or a .bin (raw 2352-byte sectors, MODE1 or MODE2)."""

    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.size = os.fstat(self.f.fileno()).st_size if not path.startswith("\\\\.\\") else 0
        head = self.f.read(16)
        self.f.seek(0)
        self.step, self.skip = SECTOR, 0
        if head[:12] == b"\x00" + b"\xff" * 10 + b"\x00":   # raw sector sync: a .bin
            self.step = RAW
            self.skip = 24 if head[15] == 2 else 16

    def sector(self, lba, count=1):
        out = b""
        for i in range(count):
            self.f.seek((lba + i) * self.step + self.skip)
            out += self.f.read(SECTOR)
        return out

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _both32(b, off):
    return struct.unpack_from("<I", b, off)[0]


def _records(img, lba, length):
    """The entries of one ISO 9660 directory: (name, lba, size, is_dir)."""
    data = img.sector(lba, max(1, (length + SECTOR - 1) // SECTOR))
    out, i = [], 0
    while i < len(data):
        n = data[i]
        if n == 0:                       # records never cross a sector: skip to the next one
            i = (i // SECTOR + 1) * SECTOR
            continue
        rec = data[i:i + n]
        if len(rec) < 34:
            break
        nl = rec[32]
        name = rec[33:33 + nl]
        if name not in (b"\x00", b"\x01"):
            out.append((name.decode("ascii", "replace").split(";")[0], _both32(rec, 2), _both32(rec, 10), bool(rec[25] & 2)))
        i += n
    return out


def read_file(img, name):
    """A file from the root of the image (SYSTEM.CNF), or None."""
    pvd = img.sector(16)
    if pvd[1:6] != b"CD001":
        return None
    root = pvd[156:156 + 34]
    for nm, lba, size, d in _records(img, _both32(root, 2), _both32(root, 10)):
        if not d and nm.upper() == name.upper():
            return img.sector(lba, (size + SECTOR - 1) // SECTOR)[:size]
    return None


SERIAL_RE = re.compile(r"([A-Z]{4})[_-](\d{3})\.?(\d{2})", re.I)


def serial_of(text):
    """'SLUS_203.12' style startup name and 'SLUS-20312' style ID from a SYSTEM.CNF line or a file name."""
    m = SERIAL_RE.search(text or "")
    if not m:
        return None, None
    a, b, c = m.group(1).upper(), m.group(2), m.group(3)
    return f"{a}_{b}.{c}", f"{a}-{b}{c}"


def inspect(path):
    """What a disc image is: PS2 or PS1, its ID, CD or DVD, and whether it has the UDF part ESR needs."""
    path = cue_bin(path) or path
    out = {"path": path, "name": os.path.basename(path), "size": 0, "kind": "unknown", "startup": None, "serial": None,
           "media": None, "udf": False, "label": "", "raw": False, "patched": False}
    try:
        out["size"] = os.path.getsize(path)
    except OSError:
        raise RetroError("That file can't be opened.")
    if path.lower().endswith(".zso"):
        st, se = serial_of(os.path.basename(path))
        out.update({"kind": "ps2", "startup": st, "serial": se, "media": "DVD" if out["size"] > 700e6 else "CD"})
        return out
    with Image(path) as img:
        out["raw"] = img.step == RAW
        pvd = img.sector(16)
        if pvd[1:6] != b"CD001":
            raise RetroError("That isn't a disc image Masterlog can read. Use an .iso, or a .bin with its .cue.")
        out["label"] = pvd[40:72].decode("ascii", "replace").strip()
        cnf = (read_file(img, "SYSTEM.CNF") or b"").decode("ascii", "replace")
        boot2 = re.search(r"BOOT2\s*=\s*\S*?([A-Z]{4}_\d{3}\.\d{2})", cnf, re.I)
        boot1 = re.search(r"BOOT\s*=\s*\S*?([A-Z]{4}_\d{3}\.\d{2})", cnf, re.I)
        if boot2:
            out["kind"] = "ps2"
            out["startup"], out["serial"] = serial_of(boot2.group(1))
        elif boot1 or out["raw"]:
            out["kind"] = "ps1"
            if boot1:
                out["startup"], out["serial"] = serial_of(boot1.group(1))
        if not out["raw"]:
            img.f.seek(32768)
            head = img.f.read(SECTOR * 64)
            out["udf"] = any(head[SECTOR * i + 1:SECTOR * i + 4] == b"NSR" for i in range(1, 64))
            out["patched"] = _esr_patched(img)
    if out["kind"] == "ps2":
        out["media"] = "DVD" if out["udf"] or out["size"] > 750e6 else "CD"
    return out


def cue_bin(path):
    """For a .cue, the .bin it names (one file only)."""
    if not path.lower().endswith(".cue"):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            files = re.findall(r'FILE\s+"?([^"\r\n]+?)"?\s+BINARY', f.read(), re.I)
    except OSError:
        return None
    if len(files) != 1:
        return None
    b = os.path.join(os.path.dirname(path), files[0])
    return b if os.path.exists(b) else None


# ---------------------------------------------------------------- game names --------------------------------------------
class GameIndex:
    """PS2 disc IDs to names (PCSX2's GameIndex), fetched once and kept for 30 days. Also PCSX2's own compatibility."""
    URL = "https://raw.githubusercontent.com/PCSX2/pcsx2/master/bin/resources/GameIndex.yaml"

    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "retro", "ps2_names.json")
        self.lock = threading.Lock()
        self.map = None

    def _load(self):
        if self.map is not None:
            return self.map
        with self.lock:
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                if time.time() - d.get("t", 0) < 30 * 86400:
                    self.map = d["map"]
                    return self.map
            except Exception:
                d = None
            try:
                self.map = parse_gameindex(_get(self.URL, 60).decode("utf-8", "replace"))
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump({"t": time.time(), "map": self.map}, f)
            except Exception:
                self.map = (d or {}).get("map") or {}
            return self.map

    def get(self, serial):
        if not serial:
            return None
        return self._load().get(serial.upper())


def parse_gameindex(text):
    """The few fields we need from GameIndex.yaml, without a YAML library: name (English when given), region, compat."""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^([A-Z]{4}-\d{5}):\s*$", line)
        if m:
            cur = out.setdefault(m.group(1), {})
            continue
        if cur is None or not line.startswith("  ") or line.startswith("    "):
            continue
        k, _, v = line.strip().partition(":")
        v = v.strip().split(" #")[0].strip().strip('"')
        if k in ("name", "name-en") and v:
            if k == "name-en" or "name" not in cur:
                cur["name"] = v
        elif k == "region":
            cur["region"] = v
        elif k == "compat" and v.isdigit():
            cur["compat"] = int(v)
    return out


def clean_title(name):
    """'Devil May Cry 2 [Disc 1 of 2]' -> 'Devil May Cry 2', for matching to your library."""
    s = re.sub(r"\s*[\[(](disc|disk|cd)\s*\d.*?[\])]", "", name or "", flags=re.I)
    s = re.sub(r"\s*[\[(](usa|europe|japan|pal|ntsc[^)\]]*|en,[^)\]]*|rev \d+|v\d[^)\]]*)[\])]", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" -_.")


def match_library(title, library):
    """The library name a disc title belongs to, or None."""
    t = clean_title(title)
    if not t:
        return None
    for n in library:
        if same_title(t, n):
            return n
    return None


def safe_name(title, limit=32):
    """A file name every FAT drive and every OPL version accepts."""
    s = re.sub(r"[^A-Za-z0-9 ,'&!+\-()]", "", clean_title(title).replace(":", " -")).strip()
    s = re.sub(r"\s+", " ", s)[:limit].strip()
    return s or "Game"


# ---------------------------------------------------------------- drives ------------------------------------------------
def _win_volumes():
    import ctypes
    k = ctypes.windll.kernel32
    mask, out = k.GetLogicalDrives(), []
    sysdrive = (os.environ.get("SystemDrive") or "C:").upper()[:1]
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        root = f"{letter}:\\"
        kind = k.GetDriveTypeW(root)
        if kind not in (2, 3, 5):      # removable, fixed, optical
            continue
        label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        has = k.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261)
        out.append({"root": root, "letter": letter, "optical": kind == 5, "system": letter == sysdrive,
                    "removable": kind == 2, "label": label.value if has else "", "fs": fs.value.upper() if has else "",
                    "ready": bool(has)})
    return out


def _linux_volumes():
    out = []
    try:
        with open("/proc/mounts", encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        dev, mnt, fs = parts[0], parts[1].replace("\\040", " "), parts[2].lower()
        if fs not in ("vfat", "exfat", "fuseblk", "msdos", "ntfs", "ntfs3"):
            continue
        if not (mnt.startswith(("/run/media/", "/media/", "/mnt/"))):
            continue
        out.append({"root": mnt.rstrip("/") + "/", "letter": "", "optical": False, "system": False, "removable": True,
                    "label": os.path.basename(mnt.rstrip("/")), "fs": {"vfat": "FAT32", "msdos": "FAT32"}.get(fs, fs.upper()),
                    "ready": True, "dev": dev})
    for dev in sorted(p for p in os.listdir("/dev") if re.match(r"sr\d+$", p)) if os.path.isdir("/dev") else []:
        out.append({"root": f"/dev/{dev}", "letter": "", "optical": True, "system": False, "removable": True, "label": dev,
                    "fs": "", "ready": True})
    return out


def volumes():
    try:
        return _win_volumes() if WIN else _linux_volumes()
    except Exception:
        return []


def space(root):
    try:
        u = shutil.disk_usage(root)
        return {"total": u.total, "free": u.free}
    except OSError:
        return {"total": 0, "free": 0}


def is_opl(root):
    try:
        names = {n.upper() for n in os.listdir(root)}
    except OSError:
        return False
    return bool(names & {"DVD", "CD"}) or ({"ART", "CFG"} <= names)


def drives():
    """Drives that could be the PS2's: any FAT32 or exFAT drive that isn't Windows' own, with OPL folders marked."""
    out = []
    for v in volumes():
        if v["optical"] or v["system"] or not v["ready"]:
            continue
        sp = space(v["root"])
        out.append({**v, **sp, "opl": is_opl(v["root"]), "ok_fs": v["fs"] in ("FAT32", "EXFAT", "FAT")})
    out.sort(key=lambda d: (not d["opl"], not d["ok_fs"], d["root"]))
    return out


def optical_drives():
    return [{"root": v["root"], "letter": v["letter"], "label": v["label"], "has_disc": bool(v["fs"]) or not WIN}
            for v in volumes() if v["optical"]]


def _dir(root, name):
    """The OPL folder on the drive, whatever its case; made when missing."""
    try:
        for n in os.listdir(root):
            if n.upper() == name and os.path.isdir(os.path.join(root, n)):
                return os.path.join(root, n)
    except OSError:
        pass
    p = os.path.join(root, name)
    os.makedirs(p, exist_ok=True)
    return p


def _find_dir(root, name):
    try:
        for n in os.listdir(root):
            if n.upper() == name and os.path.isdir(os.path.join(root, n)):
                return os.path.join(root, n)
    except OSError:
        pass
    return None


def scan_drive(root, names=None, library=()):
    """Everything on a PS2 drive: games (with cover, picture and widescreen settings), PS1 games, memory cards."""
    games = []
    for media in ("DVD", "CD"):
        d = _find_dir(root, media)
        if not d:
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.lower().endswith((".iso", ".zso")) or fn.startswith("._"):
                continue
            p = os.path.join(d, fn)
            st, se = serial_of(fn[:12])
            title = fn[12:-4] if st and fn[11:12] == "." else fn[:-4]
            if not st:
                try:
                    info = inspect(p)
                    st, se = info["startup"], info["serial"]
                except Exception:
                    pass
            nm = (names.get(se) if names and se else None) or {}
            title = title or nm.get("name") or fn
            games.append({"file": fn, "path": p, "media": media, "startup": st, "serial": se, "title": title,
                          "size": os.path.getsize(p), "library": match_library(nm.get("name") or title, library),
                          "cover": bool(st and os.path.exists(os.path.join(_find_dir(root, "ART") or "", f"{st}_COV.png"))),
                          "cfg": read_cfg(root, st) if st else {}, "cheats": bool(st and _find_cht(root, st))})
    ps1 = []
    pd = _find_dir(root, "POPS")
    if pd:
        for fn in sorted(os.listdir(pd)):
            if fn.upper().endswith(".VCD"):
                title = fn[:-4]
                ps1.append({"file": fn, "title": title, "size": os.path.getsize(os.path.join(pd, fn)),
                            "library": match_library(title, library), "flags": sorted(ps1_flags(root, title))})
    vmc = []
    vd = _find_dir(root, "VMC")
    if vd:
        vmc = [fn for fn in sorted(os.listdir(vd)) if fn.lower().endswith(".bin")]
    pops_ready = bool(pd and os.path.exists(os.path.join(pd, "POPS_IOX.PAK")) and os.path.exists(os.path.join(pd, "POPSTARTER.ELF")))
    return {"root": root, "games": games, "ps1": ps1, "vmc": vmc, "pops_ready": pops_ready, **space(root)}


# ---------------------------------------------------------------- jobs (long copies, rips, burns) --------------------
class Job:
    def __init__(self, kind, title):
        self.id = f"{kind}{int(time.time() * 1000) % 10 ** 9}"
        self.kind, self.title = kind, title
        self.done = self.total = 0
        self.step = "Starting"
        self.state = "running"     # running, ok, error, cancelled
        self.error = self.result = None
        self.cancel = False
        self.t0 = time.time()

    def view(self):
        el = time.time() - self.t0
        left = None
        if self.total and self.done and self.state == "running":
            left = max(0, el / self.done * (self.total - self.done))
        return {"id": self.id, "kind": self.kind, "title": self.title, "done": self.done, "total": self.total,
                "pct": round(100 * self.done / self.total, 1) if self.total else None, "step": self.step,
                "state": self.state, "error": self.error, "result": self.result, "left": left}


JOBS = {}


def start(job, fn, *args):
    JOBS[job.id] = job
    for k in [k for k, j in JOBS.items() if j.state != "running" and time.time() - j.t0 > 3600]:
        JOBS.pop(k, None)

    def run():
        try:
            job.result = fn(job, *args)
            job.state = "cancelled" if job.cancel else "ok"
        except RetroError as e:
            job.state, job.error = "error", str(e)
        except OSError as e:
            job.state, job.error = "error", _os_error(e)
        except Exception as e:     # never leave the bar spinning
            job.state, job.error = "error", f"Something went wrong: {e}"
    threading.Thread(target=run, daemon=True, name=f"retro {job.kind}").start()
    return job.view()


def _os_error(e):
    if getattr(e, "errno", None) == 28 or "No space" in str(e):
        return "The drive is full."
    if getattr(e, "errno", None) in (13, 1):
        return "Masterlog isn't allowed to write there. Is the drive locked or read-only?"
    if getattr(e, "errno", None) in (5, 19, 21, 1117, 1167):
        return "The drive stopped answering. Was it unplugged?"
    return f"The drive said: {e.strerror or e}"


def copy_with_progress(job, src, dst, size=None, md5=None):
    """Copies in 4 MB pieces, so the bar moves and Cancel works; a half copy never stays behind."""
    tmp = dst + ".part"
    size = size or os.path.getsize(src)
    job.total = job.total or size
    try:
        with open(src, "rb") as a, open(tmp, "wb") as b:
            while True:
                if job.cancel:
                    raise RetroError("Cancelled.")
                chunk = a.read(4 << 20)
                if not chunk:
                    break
                b.write(chunk)
                if md5:
                    md5.update(chunk)
                job.done += len(chunk)
            b.flush()
            os.fsync(b.fileno())
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- install a PS2 game ----------------------------------
def install_plan(src, root, names=None):
    """Checks before copying: is it a PS2 game, does it fit, can the drive hold a file this big."""
    info = inspect(src)
    if info["kind"] == "ps1":
        raise RetroError("That's a PS1 game. Add it under PS1 games instead.")
    if info["kind"] != "ps2" or not info["startup"]:
        raise RetroError("That doesn't look like a PS2 game: its SYSTEM.CNF names no PS2 program.")
    if info["raw"]:
        raise RetroError("That's a raw .bin. PS2 games go on the drive as .iso files: rip the disc again as an ISO.")
    nm = (names or {}).get(info["serial"]) or {}
    title = clean_title(nm.get("name") or os.path.splitext(info["name"])[0])
    dvol = next((v for v in volumes() if os.path.normcase(v["root"]) == os.path.normcase(root)), {})
    sp = space(root)
    if info["size"] > sp["free"] - 64 * 1024 ** 2:
        raise RetroError(f"Not enough room: the game needs {info['size'] / GB:.1f} GB and the drive has {sp['free'] / GB:.1f} GB free.")
    if dvol.get("fs") in ("FAT32", "FAT") and info["size"] > FAT32_MAX:
        raise RetroError("This game is over 4 GB, and the drive is FAT32, which can't hold files that big. "
                         "Format the drive as exFAT (OPL 1.2 or newer reads it), then add the game again.")
    ext = os.path.splitext(info["path"])[1].lower()
    fn = f"{info['startup']}.{safe_name(title)}{ext if ext in ('.iso', '.zso') else '.iso'}"
    return {**info, "title": title, "file": fn, "dest": os.path.join(root, info["media"], fn), "region": nm.get("region"),
            "compat": nm.get("compat")}


def install(job, root, plan, cover_png=None):
    for d in ("DVD", "CD", "ART", "CFG"):
        _dir(root, d)
    dest = os.path.join(_dir(root, plan["media"]), plan["file"])
    job.step = "Copying to the drive"
    copy_with_progress(job, plan["path"], dest)
    if cover_png:
        job.step = "Adding the cover"
        write_cover(root, plan["startup"], cover_png)
    job.step = "Done"
    return {"file": plan["file"], "title": plan["title"], "startup": plan["startup"], "media": plan["media"]}


def write_cover(root, startup, image_bytes):
    """ART/<startup>_COV.png at OPL's cover size."""
    startup = _st(startup)
    from PIL import Image as PILImage
    im = PILImage.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = im.size
    want = 140 / 200
    if w / h > want:                     # wider than a case: crop the sides
        nw = int(h * want)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    elif w / h < want * 0.92:
        nh = int(w / want)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im = im.resize((140, 200), PILImage.LANCZOS)
    out = os.path.join(_dir(root, "ART"), f"{startup}_COV.png")
    im.save(out, "PNG", optimize=True)
    return out


def remove_game(root, file):
    """Takes a game off the drive (its cover and settings stay, harmless and small)."""
    for media in ("DVD", "CD"):
        d = _find_dir(root, media)
        p = d and os.path.join(d, file)
        if p and os.path.isfile(p) and os.path.dirname(os.path.abspath(p)) == os.path.abspath(d):
            os.remove(p)
            return True
    return False


# ---------------------------------------------------------------- per-game settings (GSM, widescreen) ----------------
_STARTUP = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{2,31}")


def _st(startup):
    """A game's startup name (SLUS_203.12) as it goes into file names on the drive: nothing that could leave the folder."""
    s = str(startup or "")
    if not _STARTUP.fullmatch(s) or ".." in s:
        raise RetroError("Masterlog couldn't read this game's disc ID.")
    return s


def _cfg_path(root, startup):
    return os.path.join(_dir(root, "CFG"), f"{_st(startup)}.cfg")


def read_cfg(root, startup):
    d = _find_dir(root, "CFG")
    p = d and os.path.join(d, f"{_st(startup)}.cfg")
    out = {}
    if p and os.path.exists(p):
        with open(p, encoding="latin-1") as f:
            for line in f:
                k, eq, v = line.rstrip("\r\n").partition("=")
                if eq:
                    out[k] = v
    return out


def write_cfg(root, startup, changes):
    """Merges settings into the game's OPL config, keeping everything else OPL wrote there. None removes a key."""
    cur = read_cfg(root, startup)
    for k, v in changes.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = str(v)
    p = _cfg_path(root, startup)
    tmp = p + ".part"
    with open(tmp, "w", encoding="latin-1", newline="\r\n") as f:
        for k, v in cur.items():
            f.write(f"{k}={v}\n")
    os.replace(tmp, p)
    return cur


def gsm_of(cfg):
    on = cfg.get("$GSMSource") == "1" and cfg.get("$EnableGSM") == "1"
    mode = int(cfg.get("$GSMVMode") or 0) if on else None
    return {"on": on, "mode": mode, "label": GSM_MODES.get(mode, f"Mode {mode}") if on else "Off", "field_fix": cfg.get("$GSMFIELDFix") == "1"}


def set_gsm(root, startup, mode, field_fix=False):
    """mode None turns GSM off for the game (it then follows OPL's global setting, off by default)."""
    if mode is not None and int(mode) not in GSM_MODES:
        raise RetroError("That picture mode isn't one OPL knows.")
    if mode is None:
        return gsm_of(write_cfg(root, startup, {"$GSMSource": None, "$EnableGSM": None, "$GSMVMode": None, "$GSMFIELDFix": None}))
    return gsm_of(write_cfg(root, startup, {"$GSMSource": 1, "$EnableGSM": 1, "$GSMVMode": int(mode), "$GSMFIELDFix": 1 if field_fix else None}))


def next_gsm(mode):
    """'Try another' when the TV shows nothing: the next mode, then off."""
    if mode not in GSM_ORDER:
        return GSM_ORDER[0]
    i = GSM_ORDER.index(mode) + 1
    return GSM_ORDER[i] if i < len(GSM_ORDER) else None


def suggested_gsm(region):
    """480p for NTSC games (every TV and converter takes it); 576p for PAL ones."""
    return 9 if str(region or "").upper().startswith("PAL") else 8


WS_URL = "https://raw.githubusercontent.com/PS2-Widescreen/OPL-Widescreen-Cheats/main/CHT/{}.cht"


def _find_cht(root, startup):
    d = _find_dir(root, "CHT")
    if not d:
        return None
    for fn in os.listdir(d):
        if fn.upper().startswith(startup.upper()) and fn.lower().endswith(".cht"):
            return os.path.join(d, fn)
    return None


def set_widescreen(root, startup, on, fetch=_get):
    """Widescreen through OPL's cheat engine: the game's cheat file from the PS2-Widescreen project, turned on per game."""
    startup = _st(startup)
    if not on:
        write_cfg(root, startup, {"$CheatsSource": None, "$EnableCheat": None, "$CheatMode": None})
        return {"on": False}
    if not _find_cht(root, startup):
        try:
            data = fetch(WS_URL.format(startup))
        except Exception:
            raise RetroError("No widescreen patch is known for this game yet.")
        if not data or b"<html" in data[:200].lower():
            raise RetroError("No widescreen patch is known for this game yet.")
        with open(os.path.join(_dir(root, "CHT"), f"{startup}.cht"), "wb") as f:
            f.write(data)
    write_cfg(root, startup, {"$CheatsSource": 1, "$EnableCheat": 1, "$CheatMode": 0})
    return {"on": True}


# ---------------------------------------------------------------- PS1 picture (POPStarter's CHEATS.TXT) --------------
# POPStarter reads POPS/<game>/CHEATS.TXT: $SMOOTH smooths textures, $480p sends progressive video (not every game),
# $HDTVFIX helps TVs that show green or nothing on component, $WIDESCREEN is its 16:9 hack (3D only, not HUDs).
PS1_FLAGS = ("$SMOOTH", "$480p", "$HDTVFIX", "$WIDESCREEN")


def _ps1_dir(root, title):
    pd = _find_dir(root, "POPS")
    t = str(title or "")
    if not pd or not t or t != os.path.basename(t) or ".." in t or not os.path.isfile(os.path.join(pd, f"{t}.VCD")):
        raise RetroError("That PS1 game isn't on the drive any more.")
    return os.path.join(pd, t)


def ps1_flags(root, title):
    try:
        p = os.path.join(_ps1_dir(root, title), "CHEATS.TXT")
    except RetroError:
        return set()
    if not os.path.exists(p):
        return set()
    with open(p, encoding="ascii", errors="replace") as f:
        lines = {ln.strip() for ln in f}
    return {k for k in PS1_FLAGS if k in lines}


def set_ps1_flags(root, title, changes):
    """Turns POPStarter's picture commands on or off for one game, keeping every other line of its CHEATS.TXT."""
    bad = [k for k in changes if k not in PS1_FLAGS]
    if bad:
        raise RetroError("That isn't a picture setting.")
    d = _ps1_dir(root, title)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "CHEATS.TXT")
    lines = []
    if os.path.exists(p):
        with open(p, encoding="ascii", errors="replace") as f:
            lines = [ln.rstrip("\r\n") for ln in f]
    keep = [ln for ln in lines if ln.strip() not in changes]
    on = [k for k in PS1_FLAGS if changes.get(k, k in {ln.strip() for ln in lines})]
    out = [k for k in on] + [ln for ln in keep if ln.strip() not in PS1_FLAGS]
    if any(out):
        with open(p, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
            f.write("\n".join(out) + "\n")
    elif os.path.exists(p):
        os.remove(p)
    return sorted(ps1_flags(root, title))


def next_ps1_fix(flags):
    """Black screen on a PS1 game: drop 480p first, then try the HDTV fix, then nothing."""
    f = set(flags)
    if "$480p" in f:
        return {"$480p": False}
    return {"$HDTVFIX": "$HDTVFIX" not in f}


# ---------------------------------------------------------------- memory cards (save backups) -------------------------
def backup_saves(root, data_dir, keep=10):
    """Copies the drive's virtual memory cards (VMC/*.bin) and PS1 saves (POPS/<game>/*.VMC) to this PC.
    A new backup is made only when something changed; the last `keep` stay."""
    files = []
    vd = _find_dir(root, "VMC")
    if vd:
        files += [(os.path.join(vd, f), os.path.join("VMC", f)) for f in os.listdir(vd) if f.lower().endswith(".bin")]
    pd = _find_dir(root, "POPS")
    if pd:
        for sub in os.listdir(pd):
            sp = os.path.join(pd, sub)
            if os.path.isdir(sp):
                files += [(os.path.join(sp, f), os.path.join("POPS", sub, f)) for f in os.listdir(sp) if f.upper().endswith(".VMC")]
    base = os.path.join(data_dir, "retro", "saves")
    if not files:
        return {"files": 0, "made": False, "backups": list_backups(data_dir)}
    h = hashlib.sha1()
    for p, rel in sorted(files, key=lambda x: x[1]):
        st = os.stat(p)
        h.update(f"{rel}|{st.st_size}|{int(st.st_mtime)}".encode())
    sig = h.hexdigest()[:16]
    os.makedirs(base, exist_ok=True)
    last = list_backups(data_dir)
    if last and last[0].get("sig") == sig:
        return {"files": len(files), "made": False, "backups": last}
    name = time.strftime("%Y-%m-%d %H-%M")
    zp = os.path.join(base, f"{name}.zip")
    with zipfile.ZipFile(zp + ".part", "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files:
            z.write(p, rel)
        z.writestr("masterlog.json", json.dumps({"sig": sig, "t": time.time(), "drive": root}))
    os.replace(zp + ".part", zp)
    for old in list_backups(data_dir)[keep:]:
        try:
            os.remove(old["path"])
        except OSError:
            pass
    return {"files": len(files), "made": True, "backups": list_backups(data_dir)}


def list_backups(data_dir):
    base = os.path.join(data_dir, "retro", "saves")
    out = []
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base), reverse=True):
            if not fn.endswith(".zip"):
                continue
            p = os.path.join(base, fn)
            sig = ""
            try:
                with zipfile.ZipFile(p) as z:
                    sig = json.loads(z.read("masterlog.json")).get("sig", "")
                    count = len(z.namelist()) - 1
            except Exception:
                count = 0
            out.append({"name": fn[:-4], "path": p, "size": os.path.getsize(p), "files": count, "sig": sig})
    return out


def restore_saves(zip_path, root):
    """Puts a backup's memory cards back on the drive (the drive's current ones are backed up first by the caller)."""
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n == "masterlog.json" or n.endswith("/"):
                continue
            parts = n.replace("\\", "/").split("/")
            if parts[0] not in ("VMC", "POPS") or ".." in parts:
                continue
            dest = os.path.join(root, *parts)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(n) as a, open(dest + ".part", "wb") as b:
                shutil.copyfileobj(a, b)
            os.replace(dest + ".part", dest)
    return True


# ---------------------------------------------------------------- ESR patch (burned PS2 DVDs through FreeMcBoot) -----
# From esrtool (github.com/ali-raheem/esrtool), MIT licence, Copyright (c) 2022 Ali Raheem, after Tatsh's ESR Disc
# Patcher: the 12 sectors ESR expects at sector 128 (zlib + base64 here), and the UDF descriptor changes.
_ESR_DVD_DATA = (
    "eNrtnLFvElEcx3/v4OCORtsmJlDicIODIWg61MR0Qw6QoWJCYa1Ir7GJQqUdXDQdHBzdnByrLg7GP8DGycToxu4f0BiMjkZ97+6d7eFxodhCrv"
    "1+GH6Pd79Hfg9e+r3vLwViCt0iou6zHuOBHsx049r56bTGxxH+EJP2BZdKdTln5Nv3NjrW5qa1atRa6832qkVDopl1s142CxWaCPox16//d4X8"
    "jVcOPs/YBdfMol303fVGa0tMKyxCAAAAwOhyo9BPe9RjDG8HAAAAcCpQuf9f4XH7VZa5vjPqeP6o82xe+S3ZOSd6Ag5PZHTvGQ72DQaNfe8vMr"
    "nrhZxp3LA67aA6HzvWmGK8yq88vlzQbJ+cktfERfH6C7J+ygjLXOxYViFX3Wg0XYOvyCIa6v6aq/K1nTXc4Bv50lLVKLfW2p41ZXV/73DfAAAA"
    "wgzjevqBx9LtlK1pjBL/9qBl3mseu28MmafoIi/q7SbYrfGV5aqd/4nPNPPefNWbn6uZZTsfAAAAAOP1/8953HmXZdEh/L/r4Z/6+v/Z5JWA8S"
    "j+P+nj/3vS/0cn5P/F3mM4OgAAAEKu/2keXyxmmXoI/b84Jv1P++j/N6n/6oT0X+xdx9EBAAAQYkSf/iM5/f8YBff/RT9/7+0FmUdnRF7ck/W3"
    "/3+5XKzYax7y2S9t7xptwJprtZv4QAAAAIAx+f81Hu+8z7K41/+rQf6/F/f1/3NnA8aj+P+Uj///Lv1/fEL+X+w9gaMDAAAg5PovtLn6KMu0I9"
    "D/ZMB4FP2f89H/H1L/tQnq/xSODgAAgBAjevSfyen/6zS4/w8AAACAk4P7c3aX6kslrv5bfZcTNEO/7NsC/18HOoJ/g1cj/d8iPCRTsrWg9NWk"
    "0xBt+vyx3FThXIFQscu2T/Du9mR0/kIk7xNNU5NoPsZndvHhA+g/9B/6D6D/0H8ATg9/AOJN/kc="
)


def _crc16(data):
    crc = 0
    for b in data:
        x = ((crc >> 8) ^ b) & 0xFF
        x ^= x >> 4
        crc = ((crc << 8) ^ (x << 12) ^ (x << 5) ^ x) & 0xFFFF
    return crc


def _esr_patched(img):
    s = img.sector(14)
    return s[25:29] == b"+NSR"


def _patch_lba(sec):
    s = bytearray(sec)
    s[188], s[189] = 128, 0
    n = s[10] | (s[11] << 8)
    struct.pack_into("<H", s, 8, _crc16(bytes(s[16:16 + n])))
    s[4] = (sum(s[0:4]) + sum(s[5:16])) & 0xFF
    return bytes(s)


def esr_patch(path):
    """Patches a copy of a PS2 DVD image in place so ESR starts it. The image you gave stays untouched (caller copies)."""
    with open(path, "r+b") as f:
        f.seek(0)
        head = bytearray(f.read(160 * SECTOR))
        if len(head) < 160 * SECTOR:
            raise RetroError("That image is too small to be a PS2 DVD.")
        if not any(head[32768 + SECTOR * i + 1:32768 + SECTOR * i + 4] == b"NSR" for i in range(1, 64)):
            raise RetroError("This game has no UDF part, so ESR can't start it. ESR only works with PS2 DVD games, not blue-bottom CD games.")
        if head[SECTOR * 14 + 25:SECTOR * 14 + 29] == b"+NSR":
            return False
        sec = lambda n: bytes(head[n * SECTOR:(n + 1) * SECTOR])
        put = lambda n, b: head.__setitem__(slice(n * SECTOR, (n + 1) * SECTOR), b)
        put(14, sec(34))
        put(15, sec(50))
        put(34, _patch_lba(sec(34)))
        put(50, _patch_lba(sec(50)))
        put(128, _esr_blob())
        f.seek(0)
        f.write(head[:141 * SECTOR])
    return True


def _esr_blob():
    import zlib
    b = zlib.decompress(base64.b64decode(_ESR_DVD_DATA))
    assert len(b) == 12 * SECTOR
    return b


# ---------------------------------------------------------------- burn presets -----------------------------------------
# What each console makes of each kind of blank disc. status: best (pick this), ok, needs (needs a mod you may not
# have), avoid (reads badly), no (won't start). burn = what Masterlog does with the image for that pick.
MEDIA = ["CD-R", "CD-RW", "DVD-R", "DVD+R", "DVD-RW", "DVD+RW", "DVD-R DL", "DVD+R DL", "BD-R", "BD-RE"]
PRESETS = {
    "PS2": {
        "label": "PS2", "how": "Start the disc with ESR from FreeMcBoot's menu.",
        "media": {
            "DVD-R": ("best", "esr", "The one to use. ESR starts PS2 DVD games burned on DVD-R. Burns at the slowest speed, which PS2 lasers read best."),
            "DVD+R": ("ok", "esr", "Works with ESR on most PS2s, but DVD-R reads more reliably."),
            "DVD-RW": ("avoid", None, "PS2 lasers read rewritable discs badly. Use DVD-R."),
            "DVD+RW": ("avoid", None, "PS2 lasers read rewritable discs badly. Use DVD-R."),
            "DVD-R DL": ("avoid", None, "Dual-layer burns rarely boot on a PS2. Play the few dual-layer games from the drive instead."),
            "DVD+R DL": ("avoid", None, "Dual-layer burns rarely boot on a PS2. Play the few dual-layer games from the drive instead."),
            "CD-R": ("needs", "plain", "For blue-bottom PS2 CD games. They need MechaPwn (PS2 models SCPH-5xxxx and newer) or a modchip: ESR can't start CD games."),
            "CD-RW": ("avoid", None, "PS2 lasers read rewritable discs badly."),
            "BD-R": ("no", "plain", "The PS2 can't read Blu-ray. Fine as a shelf copy of your game, it just won't play."),
            "BD-RE": ("no", "plain", "The PS2 can't read Blu-ray."),
        }},
    "PS1": {
        "label": "PS1", "how": "Burned PS1 discs start on a PS2 with MechaPwn or a modchip, or on a modded PS1.",
        "media": {
            "CD-R": ("needs", "raw", "The only kind PS1 games burn to. Needs MechaPwn (PS2 SCPH-5xxxx and newer) or a modchip. Burning a PS1 game needs its .bin and .cue together, which this version doesn't do yet: play PS1 games from the drive or on your Deck instead."),
            "CD-RW": ("avoid", None, "PS1 and PS2 lasers read rewritable discs badly."),
            **{m: ("no", None, "PS1 games only start from CDs.") for m in ("DVD-R", "DVD+R", "DVD-RW", "DVD+RW", "DVD-R DL", "DVD+R DL", "BD-R", "BD-RE")},
        }},
    "Xbox 360": {
        "label": "Xbox 360", "how": "Only on a console with a flashed DVD drive.",
        "media": {
            "DVD+R DL": ("needs", None, "Needs a 360 with a flashed DVD drive, and a burner that can set the layer break (Masterlog can't). RGH consoles play from a hard drive instead."),
            "DVD-R DL": ("avoid", None, "360 backups use DVD+R DL."),
            **{m: ("no", None, "360 games don't fit on this kind of disc.") for m in ("CD-R", "CD-RW", "DVD-R", "DVD+R", "DVD-RW", "DVD+RW")},
            "BD-R": ("no", None, "The 360 can't read Blu-ray."), "BD-RE": ("no", None, "The 360 can't read Blu-ray."),
        }},
    "PS3": {
        "label": "PS3", "how": "Burned PS3 games don't start, even with custom firmware.",
        "media": {**{m: ("no", None, "Burned PS3 games don't start. With custom firmware they run from the internal drive, or play them on your Deck with RPCS3.") for m in MEDIA}}},
    "Wii": {
        "label": "Wii", "how": "Only older Wii drives read burned discs.",
        "media": {
            "DVD-R": ("needs", None, "Needs a softmodded Wii with a disc loader, and only Wiis made before about 2008 read DVD-R. A USB drive works on every Wii."),
            **{m: ("avoid", None, "Wii drives don't read this well.") for m in ("DVD+R", "DVD-RW", "DVD+RW")},
            "DVD-R DL": ("needs", None, "Only for the few dual-layer Wii games, on older drives."),
            "DVD+R DL": ("avoid", None, "Wii drives don't read this well."),
            **{m: ("no", None, "The Wii can't read this.") for m in ("CD-R", "CD-RW", "BD-R", "BD-RE")},
        }},
    "GameCube": {
        "label": "GameCube", "how": "Needs a modchip on a GameCube, or an older Wii.",
        "media": {
            "DVD-R": ("needs", None, "Needs a modchipped GameCube (mini DVD-R) or an older Wii. Playing from an SD card adapter is easier."),
            **{m: ("avoid", None, "GameCube drives don't read this well.") for m in ("DVD+R", "DVD-RW", "DVD+RW", "DVD-R DL", "DVD+R DL")},
            **{m: ("no", None, "The GameCube can't read this.") for m in ("CD-R", "CD-RW", "BD-R", "BD-RE")},
        }},
    "Wii U": {
        "label": "Wii U", "how": "The Wii U doesn't start burned discs.",
        "media": {**{m: ("no", None, "The Wii U doesn't start burned discs. Homebrew plays games from a USB drive instead.") for m in MEDIA}}},
}
DVD_1X = 1385000 / SECTOR       # sectors a second at 1x
CD_1X = 153600 / SECTOR


def presets():
    return {"media": MEDIA, "consoles": {k: {"label": v["label"], "how": v["how"],
            "media": {m: {"status": s, "burn": b, "note": n} for m, (s, b, n) in v["media"].items()}} for k, v in PRESETS.items()}}


def burn_ok(console, media, info):
    """Whether this image may be burned with this pick, and how. Raises with the reason when not."""
    p = PRESETS.get(console, {}).get("media", {}).get(media)
    if not p or not p[1]:
        raise RetroError((p or (None, None, "Pick a console and a disc."))[2])
    status, how, _ = p
    if how == "raw" or info.get("raw"):
        raise RetroError("Burning PS1 games isn't in this version. Play them from the PS2's drive or on your Deck instead.")
    if how == "esr" and not info.get("udf"):
        raise RetroError("ESR only starts PS2 DVD games, and this is a CD game. Burn it to CD-R if your PS2 has MechaPwn or a modchip, or play it from the drive.")
    cap = {"CD": 700 * 1024 ** 2, "DVD": 4_700_000_000, "DVD DL": 8_500_000_000, "BD": 25_000_000_000}
    kind = "BD" if media.startswith("BD") else "DVD DL" if "DL" in media else "DVD" if media.startswith("DVD") else "CD"
    if info["size"] > cap[kind]:
        raise RetroError(f"The game is {info['size'] / GB:.1f} GB, too big for a {media}.")
    return how


BURN_SCRIPT = r'''
param([string]$Iso, [string]$Letter, [double]$Speed, [int]$Eject)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class MLBurn {
  [DllImport("shlwapi.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHCreateStreamOnFileEx(string file, uint mode, uint attr, bool create, IStream tmpl, out IStream stream);
  public delegate void Upd(object sender, object progress);
  static object G(object o, string p) { return o.GetType().InvokeMember(p, BindingFlags.GetProperty, null, o, null); }
  static object C(object o, string m, params object[] a) { return o.GetType().InvokeMember(m, BindingFlags.InvokeMethod, null, o, a); }
  static void S(object o, string p, object v) { o.GetType().InvokeMember(p, BindingFlags.SetProperty, null, o, new object[] { v }); }
  static void Say(string s) { Console.WriteLine(s); Console.Out.Flush(); }
  static void OnUpdate(object sender, object p) {
    try { Say("P " + G(p, "CurrentAction") + " " + G(p, "LastWrittenLba") + " " + G(p, "StartLba") + " " + G(p, "SectorCount") + " " + G(p, "RemainingTime")); } catch { }
  }
  public static int Run(string iso, string letter, double speedX, bool eject) {
    object master = Activator.CreateInstance(Type.GetTypeFromProgID("IMAPI2.MsftDiscMaster2"));
    int count = (int)G(master, "Count");
    object rec = null;
    for (int i = 0; i < count && rec == null; i++) {
      string id = (string)master.GetType().InvokeMember("Item", BindingFlags.GetProperty, null, master, new object[] { i });
      object r = Activator.CreateInstance(Type.GetTypeFromProgID("IMAPI2.MsftDiscRecorder2"));
      C(r, "InitializeDiscRecorder", id);
      foreach (object v in (object[])G(r, "VolumePathNames")) if (((string)v).StartsWith(letter, StringComparison.OrdinalIgnoreCase)) rec = r;
    }
    if (rec == null) { Say("E NODRIVE"); return 2; }
    object fmt = Activator.CreateInstance(Type.GetTypeFromProgID("IMAPI2.MsftDiscFormat2Data"));
    if (!(bool)C(fmt, "IsRecorderSupported", rec)) { Say("E NOBURNER"); return 3; }
    if (!(bool)C(fmt, "IsCurrentMediaSupported", rec)) { Say("E NOMEDIA"); return 4; }
    S(fmt, "Recorder", rec);
    S(fmt, "ClientName", "Masterlog");
    if (!(bool)G(fmt, "MediaHeuristicallyBlank")) { Say("E NOTBLANK"); return 5; }
    Say("M " + G(fmt, "CurrentPhysicalMediaType") + " " + G(fmt, "FreeSectorsOnMedia"));
    S(fmt, "ForceMediaToBeClosed", true);
    try {
      object[] speeds = (object[])G(fmt, "SupportedWriteSpeeds");
      int best = -1;
      foreach (object o in speeds) { int s = Convert.ToInt32(o); if (best < 0 || s < best) best = s; }
      if (best > 0) C(fmt, "SetWriteSpeed", best, false);
      Say("S " + best);
    } catch { Say("S ?"); }
    try { ComEventsHelper.Combine(fmt, new Guid("2735413C-7F64-5B0F-8F00-5D77AFBE261E"), 0x200, new Upd(OnUpdate)); } catch { Say("N"); }
    IStream st;
    SHCreateStreamOnFileEx(iso, 0x20, 0, false, null, out st);
    try { C(fmt, "Write", new UnknownWrapper(st)); }
    catch (TargetInvocationException e) { Say("E WRITE " + e.InnerException.Message.Replace("\n", " ")); return 6; }
    finally { Marshal.ReleaseComObject(st); }
    Say("D");
    if (eject) { try { C(rec, "EjectMedia"); } catch { } }
    return 0;
  }
}
"@
exit [MLBurn]::Run($Iso, $Letter, $Speed, [bool]$Eject)
'''


def _burn_errors(code):
    return {"NODRIVE": "That drive can't burn discs.", "NOBURNER": "That drive can't burn discs.",
            "NOMEDIA": "Put a blank disc of the kind you picked in the drive.", "NOTBLANK": "The disc in the drive isn't blank. Use a new one.",
            }.get(code, f"Windows' disc burner stopped: {code}")


def burn(job, image, letter, speed_x=0, eject=True, popen=subprocess.Popen):
    """Burns a 2048-byte image with Windows' own burner. speed_x 0 = the slowest the drive offers."""
    if not WIN:
        raise RetroError("Burning works on Windows. This PC can't burn discs from Masterlog.")
    job.step = "Getting the burner ready"
    job.total = os.path.getsize(image) // SECTOR
    script = os.path.join(tempfile.gettempdir(), "masterlog-burn.ps1")
    with open(script, "w", encoding="utf-8-sig") as f:
        f.write(BURN_SCRIPT)
    args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass", "-File", script,
            "-Iso", image, "-Letter", letter[:1] + ":", "-Speed", str(speed_x or 0), "-Eject", "1" if eject else "0"]
    p = popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=0x08000000)
    err, actions = None, {1: "Formatting the disc", 2: "Getting the burner ready", 3: "Calibrating the laser", 4: "Burning",
                          5: "Finishing the disc", 6: "Done", 7: "Checking the burn"}
    for line in p.stdout:
        line = line.strip()
        if line.startswith("P "):
            parts = line.split()
            try:
                act = int(parts[1])
                job.step = actions.get(act, job.step)
                if act == 4:
                    job.done = max(0, int(parts[2]) - int(parts[3]))
                    job.total = int(parts[4]) or job.total
            except (ValueError, IndexError):
                pass
        elif line.startswith("E "):
            err = line[2:].split(" ", 1)
        elif line == "N":
            job.step = "Burning (no progress from Windows, this takes a while)"
    p.wait()
    if err:
        raise RetroError(_burn_errors(err[0]) if err[0] != "WRITE" else f"The burn failed: {err[1] if len(err) > 1 else 'no reason given'}. The disc is probably unusable now.")
    if p.returncode:
        raise RetroError(f"Windows' disc burner stopped (code {p.returncode}).")
    job.done = job.total
    return {"burned": True}


# ---------------------------------------------------------------- ripping your own disc -------------------------------
def disc_device(root):
    return f"\\\\.\\{root[:2]}" if WIN else root


def disc_size(dev):
    """Sectors on the disc, from its ISO 9660 header (PS2 and PS1 discs both have one)."""
    with open(dev, "rb", buffering=0) as f:
        f.seek(16 * SECTOR)
        pvd = f.read(SECTOR)
    if pvd[1:6] != b"CD001":
        raise RetroError("Masterlog can't read the disc in that drive. Is it a game disc, and is the drive closed?")
    return _both32(pvd, 80), pvd


def rip(job, dev, dest, ps1=False):
    """Reads your disc into an .iso (2048-byte sectors) and checks it against Redump. PS1 discs need raw reads (.bin/.cue)."""
    if ps1:
        raise RetroError("Ripping PS1 discs needs raw reads, which this version doesn't do yet. Rip it with your burner's own tool (BIN/CUE), then add the .cue.")
    sectors, pvd = disc_size(dev)
    job.total = sectors * SECTOR
    job.step = "Reading the disc"
    md5, crc = hashlib.md5(), 0
    tmp = dest + ".part"
    try:
        with open(dev, "rb", buffering=0) as a, open(tmp, "wb") as b:
            lba, step = 0, 256
            while lba < sectors:
                if job.cancel:
                    raise RetroError("Cancelled.")
                n = min(step, sectors - lba)
                data = None
                for attempt in range(4):
                    try:
                        a.seek(lba * SECTOR)
                        data = a.read(n * SECTOR)
                        if len(data) == n * SECTOR:
                            break
                    except OSError:
                        data = None
                        time.sleep(0.5)
                if not data or len(data) != n * SECTOR:
                    raise RetroError(f"The disc couldn't be read past {lba * SECTOR / GB:.2f} GB. Clean it and try again.")
                b.write(data)
                md5.update(data)
                crc = binascii.crc32(data, crc)
                lba += n
                job.done = lba * SECTOR
            b.flush()
            os.fsync(b.fileno())
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return {"path": dest, "md5": md5.hexdigest(), "crc": f"{crc & 0xFFFFFFFF:08x}", "size": sectors * SECTOR}


def file_hashes(job, path):
    md5, crc = hashlib.md5(), 0
    job.total = os.path.getsize(path)
    job.step = "Checking the copy"
    with open(path, "rb") as f:
        while True:
            if job.cancel:
                raise RetroError("Cancelled.")
            b = f.read(4 << 20)
            if not b:
                break
            md5.update(b)
            crc = binascii.crc32(b, crc)
            job.done += len(b)
    return md5.hexdigest(), f"{crc & 0xFFFFFFFF:08x}"


class Redump:
    """Redump's list of perfect dumps (checksums only), fetched once and kept for 30 days."""
    URLS = {"ps2": "http://redump.org/datfile/ps2/", "ps1": "http://redump.org/datfile/psx/"}

    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "retro")
        self.maps = {}

    def _map(self, system):
        if system in self.maps:
            return self.maps[system]
        p = os.path.join(self.dir, f"redump_{system}.json")
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if time.time() - d["t"] < 30 * 86400:
                self.maps[system] = d["md5"]
                return d["md5"]
        except Exception:
            d = None
        try:
            raw = _get(self.URLS[system], 90)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                xml = z.read(next(n for n in z.namelist() if n.lower().endswith(".dat"))).decode("utf-8", "replace")
            m = parse_dat(xml)
            os.makedirs(self.dir, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"t": time.time(), "md5": m}, f)
        except Exception:
            m = (d or {}).get("md5")
            if m is None:
                raise RetroError("Redump's list couldn't be downloaded right now. Try the check again later.")
        self.maps[system] = m
        return m

    def check(self, system, md5):
        hit = self._map(system).get(md5.lower())
        return {"perfect": bool(hit), "name": hit}


def parse_dat(xml):
    """md5 -> game name, from a Redump .dat (Logiqx XML)."""
    out = {}
    for g in re.finditer(r'<game name="([^"]+)".*?</game>', xml, re.S):
        name = g.group(1).replace("&amp;", "&").replace("&apos;", "'")
        for m in re.finditer(r'<rom [^>]*md5="([0-9a-fA-F]{32})"', g.group(0)):
            out[m.group(1).lower()] = name
    return out


# ---------------------------------------------------------------- PS1 games (POPStarter or the Deck) -----------------
def _bcd(n):
    return ((n // 10) << 4) | (n % 10)


def _msf(frames):
    return _bcd(frames // 4500), _bcd(frames // 75 % 60), _bcd(frames % 75)


def parse_cue(text):
    """Tracks of a single-file cue sheet: number, mode, INDEX 00 and 01 in frames; plus PREGAP/POSTGAP counts."""
    tracks, cur = [], None
    pre = post = files = 0
    for line in text.splitlines():
        w = line.strip().split()
        if not w:
            continue
        k = w[0].upper()
        if k == "FILE":
            files += 1
            if "WAVE" in line.upper():
                raise RetroError("This cue sheet uses separate audio files. Use a dump with one .bin.")
        elif k == "TRACK" and len(w) >= 3:
            cur = {"n": int(w[1]), "mode": w[2].upper(), "i0": None, "i1": None}
            tracks.append(cur)
        elif k == "INDEX" and cur and len(w) >= 3:
            mm, ss, ff = (int(x) for x in w[2].split(":"))
            fr = mm * 4500 + ss * 75 + ff
            if int(w[1]) == 0:
                cur["i0"] = fr
            elif int(w[1]) == 1:
                cur["i1"] = fr
        elif k == "PREGAP":
            pre += 1
        elif k == "POSTGAP":
            post += 1
    if files != 1:
        raise RetroError("This game is split into several .bin files. Merge them into one .bin first (one-bin dumps work best).")
    if not tracks or any(t["i1"] is None for t in tracks):
        raise RetroError("Masterlog can't read that cue sheet.")
    if tracks[0]["mode"] != "MODE2/2352":
        raise RetroError("That isn't a PS1 dump: its first track should be MODE2/2352.")
    return tracks, pre, post


def vcd_header(tracks, pre, post, bin_size):
    """POPStarter's 1 MB header: the disc's table of contents, the way cue2pops (by krHACKen) writes it."""
    h = bytearray(0x100000)
    data = lambda t: 0x41 if t["mode"] != "AUDIO" else 0x01
    cdrwin = pre == 1 and post == 0
    h[0], h[2], h[7], h[8] = 0x41, 0xA0, 0x01, 0x20
    h[12], h[22] = 0xA1, 0xA2
    last = tracks[-1]
    h[10] = h[20] = data(last)
    h[17] = _bcd(last["n"])
    for i, t in enumerate(tracks):
        p = 30 + 10 * i
        i0 = t["i0"] if t["i0"] is not None else t["i1"]
        a0 = i0 + (150 if i else 0) + (150 if cdrwin and i else 0)
        a1 = t["i1"] + 150 + (150 if cdrwin and i else 0)
        h[p], h[p + 2] = data(t), _bcd(t["n"])
        h[p + 3:p + 6] = bytes(_msf(a0))
        h[p + 7:p + 10] = bytes(_msf(a1))
    sectors = bin_size // RAW + 150 * (pre + post)
    h[27:30] = bytes(_msf(sectors + 150))
    h[1024:1028] = b"\x6b\x48\x6e\x20"
    struct.pack_into("<I", h, 1032, sectors)
    struct.pack_into("<I", h, 1036, sectors)
    return bytes(h), cdrwin


def cue_to_vcd(job, cue, dest):
    """Converts your own PS1 dump (one .bin + .cue) to POPStarter's .VCD."""
    b = cue_bin(cue)
    if not b:
        raise RetroError("The .bin this .cue names isn't next to it.")
    with open(cue, encoding="utf-8", errors="replace") as f:
        tracks, pre, post = parse_cue(f.read())
    size = os.path.getsize(b)
    header, cdrwin = vcd_header(tracks, pre, post, size)
    audio = next((t for t in tracks if t["mode"] == "AUDIO"), None)
    pad_at = ((audio["i0"] if audio["i0"] is not None else audio["i1"]) * RAW) if audio else size
    job.total, job.step = size, "Converting for POPStarter"
    tmp = dest + ".part"
    try:
        with open(b, "rb") as a, open(tmp, "wb") as o:
            o.write(header)
            pos = 0
            while pos < size:
                if job.cancel:
                    raise RetroError("Cancelled.")
                n = min(4 << 20, size - pos)
                if cdrwin and pos < pad_at <= pos + n:
                    first = pad_at - pos
                    o.write(a.read(first))
                    o.write(b"\x00" * (150 * RAW))
                    o.write(a.read(n - first))
                else:
                    o.write(a.read(n))
                pos += n
                job.done = pos
            if cdrwin and pad_at >= size:
                o.write(b"\x00" * (150 * RAW))
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return dest


def pops_setup(root, elf, pak):
    """Copies your POPStarter files (POPSTARTER.ELF, and POPS_IOX.PAK from your own copy of Sony's PS1 emulator) once."""
    pd = _dir(root, "POPS")
    for src, name in ((elf, "POPSTARTER.ELF"), (pak, "POPS_IOX.PAK")):
        if not src or not os.path.isfile(src):
            raise RetroError(f"Pick your {name} file.")
        if name == "POPSTARTER.ELF" and open(src, "rb").read(4) != b"\x7fELF":
            raise RetroError("That isn't POPSTARTER.ELF (not a PS2 program).")
        shutil.copyfile(src, os.path.join(pd, name))
    return True


def install_ps1(job, cue, root, title):
    """A PS1 game on the PS2's drive: POPS/<Title>.VCD, its save folder, and an entry in OPL's Apps list."""
    pd = _dir(root, "POPS")
    if not (os.path.exists(os.path.join(pd, "POPSTARTER.ELF")) and os.path.exists(os.path.join(pd, "POPS_IOX.PAK"))):
        raise RetroError("Set up POPStarter on this drive first (it needs two files you supply).")
    name = safe_name(title).upper()
    size = os.path.getsize(cue_bin(cue) or cue)
    if size + 2 * 1024 ** 2 > space(root)["free"]:
        raise RetroError("Not enough room on the drive.")
    cue_to_vcd(job, cue, os.path.join(pd, f"{name}.VCD"))
    os.makedirs(os.path.join(pd, name), exist_ok=True)
    app = os.path.join(_dir(root, "APPS"), f"PS1 {name}")
    os.makedirs(app, exist_ok=True)
    shutil.copyfile(os.path.join(pd, "POPSTARTER.ELF"), os.path.join(app, f"XX.{name}.ELF"))
    with open(os.path.join(app, "title.cfg"), "w", encoding="ascii", errors="replace", newline="\n") as f:
        f.write(f"title={clean_title(title)}\nboot=XX.{name}.ELF\n")
    return {"file": f"{name}.VCD", "title": clean_title(title)}


def ps1_to_deck(job, cue, emu_root):
    """Copies your PS1 dump (.cue and its .bin) into EmuDeck's psx folder, where DuckStation finds it."""
    b = cue_bin(cue)
    if not b:
        raise RetroError("The .bin this .cue names isn't next to it.")
    if not emu_root:
        raise RetroError("EmuDeck's Emulation folder wasn't found. Pick it in Settings → Emulation.")
    dest = os.path.join(emu_root, "roms", "psx")
    os.makedirs(dest, exist_ok=True)
    job.total = os.path.getsize(b)
    copy_with_progress(job, b, os.path.join(dest, os.path.basename(b)))
    shutil.copyfile(cue, os.path.join(dest, os.path.basename(cue)))
    return {"folder": dest}


# ---------------------------------------------------------------- Runs on Deck ----------------------------------------
# Community lists of real Steam Deck tests (public Google Sheets, read as CSV). Status words are theirs.
DECK_SHEETS = {
    "all": "https://docs.google.com/spreadsheets/d/1fRqvAh_wW8Ho_8i966CCSBgPJ2R_SuDFIvvKsQCv05w/export?format=csv",
    "xenia": "https://docs.google.com/spreadsheets/d/1JmmmpMoge082wRsclijU3Ss491AWTDDdncepiARsN_0/export?format=csv",
}
DECK_CONSOLE = {"ps2": "PS2", "playstation 2": "PS2", "ps1": "PS1", "playstation": "PS1", "ps3": "PS3", "xbox 360": "Xbox 360",
                "wii": "Wii", "wii u": "Wii U", "gamecube": "GameCube", "gc": "GameCube"}


def parse_deck(csv_all, csv_xenia=""):
    """(platform, normalized title) -> {label, note, emulator}. Labels: great, playable, rough, no."""
    import csv
    out = {}
    rank = {"great": 3, "playable": 2, "rough": 1, "no": 0}

    def put(plat, title, label, note, emu):
        k = f"{plat}|{_norm(clean_title(title))}"
        old = out.get(k)
        if not old or rank[label] > rank[old["label"]] or (rank[label] == rank[old["label"]] and len(note) > len(old["note"])):
            out[k] = {"label": label, "note": note[:160], "emulator": emu}
    for r in csv.DictReader(io.StringIO(csv_all or "")):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        plat = DECK_CONSOLE.get(r.get("Console", "").lower())
        if not plat or "deck" not in r.get("Platform", "").lower() or not r.get("Game"):
            continue
        play, boots, note = r.get("Playable", "").lower(), r.get("Boots", "").lower(), r.get("Notes", "")
        if play == "yes":
            label = "great" if re.search(r"perfect|flawless|full speed|60 ?fps|no issues|great|smooth", note, re.I) else "playable"
        elif play == "partial":
            label = "rough"
        elif boots == "no" or play == "no":
            label = "no"
        else:
            continue
        put(plat, r["Game"], label, note, r.get("Emulator", ""))
    for r in csv.DictReader(io.StringIO(csv_xenia or "")):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        st = r.get("Status", "").lower()
        if not r.get("Game") or not st:
            continue
        label = "rough" if "issues" in st else "no" if "not" in st else "playable" if "playable" in st else None
        if label:
            put("Xbox 360", r["Game"], label, r.get("Comment", ""), "Xenia")
    return out


class DeckList:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "retro", "deck.json")
        self.map = None
        self.t = 0

    def get(self, fetch=_get):
        if self.map is not None and time.time() - self.t < 7 * 86400:
            return self.map
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if time.time() - d["t"] < 7 * 86400:
                self.map, self.t = d["map"], d["t"]
                return self.map
        except Exception:
            d = None
        try:
            a = fetch(DECK_SHEETS["all"]).decode("utf-8", "replace")
            try:
                x = fetch(DECK_SHEETS["xenia"]).decode("utf-8", "replace")
            except Exception:
                x = ""
            m = parse_deck(a, x)
            if len(m) < 50:
                raise ValueError("list looks empty")
            self.map, self.t = m, time.time()
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"t": self.t, "map": m}, f)
        except Exception:
            self.map = (d or {}).get("map") or {}
            self.t = time.time() - 6 * 86400       # try again in a day
        return self.map

    def lookup(self, platform, title):
        m = self.get()
        k = f"{platform}|{_norm(clean_title(title))}"
        if k in m:
            return m[k]
        n = _norm(clean_title(title))
        for key, v in m.items():
            p, _, t = key.partition("|")
            if p == platform and (t == n or (len(n) > 6 and same_title(t, n))):
                return v
        return None
