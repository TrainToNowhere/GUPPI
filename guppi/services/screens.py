"""Screen snapshots for a meeting: what was on the shared screen, in words.

Half of a meeting is what is *shown*: the slide with the numbers, the table, the
chat message, the code that is being argued about. Audio cannot carry any of it,
and a transcript that only knows what was said loses the part everyone was
looking at.

So this takes a picture on demand and reads the text off it. Deliberately not a
video stream and not a vision model:

* A photo of the screen costs about half a second on this machine; a vision
  model costs a minute per frame (measured with gemma4:e4b: 40-63 s per image,
  only 381 MB of it in VRAM — the rest runs on the CPU). Anything per frame is
  out, and the text is what documents a meeting anyway.
* A snapshot per deliberate press is the only variant whose privacy story is
  clear: nothing is captured that the user did not ask for. A stream would be
  recording the screen for an hour.

The frame comes from the desktop portal (`org.freedesktop.portal.Screenshot`) —
the only way in on Wayland: GNOME's own screenshot API answers `AccessDenied`
to callers other than the shell (measured). The portal asks for permission the
first time, remembers it afterwards, and hands back a file in the user's
Pictures folder, which is moved into the data dir and removed from there.

Two things the portal leaves to the caller, and this module does:

* **Which screen.** The Screenshot portal always photographs the whole
  desktop, every monitor as one picture — half of it is usually not what the
  meeting is about. The monitor layout is read from Mutter's DisplayConfig, the
  picture is cropped to the chosen screen (services/settings.py: screen_monitor),
  and the choice is a dropdown in the settings.
* **Silence.** GNOME plays a camera-shutter sound when the portal takes a
  picture — through the sound server, as `media.role=Notification`. It lands in
  the meeting recording and everyone on the call hears it. The one switch that
  silences it is the desktop's own `event-sounds` setting, so that is turned off
  for the half second the picture takes and put back afterwards (measured:
  7 notification streams with it on, none with it off).

The text is read by RapidOCR on the CPU, with the Latin recognition model: the
one that ships with the package cannot do umlauts ("bestatigt", "fur"), while
the Latin model reads German business text correctly — umlauts, ß, € and the
table pipes (measured: 12 of 12 lines verbatim on a slide-like test image). It
is fetched once into the data dir, like the Piper voice; without it the bundled
model still works, it just guesses the umlauts.
"""

from __future__ import annotations

import hashlib

import asyncio
import json
import logging
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import requests

from guppi import paths
from guppi.i18n import t
from guppi.services import ocr_layout

log = logging.getLogger(__name__)

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENSHOT = "org.freedesktop.portal.Screenshot"
REQUEST = "org.freedesktop.portal.Request"

# The portal answers with a request object and a signal; this is how long to
# wait for the user to finish the permission dialog on the very first press.
PORTAL_TIMEOUT = 120.0

# The Latin recognition model and its character table. RapidOCR's own package
# carries a Chinese/English model only; this one knows the German letters.
MODEL_URL = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0"
    "/onnx/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile.onnx"
)
DICT_URL = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0"
    "/paddle/PP-OCRv5/rec/latin_PP-OCRv5_rec_mobile/ppocrv5_latin_dict.txt"
)
MODEL_NAME = "latin_rec.onnx"
DICT_NAME = "latin_dict.txt"
# The model is code that ONNX Runtime runs; only these files are kept. Taken
# from the copies the app had fetched on 2026-10-30 and used since (a new
# download to compare was not made): a changed file upstream fails the check
# and the bundled model is used, until these are updated on purpose.
MODEL_SHA256 = "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"
DICT_SHA256 = "3c0a8a79b612653c25f765271714f71281e4e955962c153e272b7b8c1d2b13ff"
DOWNLOAD_TIMEOUT = 120

# One engine per process: loading the ONNX session costs a second, and a meeting
# may take a dozen snapshots.
_engine = None


class ScreenUnavailable(RuntimeError):
    """No way to take a picture — no portal, or no permission."""


