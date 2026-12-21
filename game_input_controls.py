"""Safety checks shared by the local game-input MCP server."""

import time
import json
import threading
from pathlib import Path
from collections.abc import Callable

MAX_HOLD_MS = 2000
MAX_MOUSE_DELTA = 600

# Input profiles are selected from the checked foreground title. Unknown games
# use physical keyboard input and are explicitly marked as unverified.
GAME_PROFILES = {
    "online_mode": {
        "window_title": "Online Mode", "keyboard_backend": "sendinput_scancode",
        "movement": "WASD", "camera": "relative mouse", "interact": "server binding",
        "jump": "Space", "menu": "Escape", "sprint": "Shift+W",
        "sprint_key": "shift",
    },
    "legacy_camera_mode": {
        "window_title": "Legacy Camera Mode", "keyboard_backend": "sendinput_scancode",
        "movement": "WASD", "camera": "relative mouse", "interact": "context binding",
        "jump": "Space", "menu": "Escape", "sprint": "Shift+W",
        "sprint_key": "shift",
    },
    "alternate_camera_mode": {
        "window_title": "Alternate Camera Mode", "keyboard_backend": "sendinput_scancode",
        "movement": "W/S forward/back; Q/E strafe; A/D turn",
        "jump": "Space", "interact": "F", "menu": "Escape", "sprint": None,
        "sprint_key": None, "movement_keys": ["w", "s", "a", "d", "q", "e", "space"],
    },
    "pointer_mode": {
        "window_title": "Pointer Mode", "keyboard_backend": "sendinput_scancode",
        "movement": "WASD", "camera": "pointer", "interact": "right mouse",
        "use_tool": "left mouse", "menu": "E", "sprint": None,
        "sprint_key": None,
    },
    "camera_mode": {
        "window_title": "Camera Mode", "keyboard_backend": "pyautogui_virtual_key",
        "movement": "WASD", "camera": "relative mouse", "interact": "right mouse",
        "use_tool": "left mouse", "menu": "E", "sprint": "Ctrl+W",
        "sprint_key": "ctrl",
    },
}
# Keys that make up a profile's input, as opposed to its descriptive bindings.
PROFILE_SETTINGS = {"window_title", "window_titles", "keyboard_backend", "relative_mouse_mode",
                    "sprint_key", "movement_keys", "hotbar_keys"}
BUILTIN_PROFILES = {name: dict(profile) for name, profile in GAME_PROFILES.items()}
SETTINGS_PATH = Path(__file__).with_name("input-settings.local.json")
MAX_SETTINGS_BYTES = 32768
MAX_LOCAL_PROFILES = 32
_settings_lock = threading.Lock()
_settings_stamp = None


def _text(value, name: str, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"{name} must be nonempty text of at most {limit} characters.")
    return value.strip()


def _key_list(value, name: str, *, limit: int) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= limit:
        raise ValueError(f"{name} must be a list of 1 to {limit} keys.")
    return list(dict.fromkeys(validate_key(key) for key in value))


def _common_settings(entry: dict, style_default: str = "camera") -> tuple[str, dict]:
    style = entry.get("input_style", style_default)
    if style not in ("pointer", "camera"):
        raise ValueError("input_style must be pointer or camera.")
    backend = entry.get("keyboard_backend", "sendinput_scancode")
    if backend not in ("sendinput_scancode", "pyautogui_virtual_key"):
        raise ValueError("Unsupported keyboard_backend.")
    mouse_mode = entry.get("relative_mouse_mode", "no_coalesce")
    if mouse_mode not in ("plain", "no_coalesce"):
        raise ValueError("relative_mouse_mode must be plain or no_coalesce.")
    return style, {"keyboard_backend": backend, "relative_mouse_mode": mouse_mode}


