"""WEBP/other thumbnails auto-convert to validated JPEG (FB #100 fix)."""
import io, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("ADMIN_PASSWORD", "pw")
from PIL import Image
import app


def _img(fmt, size=(800, 1200), mode="RGB"):
    b = io.BytesIO()
    Image.new(mode, size, (20, 160, 90, 128) if "A" in mode else (20, 160, 90)).save(b, fmt)
    return b.getvalue()


def test_webp_png_gif_convert_to_jpeg():
    for fmt in ("WEBP", "PNG", "GIF", "BMP", "JPEG"):
        out = app.normalize_thumbnail(_img(fmt))
        assert out[:2] == b"\xff\xd8" and len(out) <= 2 * 1024 * 1024
        with Image.open(io.BytesIO(out)) as im:
            assert im.format == "JPEG" and im.mode == "RGB"


def test_alpha_flattened_and_oversize_shrunk():
    out = app.normalize_thumbnail(_img("PNG", size=(3000, 3000), mode="RGBA"))
    with Image.open(io.BytesIO(out)) as im:
        assert max(im.size) <= 1920


def test_corrupt_rejected():
    try:
        app.normalize_thumbnail(b"RIFFxxxxWEBP-not-real")
        raise AssertionError("corrupt image accepted")
    except ValueError:
        pass