class Snapshot(NamedTuple):
    """One picture of the screen and what could be read on it."""

    at: datetime
    text: str
    png: bytes
    degraded: bool = False  # read with the weaker model (no umlauts)


# --- the frame ------------------------------------------------------------


def capture(interactive: bool = False) -> bytes:
    """One picture of the whole screen, as PNG bytes.

    ``interactive`` is for a capture the user asked for: the portal may show
    its permission/selection dialog. Automatic snapshots stay non-interactive.
    """
    return _await(_capture(interactive))


def _await(coroutine):
    """Run a D-Bus coroutine from anywhere, including from the app's own loop.

    `asyncio.run` refuses to start inside a running loop, and the settings form
    is built on the UI thread — where a loop is always running. Refusing there
    would have been a monitor list that is silently empty in the app and
    complete in a test. So the call goes to a short-lived thread, which has no
    loop of its own and can block for the round trip without freezing the UI.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)

    outcome: dict = {}

    def work() -> None:
        try:
            outcome["value"] = asyncio.run(coroutine)
        except BaseException as error:  # noqa: BLE001 — re-raised in the caller
            outcome["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


async def _capture(interactive: bool = False) -> bytes:
    from dbus_fast.aio import MessageBus

    bus = await MessageBus().connect()
    try:
        portal = await _proxy(bus, PORTAL, PORTAL_PATH, SCREENSHOT)
        handle = await portal.call_screenshot("", {"interactive": _variant_bool(interactive)})
        request = await _proxy(bus, PORTAL, handle, REQUEST)
        loop = asyncio.get_running_loop()
        answered: asyncio.Future = loop.create_future()

        def on_response(code, results):
            if not answered.done():
                answered.set_result((code, results))

        request.on_response(on_response)
        # The signal can arrive before the handler is attached; the portal
        # also answers a method call on the request object, so the future is
        # resolved by whichever comes first.
        try:
            code, results = await asyncio.wait_for(answered, PORTAL_TIMEOUT)
        except asyncio.TimeoutError as error:
            raise ScreenUnavailable(t("screen.timeout")) from error

        if code != 0:
            raise ScreenUnavailable(t("screen.denied"))
        uri = results["uri"].value
        return _take_over(uri)
    finally:
        bus.disconnect()


def _variant_bool(value: bool):
    from dbus_fast import Variant

    return Variant("b", value)


async def _proxy(bus, destination: str, path: str, interface: str):
    """A D-Bus object as a typed proxy (an interface for a portal call)."""
    introspection = await bus.introspect(destination, path)
    return bus.get_proxy_object(destination, path, introspection).get_interface(interface)


def _take_over(uri: str) -> bytes:
    """The portal writes into the user's Pictures folder. Read the file and
    delete it: a snapshot of a meeting belongs in the data dir, not in the
    photo collection."""
    source = Path(uri.replace("file://", ""))
    try:
        data = source.read_bytes()
    finally:
        try:
            source.unlink(missing_ok=True)
        except OSError:  # noqa: PERF203 — a leftover file must not fail the shot
            log.warning("could not remove portal screenshot %s", source)
    return data


# --- which screen ---------------------------------------------------------

DISPLAY_CONFIG = "org.gnome.Mutter.DisplayConfig"
DISPLAY_CONFIG_PATH = "/org/gnome/Mutter/DisplayConfig"


class Monitor(NamedTuple):
    """One screen in the layout: what it is called, how big it is, where it sits."""

    name: str  # connector, e.g. "HDMI-1" — what the layout calls it
    width: int  # current mode, in pixels
    height: int
    scale: float
    x: int  # position in the logical layout
    y: int
    logical_width: int
    logical_height: int

    @property
    def label(self) -> str:
        return f"{self.name} ({self.width}×{self.height})"


# The layout, kept for a moment: the settings form asks for it on every
# rebuild, and a D-Bus round trip per repaint is a form that stutters. Displays
# do not move faster than this.
_MONITOR_CACHE: tuple[float, list[Monitor]] = (0.0, [])
MONITOR_CACHE_SECONDS = 5.0


def monitors(refresh: bool = False) -> list[Monitor]:
    """The screens of this desktop, or an empty list where nothing tells us.

    Mutter's DisplayConfig is GNOME-specific; a desktop without it simply has no
    choice to offer, and the picture stays what the portal hands over.
    """
    cached_at, cached = _MONITOR_CACHE
    if not refresh and cached and time.monotonic() - cached_at < MONITOR_CACHE_SECONDS:
        return cached
    try:
        found = _await(_monitors())
    except Exception:  # noqa: BLE001 — no Mutter, no monitor list, no problem
        log.debug("no monitor layout available", exc_info=True)
        found = []
    globals()["_MONITOR_CACHE"] = (time.monotonic(), found)
    return found


async def _monitors() -> list[Monitor]:
    from dbus_fast.aio import MessageBus

    bus = await MessageBus().connect()
    try:
        config = await _proxy(bus, DISPLAY_CONFIG, DISPLAY_CONFIG_PATH, DISPLAY_CONFIG)
        _, monitor_list, logical, _ = await config.call_get_current_state()
        return parse_monitors(monitor_list, logical)
    finally:
        bus.disconnect()


def parse_monitors(monitor_list, logical) -> list[Monitor]:
    """Mutter's two lists folded into one per screen.

    The mode list carries the resolution and the scale of each connector; the
    logical list carries where that connector sits. A screen missing from either
    is left out rather than guessed at.
    """
    sized: dict[str, tuple[int, int, float]] = {}
    for entry in monitor_list:
        connector = entry[0][0]
        for mode in entry[1]:
            if not mode[6].get("is-current"):
                continue
            sized[connector] = (mode[1], mode[2], float(mode[4]))
            break

    found = []
    for x, y, scale, _transform, _primary, connectors, _props in logical:
        for connector in connectors:
            name = connector[0]
            if name not in sized:
                continue
            width, height, _mode_scale = sized[name]
            found.append(
                Monitor(
                    name=name,
                    width=width,
                    height=height,
                    scale=float(scale),
                    x=int(x),
                    y=int(y),
                    logical_width=int(width / float(scale)),
                    logical_height=int(height / float(scale)),
                )
            )
    return found


def layout_size(layout: list[Monitor]) -> tuple[int, int]:
    """The whole desktop in logical pixels."""
    return (
        max((m.x + m.logical_width for m in layout), default=0),
        max((m.y + m.logical_height for m in layout), default=0),
    )


def crop_rect(
    name: str, layout: list[Monitor], image_size: tuple[int, int]
) -> tuple[int, int, int, int] | None:
    """Where the chosen screen sits inside the picture the portal took.

    GNOME renders the union of the logical layout and scales it up to the largest
    scale factor of all screens, so the factor between layout and picture is
    `picture_width / layout_width` — no per-screen guessing needed. Returns None
    when the screen is not in the layout (unplugged) or when the picture does not
    match the layout, because cropping the wrong rectangle is worse than keeping
    the whole picture.
    """
    chosen = next((m for m in layout if m.name == name), None)
    if chosen is None or not layout:
        return None
    layout_width, layout_height = layout_size(layout)
    image_width, image_height = image_size
    if layout_width <= 0 or layout_height <= 0 or image_width <= 0:
        return None
    factor = image_width / layout_width
    # A layout that does not explain the picture (scaling changed between the
    # two calls) would cut the wrong part out of it.
    if abs(image_height - layout_height * factor) > 2:
        log.info("layout %sx%s does not fit the picture %sx%s; keeping all of it",
                 layout_width, layout_height, image_width, image_height)
        return None
    return (
        round(chosen.x * factor),
        round(chosen.y * factor),
        round((chosen.x + chosen.logical_width) * factor),
        round((chosen.y + chosen.logical_height) * factor),
    )


def crop(png: bytes, rect: tuple[int, int, int, int]) -> bytes:
    """The picture, cut down to one screen."""
    return _encoded(_decoded(png).crop(rect))


def _decoded(png: bytes):
    """The picture as a Pillow image — the one place it is decoded."""
    from PIL import Image

    with Image.open(_buffer(png)) as image:
        return image.convert("RGB")


def _encoded(image) -> bytes:
    out = _buffer(b"")
    image.save(out, format="PNG")
    return out.getvalue()


def _buffer(data: bytes):
    import io

    return io.BytesIO(data)


def png_size(png: bytes) -> tuple[int, int]:
    """Width and height of a PNG, read from its header (no decoding)."""
    if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big"))


# --- silence --------------------------------------------------------------


# The two switches that make a picture invisible. Both live in the desktop, not
# in the portal: the Screenshot interface has no option for either.
#   event-sounds      → the camera-shutter sound (measured: seven notification
#                       streams on one snapshot, none with it off)
#   enable-animations → the white flash over all screens when the shot is taken
#                       (found by the user: with animations off the flash is
#                       gone while the sound still plays)
QUIET_SETTINGS = (
    ("org.gnome.desktop.sound", "event-sounds"),
    ("org.gnome.desktop.interface", "enable-animations"),
)

# The flash is drawn *after* the picture has been grabbed, so the settings are
# kept off for a moment past the portal's answer — restoring them the instant
# the file is written would let the flash through.
FLASH_GRACE_SECONDS = 0.25


@contextmanager
def _no_feedback():
    """No shutter sound and no white flash while the picture is taken.

    Both are drawn by the desktop, and the only switches that reach them are its
    own settings — global, which is why they are put back exactly as they were,
    in a `finally`, and why the window is one snapshot long. The price is that
    the rest of the desktop does without animations for those ~800 ms.
    """
    from guppi.services import settings as settings_service

    if settings_service.get("screen_silent") == "0":
        yield
        return
    saved: dict[tuple[str, str], str] = {}
    for schema, key in QUIET_SETTINGS:
        value = _gsettings("get", schema, key)
        if value is None or value == "false":
            continue  # already quiet, or no such setting on this desktop
        saved[(schema, key)] = value
        _set_setting(schema, key, "false")
    try:
        yield
        if saved:
            time.sleep(FLASH_GRACE_SECONDS)
    finally:
        for (schema, key), value in saved.items():
            _set_setting(schema, key, value)


def _set_setting(schema: str, key: str, value: str) -> None:
    _gsettings("set", schema, key, value)


def _gsettings(*args: str) -> str | None:
    """A gsettings call, or None where there is no gsettings (other desktops)."""
    try:
        done = subprocess.run(
            ["gsettings", *args], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.SubprocessError):
        log.warning("gsettings %s failed", " ".join(args), exc_info=True)
        return None
    if done.returncode != 0:
        log.warning("gsettings %s: %s", " ".join(args), done.stderr.strip())
        return None
    return done.stdout.strip() or None


# --- the text -------------------------------------------------------------


def ocr(png: bytes) -> tuple[str, bool]:
    """The text on the picture, and whether it was read with the weaker model.

    The lines keep their order (top to bottom) and their own breaks: a table is
    a table in the transcript too, and the model that condenses the meeting
    reads it as one. What the recognizer does not know — that a line is a
    heading, that three lines side by side are a table — is taken from the
    geometry of the boxes (services/ocr_layout.py).
    """
    engine, degraded = _recognizer()
    return structured_text(_read(engine, png)), degraded


# Fewer lines than this is "almost nothing": what an upside-down page gives.
ALMOST_NOTHING = 3
# A reading this unsure is noise. Measured (E91, orientation_probe): pages read
# the right way round score 0.89–0.90 on average, upside-down pages read as
# they are 0.58–0.75 — on 1 to 3 lines, so "almost nothing" alone missed one.
WEAK_SCORE = 0.8


def _score(entry) -> float:
    try:
        return float(entry[2] or 0)
    except (TypeError, ValueError, IndexError):
        return 0.0


def _lies_flat(entry) -> bool:
    """A line read the right way round lies in a box wider than tall."""
    try:
        xs = [float(point[0]) for point in entry[0]]
        ys = [float(point[1]) for point in entry[0]]
    except (TypeError, ValueError, IndexError):
        return True  # no box: nothing to judge by
    return (max(xs) - min(xs)) >= (max(ys) - min(ys))


def _sure_chars(result) -> float:
    """How much was read, and how surely: the characters weighed by their score —
    counted in flat boxes only, because a picture lying on its side reads in tall
    ones (E92)."""
    return sum(
        len(str(entry[1])) * _score(entry)
        for entry in (result or [])
        if len(entry) > 1 and _lies_flat(entry)
    )


# The turns tried for a picture that does not read as upright, counterclockwise.
TURNS = (90, 180, 270)


def _read(engine, png: bytes):
    """The recognizer's lines, from the picture as it is — or turned around.

    The engine runs without its angle classifier (see `_recognizer`), so it
    reads every line as upright. A screen always is: it reads surely, in flat
    boxes, once. A picture that is not upright gives itself away (measured,
    orientation_probe): upside down or turned by 90° it reads as a few stray,
    unsure words (mean score 0.58–0.75); turned by 270° it reads surely but in
    tall boxes — the recognizer turns tall crops itself — and loses up to a
    third of the lines. Then the picture is read turned by 90°, 180° and 270°
    too, and the reading with the most surely read characters in flat boxes is
    kept (journal E51, E91, E92).
    """
    result, _ = engine(png)
    result = result or []
    scores = [_score(entry) for entry in result]
    flat = sum(1 for entry in result if _lies_flat(entry))
    if (
        len(result) >= ALMOST_NOTHING
        and sum(scores) / len(scores) >= WEAK_SCORE
        and flat * 2 > len(result)
    ):
        return result
    best = result
    for turn in TURNS:
        try:
            turned, _ = engine(_turned_png(png, turn))
        except Exception:  # noqa: BLE001 — a picture that cannot be turned keeps the readings it has
            log.debug("could not turn the picture by %d°", turn, exc_info=True)
            continue
        if _sure_chars(turned) > _sure_chars(best):
            best = turned or []
    return best


def _shown_upright(data: bytes) -> bytes:
    """The picture as it is shown: a phone stores "turned" as an EXIF
    orientation and leaves the pixels as they were taken (E91). Pictures
    without one — every screen — are returned untouched."""
    from PIL import Image, ImageOps

    try:
        with Image.open(_buffer(data)) as image:
            if image.getexif().get(0x0112, 1) in (0, 1):
                return data
            return _encoded(ImageOps.exif_transpose(image).convert("RGB"))
    except Exception:  # noqa: BLE001 — what PIL cannot open goes on as it came
        return data


def structured_text(result) -> str:
    """The recognised page as structured text: headings, paragraphs, tables.

    A recognizer that returns lines without boxes still returns text — the
    structure is then simply left out.
    """
    text = ocr_layout.from_result(result)
    if not text:
        lines = [str(entry[1]).strip() for entry in (result or []) if len(entry) > 1]
        text = "\n".join(line for line in lines if line)
    return text


def _recognizer():
    """The OCR engine, with the Latin model when it can be had."""
    global _engine
    if _engine is not None:
        return _engine
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as error:  # the optional extra is not installed
        raise ScreenUnavailable(t("screen.no_ocr")) from error

    model, table = _fetch_model()
    # No angle classifier: it guesses per line whether the text stands upside
    # down, and on a screen it never does — the guess can only be wrong. It
    # was: a plain line of a wide desktop came back as "e e n e een" (score
    # 0.38) and was dropped; without it the line reads at 0.99, and a 6240 px
    # desktop is read in 3.0 s instead of 5.7 s (#1361, journal E51).
    # Upside-down photos are handled by `_read` turning the whole picture.
    if model is not None:
        _engine = (RapidOCR(use_angle_cls=False, rec_model_path=str(model), rec_keys_path=str(table)), False)
    else:
        # The bundled model does not know umlauts. Better than no text at all.
        _engine = (RapidOCR(use_angle_cls=False), True)
    # The same models on the NPU when there is one: ~5× faster and almost no
    # CPU (E74); each shape compiles once in the background, the CPU reads
    # until then.
    from guppi.services import ocr_npu

    if ocr_npu.npu_present():
        import rapidocr_onnxruntime

        bundled = Path(rapidocr_onnxruntime.__file__).parent / "models"
        rec_path = model if model is not None else bundled / "ch_PP-OCRv3_rec_infer.onnx"
        if ocr_npu.install(_engine[0], str(bundled / "ch_PP-OCRv3_det_infer.onnx"), str(rec_path)):
            log.info("ocr: the NPU reads screens (the CPU until a shape is compiled)")
    _engine = (_Detecting(_engine[0]), _engine[1])
    return _engine


# How sure the text detector has to be that a box is a line. RapidOCR's default
# is 0.5; on a photographed recipe the first line of a step — a large "2" in
# front of it — fell under it and was never read, though at 0.3 it reads at
# 0.98 (E94, the user's photo in #1430).
BOX_THRESH = 0.3


class _Detecting:
    """The engine, with the detector's threshold set for every call."""

    def __init__(self, engine):
        self.engine = engine

    def __call__(self, png, **kwargs):
        kwargs.setdefault("box_thresh", BOX_THRESH)
        return self.engine(png, **kwargs)

    def __getattr__(self, name):
        return getattr(self.engine, name)  # its recognizer, its sessions


