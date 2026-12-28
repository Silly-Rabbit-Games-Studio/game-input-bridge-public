# Changelog

## Unreleased

- [MoonWeaver AI Link](docs/link-alerts.md) adds opt-in local inbox counts, bounded waits, per-message acknowledgments and configurable team names. Requires an authorized host to transport messages.

- **Fixed: up/down reflex turns.** `reflex_follow` scaled vertical corrections
  by the view's width instead of its height, so on a 16:9 view up/down turns
  were about 1.8 times too strong and overshot. Each axis now uses its own size.
- **Fixed: sprint ignored the game's controls.** `sprint: true` always held
  Ctrl. It now holds the profile's `sprint_key` (Shift for the online and legacy
  camera examples, Ctrl for Camera Mode, none for Pointer and Alternate Camera
  Mode, Ctrl for unrecognised windows as before).
- **Fixed: Q and E could not be held** in a profile that strafes with them.
  Profiles now list their own `movement_keys`; Q with E is refused like W with S.
- **Fixed: `hold_mouse_button` kept holding after a window switch.** It now
  checks focus and the emergency stop every 10 ms, like held keys, and releases.
- **Steadier reflex tracking.** The followed colour adapts to lighting and glow
  (never more than twice `tolerance` from the picked colour), targets of 2
  pixels on the reduced view count, and `auto_gain` (on by default) lowers or
  raises `gain` during a goal. Reports add `final_gain`, `gain_changes` and
  `final_target_color`.
- **Fixed: colour-only changes looked still.** Change detection now compares
  every colour channel, not only brightness.
- **`view_change` on every action-and-view call:** `play_step`,
  `play_sequence` and `gamepad_step` compare the view before and after and
  report `changed_percent`, `changed_box` and `looks_unchanged`.
- **Per-game profiles:** `input-settings.local.json` can list up to 32 games
  with several window titles each, plus `sprint_key`, `movement_keys`,
  `hotbar_keys` and binding descriptions. Edits apply without reconnecting.
- **Key combinations, typing and double-click:** `tap_keys` (2 to 4 keys, such
  as Shift+Tab or Ctrl+S) and `clicks: 2` on `play_step` and `play_sequence`,
  and a new `type_text` tool for printable text.
- `keys` is now optional on `play_step`.
- **Image format:** `view_format` (`jpeg`, `png` or `webp`) on `play_step`,
  `play_sequence`, `reflex_follow` and `gamepad_step`. The screen-capture handle
  is kept open between calls instead of reopened each time.
- **Tests on GitHub:** every push and pull request runs the tests on Windows and
  Linux with Python 3.10 and 3.13, including the real X11 test on a virtual
  display and a new real-input smoke test on Windows (`test_windows_real_input.py`,
  opt-in locally with `GIB_REAL_INPUT=1`).
- **Python 3.10 install fixed:** `Pillow==13.0.0` has no Python 3.10 build, so
  installs on 3.10 failed. Requirements now use version ranges (`Pillow>=11,<14`,
  `mss>=10.2,<11`, `vgamepad>=0.2.0,<0.3`).

- **Helper renames:** changing `helper` in `learning-share.local.json` no
  longer stops sharing on that PC. Earlier shared records keep the old name,
  new ones use the new name, and a changed lesson is still refused.
- **Optional controller:** `connect_gamepad` and `gamepad_step` drive a virtual
  Xbox 360 controller through `vgamepad` (ViGEmBus on Windows, uinput on Linux),
  installed separately from `requirements-gamepad.txt`. Each step holds sticks,
  triggers and up to 4 buttons for at most 2 seconds while the game is in front,
  then returns to neutral; `release_all_inputs` also resets it. The Guide button
  is not offered. Verified with mocks only so far.
- **Reflex mode:** `reflex_follow` reacts up to 60 times a second for one goal
  of at most 2 seconds. It keeps a colour picked from the latest image centred
  with the camera or under the pointer, can hold movement keys, and can stop
  when the view goes still. Each frame checks focus and the emergency stop;
  camera turns are capped at 60 per frame and 2400 per goal; keys are always released.
  Results include `centre_crossings` and a `gain_hint`. See
  [reflex mode](docs/reflex-mode.md).
