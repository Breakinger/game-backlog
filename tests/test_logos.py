"""Your own platform logos: only real images are kept, and SVGs can't carry scripts or reach out."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import logos
import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 576 96"><rect width="10" height="10"/></svg>'


def test_types_by_content_not_name():
    assert logos.sniff(PNG, ".jpg") == ".png"
    assert logos.sniff(b"\xff\xd8\xff\xe0" + b"\0" * 20, ".png") == ".jpg"
    assert logos.sniff(b"RIFF\0\0\0\0WEBPVP8 ", ".webp") == ".webp"
    assert logos.sniff(SVG, ".svg") == ".svg"
    assert logos.sniff(b"MZ\x90\0", ".png") is None


@pytest.mark.parametrize("bad", [
    b'<svg><script>alert(1)</script></svg>', b'<svg onload="x()"></svg>', b'<svg><image href="https://x.y/a.png"/></svg>',
    b'<svg><a href="javascript:x()"/></svg>', b'<svg><foreignObject></foreignObject></svg>', b'<!DOCTYPE x [<!ENTITY e "x">]><svg/>'])
def test_unsafe_svg_refused(bad):
    assert logos.sniff(bad, ".svg") is None


def test_set_and_remove(tmp_path):
    L = logos.Logos(str(tmp_path))
    out = L.set_bytes("PS5", "mark", SVG, ".svg")
    assert out["mode"] == "mark" and out["uri"].startswith("data:image/svg+xml;base64,")
    L.set_bytes("PS5", "band", PNG, ".png")   # replaces the logo
    assert list(L.all()) == ["PS5"] and L.all()["PS5"]["mode"] == "band"
    files = L.local_files()
    assert list(files) == ["logo-PS5-band.png"] and files["logo-PS5-band.png"]["plat"] == "PS5"
    with pytest.raises(ValueError):
        L.set_bytes("PS5", "mark", b"x" * (logos.MAX + 1), ".png")
    L.remove("PS5")
    assert L.all() == {} and not os.path.exists(tmp_path / "logos" / "PS5-band.png")