def _fetch_model() -> tuple[Path | None, Path | None]:
    """The Latin recognition model, fetched once into the data dir."""
    model = paths.ocr_dir() / MODEL_NAME
    table = paths.ocr_dir() / DICT_NAME
    wanted = ((MODEL_URL, model, MODEL_SHA256), (DICT_URL, table, DICT_SHA256))
    try:
        for url, target, digest in wanted:
            if not (target.exists() and _sha256(target) == digest):
                _download(url, target, digest)
    except Exception:  # noqa: BLE001 — offline (or a changed file) is not a reason to have no OCR
        log.warning("could not fetch the OCR model; falling back to the bundled one", exc_info=True)
        for _, target, _ in wanted:
            target.unlink(missing_ok=True)
        return None, None
    return model, table


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, target: Path, digest: str) -> None:
    """Fetch to a sibling file and rename at the end, so an interrupted
    download never leaves a half model that the next start would happily use —
    and only a file with the expected checksum is renamed at all."""
    part = target.with_suffix(target.suffix + ".part")
    try:
        with requests.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True) as response:
            response.raise_for_status()
            with part.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 16):
                    handle.write(chunk)
        if _sha256(part) != digest:
            raise ValueError(f"{target.name}: checksum differs from the pinned one")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def frame(interactive: bool = False) -> tuple[bytes, bytes]:
    """A picture of the chosen screen, and its fingerprint.

    The fingerprint is what the automatic mode compares: cheap, and deaf to a
    blinking cursor (see `looks_different`).
    """
    from guppi.services import settings as settings_service

    chosen = settings_service.get("screen_monitor") or ""
    # The layout is read right before the picture: a monitor plugged in between
    # the two calls would otherwise cut the wrong rectangle out of it.
    layout = monitors(refresh=True) if chosen else []
    with _no_feedback():
        png = capture(interactive)
    # One decode for everything: a 6240x2160 PNG costs about a second to unpack,
    # and the automatic mode does this every interval — decoding it once for the
    # cut, once for the text and once for the comparison was most of the cost.
    image = _decoded(png)
    if chosen and layout:
        rect = crop_rect(chosen, layout, png_size(png))
        if rect is None:
            log.info("screen %r is not in the layout; keeping the whole picture", chosen)
        else:
            image = image.crop(rect)
    return _encoded(image), _fingerprint_of(image)


