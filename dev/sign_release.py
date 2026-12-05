"""Signs a release's files (CI's release job): writes signatures.json next to them.

Usage: UPDATE_SIGNING_KEY=<base64 Ed25519 private key> python dev/sign_release.py <version> <file>...
The key lives only in the repository's encrypted Actions secrets; Masterlog checks these signatures with the
public key in app/updater.py before installing an update."""
import base64
import hashlib
import json
import os
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))


def message(name, version, digest):
    return f"masterlog update v1\n{name}\n{version}\n{digest}".encode()


def main(version, paths, key_b64):
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(key_b64))
    out = {"version": version, "files": {}}
    for p in paths:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        name = os.path.basename(p)
        out["files"][name] = {"sha256": h.hexdigest(), "sig": base64.b64encode(key.sign(message(name, version, h.hexdigest()))).decode()}
    dest = os.path.join(os.path.dirname(paths[0]) or ".", "signatures.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=1)
    return dest


if __name__ == "__main__":
    k = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not k:
        sys.exit("UPDATE_SIGNING_KEY isn't set: add it in the repository's Settings → Secrets and variables → Actions.")
    print(main(sys.argv[1], sys.argv[2:], k))
