"""2.1: updates are signed; the updater refuses a file that isn't exactly what the release job signed."""
import base64
import json
import os
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "dev"))
import sign_release  # noqa: E402
import updater  # noqa: E402


def keys():
    k = Ed25519PrivateKey.generate()
    raw = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode(), base64.b64encode(pub).decode()


def test_signed_file_passes_and_anything_else_is_refused(tmp_path):
    priv, pub = keys()
    exe = tmp_path / "Masterlog.exe"
    exe.write_bytes(b"MZ" + os.urandom(5000))
    sigs = json.load(open(sign_release.main("2.1.0", [str(exe)], priv)))
    assert updater.verify(str(exe), "Masterlog.exe", "2.1.0", sigs, pub)
    assert not updater.verify(str(exe), "Masterlog.exe", "2.1.1", sigs, pub)            # signed for another version
    assert not updater.verify(str(exe), "GameBacklog.exe", "2.1.0", sigs, pub)          # or another file
    _, other = keys()
    assert not updater.verify(str(exe), "Masterlog.exe", "2.1.0", sigs, other)          # someone else's key
    exe.write_bytes(exe.read_bytes() + b"x")
    assert not updater.verify(str(exe), "Masterlog.exe", "2.1.0", sigs, pub)            # one byte changed
    assert not updater.verify(str(exe), "Masterlog.exe", "2.1.0", {}, pub)              # no signatures at all


def test_the_app_carries_a_real_public_key():
    assert len(base64.b64decode(updater.SIGNING_PUB)) == 32
    assert updater.signed_message("a", "1", "d") == sign_release.message("a", "1", "d")