def snapshot_of(png: bytes) -> Snapshot:
    """The text on a picture, with the time it was read."""
    from guppi import device

    started = time.monotonic()
    if device.on_android():
        # No OCR model on the phone: the chat model the settings name reads the picture (task 1636). It turns and
        # inverts in its head, so the picture goes as it came.
        from guppi.llm.cloud_media import read_image

        text = read_image(png)
        log.info("picture read in the cloud: %d bytes, %d characters in %.1fs", len(png), len(text),
                 time.monotonic() - started)
        return Snapshot(at=datetime.now(), text=text, png=png)
    png = _shown_upright(png)
    text, degraded = ocr(png)
    if not text.strip():
        # Dark editors and dark slides are light text on a dark ground; the
        # recognizer is happier with the inverted picture. Only tried when the
        # first pass found nothing, so a normal screen pays nothing.
        try:
            inverted_text, inverted_degraded = ocr(_inverted_png(png))
        except Exception:  # noqa: BLE001 — an unreadable picture keeps the first result
            log.debug("could not invert the screen picture", exc_info=True)
        else:
            if inverted_text.strip():
                text, degraded = inverted_text, inverted_degraded
    log.info("screen snapshot: %d bytes, %d characters in %.1fs", len(png), len(text),
             time.monotonic() - started)
    return Snapshot(at=datetime.now(), text=text, png=png, degraded=degraded)