def parse_profile(entry: dict) -> tuple[str, dict]:
    """Validate one per-game profile from the settings file; it never grants permission."""
    allowed = {"name", "window_titles", "input_style", "keyboard_backend", "relative_mouse_mode",
               "sprint_key", "movement_keys", "hotbar_keys", "bindings"}
    if not isinstance(entry, dict) or set(entry) - allowed:
        raise ValueError("A profile accepts " + ", ".join(sorted(allowed)) + " only.")
    name = _text(entry.get("name"), "Profile name", 60)
    if name in BUILTIN_PROFILES or name == "unverified":
        raise ValueError(f"Profile name {name} is reserved.")
    titles = entry.get("window_titles")
    if not isinstance(titles, list) or not 1 <= len(titles) <= 8:
        raise ValueError("window_titles must list 1 to 8 window titles.")
    titles = [_text(title, "Each window title") for title in titles]
    if any(len(title) < MIN_WINDOW_MATCH for title in titles):
        raise ValueError(f"Window titles need at least {MIN_WINDOW_MATCH} characters.")
    style, profile = _common_settings(entry)
    base = BUILTIN_PROFILES["pointer_mode" if style == "pointer" else "camera_mode"]
    profile.update(window_title=titles[0], window_titles=titles,
                   sprint_key=base["sprint_key"], camera=base["camera"])
    if "sprint_key" in entry:
        sprint = entry["sprint_key"]
        profile["sprint_key"] = None if sprint is None else validate_key(sprint)
    if "movement_keys" in entry:
        profile["movement_keys"] = _key_list(entry["movement_keys"], "movement_keys", limit=12)
    if "hotbar_keys" in entry:
        profile["hotbar_keys"] = _key_list(entry["hotbar_keys"], "hotbar_keys", limit=MAX_HOTBAR_SLOTS)
    bindings = entry.get("bindings", {})
    if not isinstance(bindings, dict) or len(bindings) > 24:
        raise ValueError("bindings must map up to 24 action names to short descriptions.")
    for action, meaning in bindings.items():
        if action in PROFILE_SETTINGS:
            raise ValueError(f"{action} is a profile setting, not a binding description.")
        profile[_text(action, "A binding name", 40)] = _text(meaning, "A binding description", 80)
    return name, profile


