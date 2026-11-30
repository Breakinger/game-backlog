"""Your own platform logos for the strip at the top of each game case (Masterlog ships no official logos).

Two kinds, per platform:
- "mark": a logo that takes the place of the platform's name on the strip (the coloured strip stays). Best as a
  transparent PNG or an SVG, 576 × 96 pixels (6:1), the logo filling the height, left-aligned.
- "band": a whole strip, edge to edge, that replaces the coloured strip and the name. 1200 × 200 pixels (6:1),
  PNG, WebP or JPEG; keep the right sixth plain, since upgrade and Steam Deck tags sit there.

The files stay in Masterlog's own folder on this PC (and go to your other PCs with your covers). SVGs are shown as
images, where scripts never run, and an SVG that carries a script or links out is refused anyway."""
import base64
import json
import os
import re
import time

MAX = 2 * 1024 * 1024
MODES = ("mark", "band")
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"}
SPEC = {
    "mark": {"size": [576, 96], "formats": ["SVG", "PNG (transparent)"], "note": "the logo fills the height, left-aligned; it takes the place of the platform's name on the strip"},
    "band": {"size": [1200, 200], "formats": ["PNG", "WebP", "JPEG"], "note": "edge to edge; keep the right sixth plain, as upgrade and Steam Deck tags sit there"},
}


def _slug(platform):
    return re.sub(r"[^A-Za-z0-9]+", "-", platform).strip("-")[:40] or "x"


def sniff(data, ext):
    """The file's real type from its first bytes (not its name), or None when it isn't an image we accept."""
    head = data[:64]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if ext == ".svg":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return None
        low = text.lower()
        if "<svg" not in low or re.search(r"<script|javascript:|<foreignobject|\son\w+\s*=|<iframe|<!entity", low):
            return None
        if re.search(r"""(?:href|src)\s*=\s*["'](?!#|data:image/)""", low):
            return None   # nothing loaded from elsewhere
        return ".svg"
    return None


class Logos:
    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "logos")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "logos.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.index = json.load(f)
        except Exception:
            self.index = {}

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.index, f)
        os.replace(tmp, self.path)

    def all(self):
        """{platform: {"mode", "uri", "t"}} for the page."""
        out = {}
        for plat, e in self.index.items():
            p = os.path.join(self.dir, e.get("file", ""))
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(p)[1].lower()
            with open(p, "rb") as f:
                out[plat] = {"mode": e.get("mode", "mark"), "t": e.get("t", 0),
                             "uri": f"data:{TYPES.get(ext, 'image/png')};base64," + base64.b64encode(f.read()).decode()}
        return out

    def set_bytes(self, platform, mode, data, ext, t=None):
        platform = str(platform or "").strip()[:60]
        if not platform:
            raise ValueError("Which platform is it for?")
        if mode not in MODES:
            raise ValueError("Choose a logo or a whole strip.")
        if len(data) > MAX:
            raise ValueError("That file is over 2 MB. Save it smaller (1200 × 200 is plenty).")
        real = sniff(data, ext.lower())
        if not real:
            raise ValueError("That isn't a PNG, JPEG, WebP or a plain SVG (SVGs with scripts or outside links aren't accepted).")
        self.remove(platform)
        name = f"{_slug(platform)}-{mode}{real}"
        with open(os.path.join(self.dir, name), "wb") as f:
            f.write(data)
        self.index[platform] = {"mode": mode, "file": name, "t": int(t or time.time())}
        self._save()
        return self.all().get(platform)

    def set_file(self, platform, mode, path):
        with open(path, "rb") as f:
            data = f.read(MAX + 1)
        return self.set_bytes(platform, mode, data, os.path.splitext(path)[1])

    def remove(self, platform):
        e = self.index.pop(platform, None)
        if e:
            try:
                os.remove(os.path.join(self.dir, e.get("file", "")))
            except OSError:
                pass
            self._save()
        return True

    # ----- going to your other PCs, with your covers (see main: _files_local / _files_pull)
    def local_files(self):
        out = {}
        for plat, e in self.index.items():
            p = os.path.join(self.dir, e.get("file", ""))
            if os.path.isfile(p):
                out["logo-" + e["file"]] = {"t": int(e.get("t") or 0), "size": os.path.getsize(p), "plat": plat, "mode": e.get("mode")}
        return out

    def path_of(self, sync_name):
        return os.path.join(self.dir, sync_name[len("logo-"):])

    def adopt(self, sync_name, meta, data_b64):
        try:
            data = base64.b64decode(data_b64)
            self.set_bytes(meta.get("plat"), meta.get("mode"), data, os.path.splitext(sync_name)[1] or ".png", meta.get("t"))
        except Exception:
            pass