def _turned_png(png: bytes, turn: int = 180) -> bytes:
    """The picture turned counterclockwise by `turn` degrees, the canvas following."""
    from PIL import Image

    with Image.open(_buffer(png)) as image:
        return _encoded(image.convert("RGB").rotate(turn, expand=True))


def _inverted_png(png: bytes) -> bytes:
    from PIL import Image, ImageOps

    with Image.open(_buffer(png)) as image:
        return _encoded(ImageOps.invert(image.convert("RGB")))


def take(interactive: bool = False) -> Snapshot:
    """A picture of the chosen screen, with its text. Raises ScreenUnavailable."""
    png, _ = frame(interactive)
    return snapshot_of(png)


def take_with_fallback(interactive: bool = False) -> Snapshot:
    """A text capture that survives a wrong or stale monitor rectangle.

    The configured screen is tried first. If that crop contains no text at all,
    the whole desktop is read before the app claims there is nothing on the
    screen — a monitor that is unplugged, renamed or scaled differently would
    otherwise turn every manual capture into "no text found".
    """
    shot = take(interactive)
    if shot.text.strip():
        return shot
    from guppi.services import settings as settings_service

    if not (settings_service.get("screen_monitor") or ""):
        return shot
    with _no_feedback():
        png = capture(interactive)
    fallback = snapshot_of(png)
    return fallback if fallback.text.strip() else shot