def load_local_settings(path: Path = None) -> dict:
    """Read input-settings.local.json: a list of per-game profiles, or the older single
    window_title form. Returns profiles to place before the built-in ones."""
    path = path or SETTINGS_PATH
    if path.stat().st_size > MAX_SETTINGS_BYTES:
        raise ValueError("Input settings are too large.")
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(settings, dict) and set(settings) == {"profiles"}:
        entries = settings["profiles"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_LOCAL_PROFILES:
            raise ValueError(f"profiles must list 1 to {MAX_LOCAL_PROFILES} game profiles.")
        local = {}
        for entry in entries:
            name, profile = parse_profile(entry)
            if name in local:
                raise ValueError(f"Profile name {name} is used twice.")
            local[name] = profile
        return {"local": local, "overrides": {}}
    if not isinstance(settings, dict) or set(settings) - {"window_title", "input_style", "keyboard_backend", "relative_mouse_mode"}:
        raise ValueError("Input settings accept a profiles list, or window_title, input_style, "
                         "keyboard_backend and relative_mouse_mode.")
    title = _text(settings.get("window_title"), "window_title")
    style, common = _common_settings(settings)
    key = "pointer_mode" if style == "pointer" else "camera_mode"
    return {"local": {}, "overrides": {key: dict(BUILTIN_PROFILES[key], window_title=title, **common)}}


def reload_settings_if_changed(path: Path = None) -> None:
    """Pick up edits to the settings file without restarting the server. An invalid
    edit raises, so no input is sent with half-understood controls."""
    global _settings_stamp
    path = path or SETTINGS_PATH
    with _settings_lock:
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            stamp = None
        if stamp == _settings_stamp:
            return
        loaded = load_local_settings(path) if stamp is not None else {"local": {}, "overrides": {}}
        merged = dict(loaded["local"])
        for name, profile in BUILTIN_PROFILES.items():
            merged[name] = loaded["overrides"].get(name, dict(profile))
        GAME_PROFILES.clear()
        GAME_PROFILES.update(merged)
        _settings_stamp = stamp


UNVERIFIED_PROFILE = {"keyboard_backend": "sendinput_scancode", "sprint_key": "ctrl"}


def game_profile_for_window(title: str) -> tuple[str, dict]:
    """First profile with a title contained in the window title; window_title in the
    result is the title that matched."""
    if SETTINGS_PATH.exists() or _settings_stamp is not None:
        reload_settings_if_changed()
    for name, profile in GAME_PROFILES.items():
        for expected in profile.get("window_titles") or [profile["window_title"]]:
            if expected.casefold() in title.casefold():
                return name, dict(profile, window_title=expected)
    return "unverified", dict(UNVERIFIED_PROFILE)


def movement_keys_for(profile: dict) -> set[str]:
    return set(profile.get("movement_keys") or MOVEMENT_KEYS)


def hotbar_keys_for(profile: dict) -> list[str]:
    return list(profile.get("hotbar_keys") or DEFAULT_HOTBAR_KEYS)


def sprint_key_for(profile: dict) -> str | None:
    return profile.get("sprint_key", "ctrl")


def check_profile_keys(keys: list[str], profile_name: str, profile: dict) -> None:
    """Refuse held keys this game's profile does not list as movement keys; sends nothing."""
    allowed = movement_keys_for(profile)
    extra = [key for key in keys if key not in allowed]
    if extra:
        raise ValueError(f"{', '.join(extra).upper()} is not a movement key in the {profile_name} profile "
                         f"(allowed: {', '.join(sorted(allowed))}). No input was sent.")


def resolve_step_for_profile(step: dict, profile_name: str, profile: dict) -> dict:
    """Turn sprint and hotbar requests into this game's keys before any input."""
    check_profile_keys(step["keys"], profile_name, profile)
    keys = list(step["keys"])
    if step["sprint"]:
        sprint = sprint_key_for(profile)
        if sprint is None:
            raise ValueError(f"The {profile_name} profile has no sprint key. Use sprint=false; no input was sent.")
        other = {"shift": "ctrl", "ctrl": "shift"}.get(sprint)
        if other in keys:
            raise ValueError(f"Sprint ({sprint.upper()}) cannot be combined with {other.upper()} here; no input was sent.")
        keys = list(dict.fromkeys([*keys, sprint]))
        if len(keys) > 4:
            raise ValueError("Too many keys held at once; no input was sent.")
    slot_key = None
    if step["slot"] is not None:
        hotbar = hotbar_keys_for(profile)
        if step["slot"] > len(hotbar):
            raise ValueError(f"The {profile_name} profile has {len(hotbar)} hotbar slots; no input was sent.")
        slot_key = hotbar[step["slot"] - 1]
    return {**step, "keys": keys, "slot_key": slot_key}

def control_settings_for_window(title: str) -> dict | None:
    """Describe configured input without sending or claiming to verify it."""
    if not title:
        return None
    name, profile = game_profile_for_window(title)
    return {
        "profile": name,
        "keyboard_backend": profile["keyboard_backend"],
        "relative_mouse_mode": relative_mouse_mode_for_window(title),
        "bindings": {key: value for key, value in profile.items() if key not in PROFILE_SETTINGS},
        "sprint_key": sprint_key_for(profile),
        "movement_keys": sorted(movement_keys_for(profile)),
        "hotbar_keys": hotbar_keys_for(profile),
        "limits": {"max_hold_ms": MAX_HOLD_MS, "max_mouse_delta": MAX_MOUSE_DELTA,
                   "max_sequence_steps": MAX_SEQUENCE_STEPS, "max_sequence_ms": MAX_SEQUENCE_MS},
        "runtime_verified": False,
        "controls_authorized": False,
        "notice": "Configuration only; verify actual movement and camera response after an authorized action.",
    }


def relative_mouse_mode_for_window(title: str) -> str:
    """Select event delivery without changing any input limits."""
    _, profile = game_profile_for_window(title)
    return profile.get("relative_mouse_mode", "no_coalesce")

KEY_ALIASES = {
    "spacebar": "space",
    "esc": "escape",
    "return": "enter",
    "control": "ctrl",
    "slash": "/", "minus": "-", "equals": "=", "comma": ",",
    "period": ".", "backslash": "\\",
}
ALLOWED_KEYS = {
    "w", "a", "s", "d", "space", "shift", "ctrl", "e", "q", "f", "r",
    "escape", "enter", "tab", "up", "down", "left", "right",
    *"abcdefghijklmnopqrstuvwxyz0123456789",
    "backspace", "delete", "home", "end", "pageup", "pagedown",
    "/", "-", "=", ",", ".", "\\",
    *(f"f{number}" for number in range(1, 13)),
}
ALLOWED_MOUSE_BUTTONS = {"left", "right", "middle"}
MOVEMENT_KEYS = {"w", "a", "s", "d", "space", "shift", "ctrl"}
OPPOSING_KEYS = ({"w", "s"}, {"a", "d"}, {"q", "e"})
DEFAULT_HOTBAR_KEYS = [str(number) for number in range(1, 10)]
MAX_HOTBAR_SLOTS = 10
MAX_CHORD_KEYS = 4
MAX_TEXT_LENGTH = 200

STEP_DEFAULTS = {
    "keys": [], "dx": 0, "dy": 0, "duration_ms": 160, "sprint": False,
    "button": None, "click_ms": 140, "clicks": 1, "slot": None, "settle_ms": 200,
    "tap_keys": None,
    "turn_first": False, "turn_ms": 140, "tap": None, "tap_ms": 140,
    "pointer_x": None, "pointer_y": None, "view_width": None, "view_height": None,
    "scroll": None, "drag_to_x": None, "drag_to_y": None, "drag_ms": 300,
}
DOUBLE_CLICK_GAP_MS = 50
MAX_SCROLL_CLICKS = 10
SCROLL_CLICK_MS = 20
MIN_WINDOW_MATCH = 3
MAX_SEQUENCE_STEPS = 3
MAX_SEQUENCE_MS = 8000


def validate_step_options(options: dict) -> dict:
    """Validate an entire action before any input, including optional targeting."""
    if not isinstance(options, dict) or set(options) - set(STEP_DEFAULTS):
        raise ValueError("An action contains unsupported options.")
    result = {**STEP_DEFAULTS, **{key: value for key, value in options.items()
                                  if not (key == "keys" and value is None)}}
    result["keys"] = validate_movement_keys(result["keys"])
    result["dx"], result["dy"] = validate_mouse_delta(result["dx"], result["dy"])
    for field in ("duration_ms", "click_ms", "turn_ms", "tap_ms", "drag_ms"):
        result[field] = validate_duration_ms(result[field])
    for field in ("sprint", "turn_first"):
        if not isinstance(result[field], bool):
            raise ValueError(f"{field} must be true or false.")
    if result["sprint"] and "w" not in result["keys"]:
        raise ValueError("Sprint requires W; the sprint key itself comes from the game's profile.")
    if result["button"] is not None:
        result["button"] = validate_mouse_button(result["button"])
    clicks = result["clicks"]
    if isinstance(clicks, bool) or clicks not in (1, 2):
        raise ValueError("clicks must be 1 or 2 (double-click).")
    if clicks == 2 and result["button"] is None:
        raise ValueError("A double-click needs a button.")
    slot = result["slot"]
    if slot is not None and (isinstance(slot, bool) or not isinstance(slot, int) or not 1 <= slot <= MAX_HOTBAR_SLOTS):
        raise ValueError(f"Hotbar slot must be an integer from 1 to {MAX_HOTBAR_SLOTS}.")
    if result["tap_keys"] is not None:
        result["tap_keys"] = validate_chord(result["tap_keys"])
    settle = result["settle_ms"]
    if isinstance(settle, bool) or not isinstance(settle, int) or not 0 <= settle <= 500:
        raise ValueError("Render wait must be an integer from 0 to 500 ms.")
    if result["tap"] is not None:
        result["tap"] = validate_key(result["tap"])
    point_fields = ("pointer_x", "pointer_y", "view_width", "view_height")
    if any(result[field] is not None for field in point_fields):
        if any(isinstance(result[field], bool) or not isinstance(result[field], int) for field in point_fields):
            raise ValueError("Pointer targeting requires integer x, y, view_width and view_height.")
        if not 2 <= result["view_width"] <= 1280 or not 2 <= result["view_height"] <= 8192:
            raise ValueError("Use the dimensions of the latest bridge image.")
        if not 0 <= result["pointer_x"] < result["view_width"] or not 0 <= result["pointer_y"] < result["view_height"]:
            raise ValueError("The pointer target must stay inside the game image.")
        if result["dx"] or result["dy"]:
            raise ValueError("Use either pointer targeting or relative camera movement in an action.")
    drag_fields = (result["drag_to_x"], result["drag_to_y"])
    if any(value is not None for value in drag_fields):
        if any(isinstance(value, bool) or not isinstance(value, int) for value in drag_fields):
            raise ValueError("A drag needs integer drag_to_x and drag_to_y.")
        if result["pointer_x"] is None:
            raise ValueError("A drag starts at pointer_x/pointer_y; give the start point too.")
        if clicks == 2:
            raise ValueError("Use either a double-click or a drag in an action.")
        if not 0 <= result["drag_to_x"] < result["view_width"] or not 0 <= result["drag_to_y"] < result["view_height"]:
            raise ValueError("The drag target must stay inside the game image.")
        result["button"] = result["button"] or "left"
    scroll = result["scroll"]
    if scroll is not None:
        if isinstance(scroll, bool) or not isinstance(scroll, int) or not 1 <= abs(scroll) <= MAX_SCROLL_CLICKS:
            raise ValueError(f"scroll must be a whole number of wheel clicks from -{MAX_SCROLL_CLICKS} to {MAX_SCROLL_CLICKS}, not zero.")
    return result


def is_drag(step: dict) -> bool:
    return step["drag_to_x"] is not None


def step_budget_ms(step: dict) -> int:
    """Upper bound of requested input and render waits, excluding capture overhead."""
    budget = step["duration_ms"] if step["keys"] or step["dx"] or step["dy"] else 0
    if step["turn_first"] and step["keys"] and (step["dx"] or step["dy"]):
        budget += step["turn_ms"]
    if is_drag(step):
        budget += step["drag_ms"]
    elif step["button"] is not None:
        budget += step["click_ms"] * step["clicks"] + DOUBLE_CLICK_GAP_MS * (step["clicks"] - 1)
    budget += SCROLL_CLICK_MS * abs(step["scroll"]) if step["scroll"] is not None else 0
    budget += step["tap_ms"] if step["tap"] is not None else 0
    budget += step["tap_ms"] if step["tap_keys"] is not None else 0
    budget += 140 if step["slot"] is not None else 0
    budget += 60 if step["pointer_x"] is not None else 0
    return budget + step["settle_ms"]


def validate_sequence_steps(steps: list[dict]) -> list[dict]:
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_SEQUENCE_STEPS:
        raise ValueError(f"Provide one to {MAX_SEQUENCE_STEPS} short actions.")
    result = [validate_step_options(step) for step in steps]
    if sum(step_budget_ms(step) for step in result) > MAX_SEQUENCE_MS:
        raise ValueError(f"The combined requested action time is limited to {MAX_SEQUENCE_MS} ms.")
    return result


def all_movement_keys() -> set[str]:
    """Every key some profile may hold; each game's own list is checked once its window is known."""
    if SETTINGS_PATH.exists() or _settings_stamp is not None:
        reload_settings_if_changed()   # a key added to the settings file is usable at once
    keys = set(MOVEMENT_KEYS)
    for profile in GAME_PROFILES.values():
        keys.update(profile.get("movement_keys") or ())
        if profile.get("sprint_key"):
            keys.add(profile["sprint_key"])   # held by sprint: true, listed or not
    return keys


def validate_movement_keys(keys: list[str]) -> list[str]:
    if keys is None:
        keys = []
    if not isinstance(keys, list) or len(keys) > 4:
        raise ValueError("Provide up to four movement keys as a list.")
    normalized = list(dict.fromkeys(validate_key(key) for key in keys))
    allowed = all_movement_keys()
    if any(key not in allowed for key in normalized):
        raise ValueError("Coordinated input accepts movement keys only: W, A, S, D, Space, Shift, Ctrl"
                         + (", or a profile's own movement keys." if allowed - MOVEMENT_KEYS else "."))
    if any(pair <= set(normalized) for pair in OPPOSING_KEYS):
        raise ValueError("Opposing movement directions cannot be held together.")
    return normalized


def validate_chord(keys: list[str]) -> list[str]:
    """Two to four keys pressed in order and released in reverse, such as Shift+Tab."""
    if not isinstance(keys, list) or not 2 <= len(keys) <= MAX_CHORD_KEYS:
        raise ValueError(f"tap_keys takes 2 to {MAX_CHORD_KEYS} keys, such as [\"shift\", \"tab\"].")
    normalized = [validate_key(key) for key in keys]
    if len(set(normalized)) != len(normalized):
        raise ValueError("tap_keys lists a key twice.")
    return normalized


def validate_text(text: str) -> str:
    """Printable characters for a name, chat or search field; no Enter or Tab."""
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_TEXT_LENGTH:
        raise ValueError(f"Text must be 1 to {MAX_TEXT_LENGTH} characters.")
    if any(not (32 <= ord(character) < 127) for character in text):
        raise ValueError("Text may contain printable ASCII characters only; tap Enter separately to send it.")
    return text


def validate_target(expected_window: str, active_window: str) -> bool:
    expected = str(expected_window).strip()
    active = str(active_window).strip()
    if not expected:
        raise ValueError("Provide the expected game window title.")
    if len(expected) < MIN_WINDOW_MATCH:
        raise ValueError(f"Use at least {MIN_WINDOW_MATCH} characters of the game window title; "
                         "shorter text could match unrelated windows. No input was sent.")
    if not active or expected.casefold() not in active.casefold():
        raise ValueError("The active window does not match the requested game window; no input was sent.")
    return True


def validate_key(key: str) -> str:
    normalized = str(key).strip().casefold()
    normalized = KEY_ALIASES.get(normalized, normalized)
    if normalized not in ALLOWED_KEYS:
        raise ValueError("Unsupported key. Use a listed game key such as W, A, S, D, Space, Shift, E, or Escape.")
    return normalized


def validate_duration_ms(duration_ms: int) -> int:
    if isinstance(duration_ms, bool) or not isinstance(duration_ms, int):
        raise ValueError("Hold duration must be a whole number of milliseconds.")
    if duration_ms < 1 or duration_ms > MAX_HOLD_MS:
        raise ValueError(f"Hold duration must be between 1 and {MAX_HOLD_MS} ms.")
    return duration_ms


def validate_mouse_delta(dx: int, dy: int) -> tuple[int, int]:
    for value in (dx, dy):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Mouse movement must use whole-pixel offsets.")
        if abs(value) > MAX_MOUSE_DELTA:
            raise ValueError(f"Mouse movement per call is limited to {MAX_MOUSE_DELTA} pixels per axis.")
    return dx, dy


def validate_mouse_button(button: str) -> str:
    normalized = str(button).strip().casefold()
    if normalized not in ALLOWED_MOUSE_BUTTONS:
        raise ValueError("Mouse button must be left, right, or middle.")
    return normalized


def bounded_hold(
    press: Callable[[], None],
    release: Callable[[], None],
    duration_ms: int,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    duration = validate_duration_ms(duration_ms)
    try:
        press()
        sleep(duration / 1000)
    finally:
        release()


# Settings errors stop the server at start, before any input can be sent.
reload_settings_if_changed()
