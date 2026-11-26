"""E91: does an upside-down picture get turned before it is read?

The user (2026-11-26): pictures upside down have to be turned first, then read. `screens._read` reads a picture
as it is and turns it by 180° only when that gives fewer than 3 lines. This draws the invented pages of
`ocr_structure.py` upright and upside down — as a clean screen and as a photo (smaller, blurred, JPEG, tinted) —
and reads each with the app's recognizer both ways round. Per picture: lines, mean recognition score,
characters, the share of the known lines found; and which reading `_read` keeps today.

Only small pictures (no 4K/6K): colibri may hold most of the RAM (journal E86/E87).

    .venv/bin/python curious-agent/tools/orientation_probe.py
"""

import io
import os
import statistics
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("GUPPI_DATA_DIR", tempfile.mkdtemp(prefix="orientation-"))
sys.path.insert(0, str(Path(__file__).parent))

from PIL import Image, ImageFilter  # noqa: E402

import ocr_structure  # noqa: E402  — the invented pages and the found() rule


def photo(png: bytes) -> bytes:
    """A camera's view of a printed page: smaller, a little soft, JPEG, warm paper."""
    with Image.open(io.BytesIO(png)) as image:
        image = image.convert("RGB")
        image = image.resize((1600, int(image.height * 1600 / image.width)))
        image = image.filter(ImageFilter.GaussianBlur(0.8))
        tint = Image.new("RGB", image.size, (238, 228, 205))
        image = Image.blend(image, tint, 0.18)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=70)
        return out.getvalue()


def turned(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as image:
        out = io.BytesIO()
        image.convert("RGB").rotate(180).save(out, "PNG")
        return out.getvalue()


def measure(engine, data: bytes, truth: list[str]) -> dict:
    result, _ = engine(data)
    result = result or []
    scores = [float(entry[2] or 0) for entry in result]
    texts = [str(entry[1]) for entry in result]
    return {
        "lines": len(result),
        "score": round(statistics.mean(scores), 2) if scores else 0.0,
        "chars": sum(len(t) for t in texts),
        "found": sum(ocr_structure.found(line, texts) for line in truth),
    }


def main() -> None:
    from guppi.services import screens

    engine, _ = screens._recognizer()
    engine = getattr(engine, "__call__", engine)
    variants = [("light", 1.0), ("dark", 1.0), ("pale", 1.0)]
    print(f"{'picture':34} {'read as it is':28} {'read turned':28} the app keeps")
    for theme, scale in variants:
        png, truth = ocr_structure.page(1920, 1080, scale, theme)
        for label, picture in (("screen", png), ("photo", photo(png))):
            for orientation, data in (("upright", picture), ("upside down", turned(picture))):
                straight = measure(engine, data, truth)
                other = measure(engine, turned(data), truth)
                kept = screens._read(engine, data)  # what the app keeps
                keeps = f"{sum(ocr_structure.found(line, [str(e[1]) for e in kept]) for line in truth):2d}/{len(truth)} found"
                fmt = lambda m: f"{m['lines']:2d} l {m['score']:.2f} s {m['found']:2d}/{len(truth)} found"  # noqa: E731
                print(f"{theme:5} {label:6} {orientation:12}         {fmt(straight):28} {fmt(other):28} {keeps}", flush=True)


if __name__ == "__main__":
    main()