# --- did the screen change? -----------------------------------------------

# The picture is shrunk to 320 pixels wide and compared cell by cell. A coarse
# thumbnail (32x32) is useless here: measured on slide-like pictures, a
# *completely different slide* scores 0.3 mean difference, because the white
# background dominates — the text that changed is averaged away. At 320 wide the
# text survives, and counting cells that differ by more than CHANGE_DELTA
# separates the cases cleanly (measured, 1920x1080):
#
#   same slide            0 cells      clock ticking          0
#   different slide     358 cells      mouse pointer          0
#   one more slide line 126 cells
#   one new chat message 141 cells
FINGERPRINT_WIDTH = 320
CHANGE_DELTA = 32
MIN_CHANGED_CELLS = 40


def fingerprint(png: bytes) -> bytes:
    """The picture as a 320-pixel-wide grey strip — small enough to compare."""
    return _fingerprint_of(_decoded(png))


def _fingerprint_of(image) -> bytes:
    """The comparison strip, from an image that is already decoded."""
    from PIL import Image

    grey = image.convert("L")
    height = max(1, round(grey.height * FINGERPRINT_WIDTH / grey.width))
    return grey.resize((FINGERPRINT_WIDTH, height), Image.BILINEAR).tobytes()


def looks_different(before: bytes, after: bytes) -> bool:
    """Whether enough of the screen changed to be worth a picture.

    Blunt on purpose: a clock ticking or a cursor blinking changes a handful of
    cells, a new slide hundreds. Nothing here tries to understand *what* changed.
    """
    if not before or not after or len(before) != len(after):
        return True
    changed = sum(1 for a, b in zip(before, after) if abs(a - b) > CHANGE_DELTA)
    return changed >= MIN_CHANGED_CELLS