- **Smaller images:** `view_max_width` on `play_step`, `play_sequence` and
  `reflex_follow` returns images from 320 to 1280 pixels wide.
- Screen capture uses `mss.MSS` where available, as `mss.mss` is deprecated.
- **Click-and-drag:** `drag_to_x`/`drag_to_y` with `drag_ms` hold a mouse
  button from the aimed point to a second point in the latest image, with
  focus checks throughout and release on error.
- **Scroll wheel:** `scroll` sends up to 10 wheel clicks, only while the
  pointer is over the game, because wheel input follows the pointer.
- **Zoom:** `zoom_view` returns a sharp, enlarged image of part of the latest
  view without sending input. Aiming keeps using full-image coordinates.
- **Window matching:** `expected_window` needs at least 3 characters, so very
  short text cannot match unrelated windows. The README explains matching a
  stable part of titles that change while a game runs.
- Linux support for X11 desktop sessions. Focus, window area, keys and relative
  camera motion go through the X server (XTEST), with the same foreground
  checks, hold limits and release-on-error behavior as Windows. Wayland
  sessions are refused with an explanation. `inspect_active_window` reports the
  platform and how input is delivered.
- On Linux the bridge no longer exits at startup when `tkinter` is missing, and
  explains a missing desktop display instead of failing with `KeyError`.
- When focus is lost partway through a held key, click or render wait, the error
  now says input may already have taken effect, instead of "no input was sent".
- Added a [Linux field test](docs/linux-field-test.md) record: chess moves and
  menus in XBoard, Minesweeper clicks, and exact camera motion and key chords in
  an SDL window that grabs the mouse like a 3D game.
- The JavaScript client finds `.venv/bin/python` on macOS and Linux.
- A live Linux test sends real keys, mouse motion and a capture to an
  xterm on a private virtual display when `Xvfb` and `xterm` are installed.
- README states plainly what the bridge does, which kinds of games suit it and
  that automated input in online games can break terms of service or trigger
  anti-cheat.
- The offline test suite loads on macOS and Linux without pyautogui or Windows
  APIs; checks of the exact Windows input layout are skipped there.

## 0.1.6-preview

- Pointer steps and sequences reject a mismatched window or image size before
  sending input. The viewport is checked again before moving or clicking the
  pointer. If the window moves or resizes, take a fresh bridge image before
  targeting it again.

## 0.1.5-preview

- Observation-only steps now honor the render wait before the screenshot.
  Set `settle_ms` to zero for an immediate capture. These waits count toward
  the eight-second limit for a sequence.

## 0.1.4-preview

- Capture decoding reuses the original pixel buffer, avoiding one full-frame
  copy while keeping the same JPEG output.

## 0.1.3-preview

- If a mouse-button hold cannot release its button, `release_all_inputs` can
  retry the release. This also covers presses that report an error after
  partially completing.

## 0.1.2-preview

- Local input settings can select plain relative mouse events for captured cameras;
  existing event delivery remains the default and diagnostics show the selection.
- `control_character` can hold one interaction key while moving or looking, with
  the existing duration bounds, foreground checks and release-on-error behavior.
- Added offline coverage for mode selection, invalid settings and held-key cleanup.
- Compatibility still requires an authorized local test and observed results.

## 0.1.1-preview

- Read-only foreground diagnostics now report the selected keyboard method,
  binding hints and enforced limits before input.
- Diagnostics explicitly separate configuration from runtime verification and
  user authorization, including absent and unrecognized foreground windows.
- Added a measured movement-check workflow and private-first contribution guidance.
- Input defaults and safety limits are unchanged; live compatibility still needs
  local verification.

## 0.1.0-preview

- Bounded foreground-window keyboard and mouse tools.
- Action sequences with returned views for result checking.
- Local learning journals with evidence references and immutable correction history.
- Optional user-configured private sharing with source-PC verification labels.
- Portable JavaScript stdio client and local input settings.
- Synthetic offline tests and isolated reconnect smoke testing.
