"""Fast, foreground-game-only screenshots for the input bridge."""

import ctypes
import io
import sys
import threading
from ctypes import wintypes

from mcp.server.fastmcp import Image


def foreground_client_region() -> tuple[int, dict[str, int]]:
    """Return the foreground window id and its client area in desktop pixels."""
    if sys.platform.startswith("linux"):
        import game_input_x11
        return game_input_x11.foreground_client_region()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    hwnd = user32.GetForegroundWindow()
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not hwnd or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise OSError("Cannot locate the foreground game client area.")
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise OSError("Cannot locate the game on the desktop.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 2 or height < 2:
        raise ValueError("The game is minimized or has no visible client area.")
    return hwnd, {"left": origin.x, "top": origin.y, "width": width, "height": height}


ZOOM_TARGET = 768
MAX_ZOOM = 4
MAX_VIEW_WIDTH = 1280
MIN_VIEW_WIDTH = 320


VIEW_FORMATS = ("jpeg", "png", "webp")
JPEG_QUALITY = 70
WEBP_QUALITY = 85
_captures = threading.local()


def open_capture():
    """Screen capture handle; newer mss names the class MSS and deprecates mss()."""
    import mss
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def grab_region(region: dict):
    """Grab desktop pixels with a capture handle kept open between calls.

    Opening a handle costs a few milliseconds each time. mss handles belong to
    the thread that made them, so each thread keeps its own; a failed grab
    drops the handle and tries once more with a fresh one (display changes).
    """
    import mss
    for attempt in (0, 1):
        cached = getattr(_captures, "handle", None)
        if cached is None or cached[0] is not mss:
            cached = (mss, open_capture())
            _captures.handle = cached
        try:
            return cached[1].grab(region)
        except Exception:
            _captures.handle = None
            try:
                cached[1].close()
            except Exception:
                pass
            if attempt:
                raise


def grab_frame(region: dict):
    """The region as a Pillow RGB image."""
    from PIL import Image as PillowImage
    shot = grab_region(region)
    return PillowImage.frombytes("RGB", shot.size, shot.raw, "raw", "BGRX")


def validate_view_format(value) -> str:
    """jpeg is smallest for 3D scenes; png or webp keep small text and UI sharper."""
    if value is None:
        return "jpeg"
    if value not in VIEW_FORMATS:
        raise ValueError("view_format must be jpeg, png or webp.")
    return value


def validate_view_max_width(value) -> int:
    """Smaller images are quicker for an assistant to read; zoom_view restores detail."""
    if value is None:
        return 480
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_VIEW_WIDTH <= value <= MAX_VIEW_WIDTH:
        raise ValueError(f"view_max_width must be a whole number from {MIN_VIEW_WIDTH} to {MAX_VIEW_WIDTH}.")
    return value


def capture_game_view(expected_hwnd: int, require_focus, crop: dict | None = None,
                      max_width: int = MAX_VIEW_WIDTH, image_format: str = "jpeg",
                      on_frame=None, omit=None) -> tuple[Image | None, dict]:
    """Capture the foreground game, or with crop (client pixels) an enlarged part of it.

    on_frame, if given, receives the full-size captured frame before it is shrunk
    and encoded (used to compare it with the view before an action)."""
    from PIL import Image as PillowImage

    require_focus()
    hwnd, region = foreground_client_region()
    if hwnd != expected_hwnd:
        raise ValueError("The foreground game window changed; no screenshot was captured.")
    grab = region
    if crop is not None:
        if (crop["left"] < 0 or crop["top"] < 0 or crop["width"] < 1 or crop["height"] < 1
                or crop["left"] + crop["width"] > region["width"]
                or crop["top"] + crop["height"] > region["height"]):
            raise ValueError("The zoom area must stay inside the game window.")
        grab = {"left": region["left"] + crop["left"], "top": region["top"] + crop["top"],
                "width": crop["width"], "height": crop["height"]}
    shot = grab_region(grab)
    require_focus()
    current_hwnd, current_region = foreground_client_region()
    if current_hwnd != hwnd or current_region != region:
        raise ValueError("The game window changed during capture; the image was discarded.")
    frame = PillowImage.frombytes("RGB", shot.size, shot.raw, "raw", "BGRX")
    if on_frame is not None and crop is None:
        on_frame(frame)
    if crop is not None:
        # Whole-pixel enlargement keeps small text and grid lines sharp.
        factor = max(1, min(MAX_ZOOM, ZOOM_TARGET // max(frame.width, frame.height)))
        if factor > 1:
            frame = frame.resize((frame.width * factor, frame.height * factor), PillowImage.NEAREST)
        if frame.width > MAX_VIEW_WIDTH:
            frame = frame.resize((MAX_VIEW_WIDTH, round(frame.height * MAX_VIEW_WIDTH / frame.width)))
        output = io.BytesIO()
        frame.save(output, format="PNG", optimize=True)
        data = output.getvalue()
        return Image(data=data, format="png"), {
            "source_width": region["width"], "source_height": region["height"],
            "zoom_source": dict(crop), "image_width": frame.width, "image_height": frame.height,
            "image_bytes": len(data), "capture_scope": "zoomed_game_region",
        }
    max_width = validate_view_max_width(max_width)
    if frame.width > max_width:
        frame = frame.resize((max_width, max(2, round(frame.height * max_width / frame.width))))
    image_format = validate_view_format(image_format)
    if omit and omit(frame, region):
        return None, dict(source_width=region["width"], source_height=region["height"],
                          image_width=frame.width, image_height=frame.height,
                          image_bytes=0, image_format=image_format, capture_scope="foreground_game_client")
    output = io.BytesIO()
    if image_format == "png":
        frame.save(output, format="PNG", compress_level=3)
    elif image_format == "webp":
        frame.save(output, format="WEBP", quality=WEBP_QUALITY, method=2)
    else:
        frame.save(output, format="JPEG", quality=JPEG_QUALITY)
    data = output.getvalue()
    return Image(data=data, format=image_format), {
        "source_width": region["width"], "source_height": region["height"],
        "image_width": frame.width, "image_height": frame.height,
        "image_bytes": len(data), "image_format": image_format,
        "capture_scope": "foreground_game_client",
    }