# --- automatic pictures ---------------------------------------------------

# Below this, "automatic" is a screen recording with extra steps: a picture
# costs about half a second and its text another two.
MIN_AUTO_SECONDS = 10
DEFAULT_AUTO_SECONDS = 60
# A meeting can run for hours with a video playing — one picture per interval is
# bounded by the interval, but a small interval must not fill the disk.
MAX_AUTO_SNAPSHOTS = 120


def auto_interval() -> float:
    """Seconds between two automatic checks, or 0 when they are off."""
    from guppi.services import settings as settings_service

    raw = (settings_service.get("screen_auto") or "").strip()
    try:
        seconds = int(float(raw))  # "90" and a hand-edited "90.0" alike
    except ValueError:
        return 0.0
    return float(seconds) if seconds >= MIN_AUTO_SECONDS else 0.0


# --- what is kept, and where ---------------------------------------------


def _sidecar(key: str) -> Path:
    """`key` is the name the recording is stored under, so a picture can never
    be filed under a capture number that a later database would hand out
    again — exactly the trap the audio file name avoids by carrying a
    timestamp."""
    return paths.screen_dir() / f"{key}-screen.json"


def save(key: str, snapshots: list[Snapshot]) -> None:
    """Write the pictures next to the recording and remember their text.

    The pictures are the evidence, the transcript is the account: the text goes
    into the transcript (where it is searched and summarised), the file stays
    next to the audio so the claim can be checked.
    """
    if not snapshots:
        return
    entries = []
    for index, shot in enumerate(snapshots):
        picture = paths.screen_dir() / f"{key}-screen-{index}.png"
        try:
            picture.write_bytes(shot.png)
        except OSError:  # noqa: PERF203 — the text is worth more than the file
            log.warning("could not write screen picture %s", picture, exc_info=True)
            picture = None
        entries.append(
            {
                "at": shot.at.isoformat(timespec="seconds"),
                "text": shot.text,
                "path": str(picture) if picture else None,
                "degraded": shot.degraded,
            }
        )
    try:
        _sidecar(key).write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    except OSError:
        log.warning("could not write screen sidecar for %s", key, exc_info=True)


def stored(key: str) -> list[dict]:
    """What was recorded for a capture: [{"at", "text", "path", "degraded"}]."""
    sidecar = _sidecar(key)
    if not sidecar.exists():
        return []
    try:
        return json.loads(sidecar.read_text())
    except (OSError, ValueError):
        log.warning("unreadable screen sidecar %s", sidecar, exc_info=True)
        return []


def sidecar_of(key: str) -> Path:
    """The file the snapshot texts are kept in — one per capture."""
    return _sidecar(key)


def count(key: str) -> int:
    return len(stored(key))


def section(key: str) -> str:
    """The snapshots as transcript blocks: when taken, and what was on screen."""
    entries = stored(key)
    if not entries:
        return ""
    label = t("meeting.screen.label")
    blocks = []
    for entry in entries:
        clock = entry["at"][11:16]  # ISO timestamp → HH:MM
        blocks.append(f"{label} ({clock}):\n{entry['text']}".rstrip())
    return "\n\n".join(blocks)


def forget(key: str) -> None:
    """Delete the pictures and the sidecar of a capture that is going away."""
    for entry in stored(key):
        path = entry.get("path")
        if not path:
            continue
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:  # noqa: PERF203 — a locked file must not stop the clear
            log.warning("could not remove screen picture %s", path, exc_info=True)
    try:
        _sidecar(key).unlink(missing_ok=True)
    except OSError:
        log.warning("could not remove screen sidecar for %s", key, exc_info=True)
