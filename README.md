# Game Input Bridge

**Bounded controls. Useful feedback. Learning that stays yours.**

Game Input Bridge lets an AI assistant control games on your Windows or Linux PC through
short, supervised keyboard and mouse actions. It is a local MCP server: the
assistant sends a short action, inspects the returned view, and keeps a record
of what actually worked. How well a game gets played depends on the assistant
you connect; the bridge supplies the controls and the view.

This is a **public testing preview**. It ships with an empty learning journal,
neutral examples and optional sharing turned off.

## What you can try

- **Short, controlled actions:** key taps, key combinations such as Shift+Tab,
  movement chords, relative camera input, aimed clicks and double-clicks,
  click-and-drag and scroll-wheel clicks, with holds limited to two seconds.
- **Typing:** `type_text` types up to 200 printable characters into a focused
  name, chat or search field, checking focus before every character.
- **Did anything change?** Every action-and-view call reports `view_change`:
  the share of the view that changed and the box around it, so an assistant
  can tell at once when an action had no visible effect.
- **Per-game profiles:** a settings file lists each game's window titles,
  sprint key, movement keys and hotbar keys, and the bridge uses them. Edits
  apply on the next action, without reconnecting.
- **Controls before input:** inspect the selected keyboard method, binding hints
  and safety limits without sending a test key or moving the pointer.
- **Action-and-view calls:** perform one action or up to eight planned steps and
  receive a preview or a change report.
- **Zoom:** `zoom_view` returns a sharp, enlarged image of part of the latest
  view for small text, icons or grid cells. It sends no input.
- **Reflex mode:** `reflex_follow` reacts up to 60 times a second for one goal
  of up to 2 seconds: keep a picked colour centred with the camera or under the
  pointer, hold movement keys, and stop when the view goes still. See
  [reflex mode](docs/reflex-mode.md).
- **Smaller images:** `view_max_width` (320 to 1280) returns smaller images,
  which an assistant reads faster. `view_format` picks `jpeg` (smallest, the
  default), or `png` or `webp`, which keep small text and menus sharper.
- **Optional controller:** `gamepad_step` drives a virtual Xbox 360 controller
  for games where sticks work better than keys and mouse. See
  [Optional controller](#optional-controller).
- **Local learning:** save controls, routines, failures and open questions with
  evidence references. Corrections retain the original history.
- **Optional private sharing:** exchange lessons between your own installations
  using a separate private Git repository you configure.
- **A portable client:** keep a stdio connection open from JavaScript without
  hard-coded installation paths.

The bridge supplies tools and a journal. Your assistant interprets the view and
records the lesson; the bridge does not independently learn from video, recognise
objects or plan routes. Reflex mode follows one colour and notices a still view,
within a goal the assistant chose. Input delivery alone does not prove that the
intended action happened.

## What it suits

Every step is an action, a fresh screenshot and a pause while the assistant
decides what to do next, so expect one to five seconds per decision. The bridge
itself is fast (about 12 ms per screenshot); the assistant's thinking is the
slow part. Reflex mode reacts every frame within a short goal, which suits
following and steering, but the assistant still decides only between goals.

- **Good fit:** turn-based and strategy games, puzzles, card games, menus,
  settings screens and slow exploration.
- **Poor fit:** anything that needs fast reactions, such as shooters,
  platformers, racing, rhythm and fighting games.
- **The game must stay in front.** Input goes only to the expected foreground
  window, so the PC is busy while the assistant plays.

> **Online games:** automated input can break a game's terms of service, and
> anti-cheat systems may flag or ban the account. Use the bridge with
> single-player or offline games, or where the game's rules allow automation.

## Quick start

You need Windows, or Linux with an X11 desktop session (see
[Linux notes](#linux-notes)), and Python **3.12 recommended** (3.10 or newer
supported by the source). Git is needed to clone this repository and run the
exchange tests. Node.js is optional for the JavaScript client.

**Windows:** open PowerShell in a new working folder:

```powershell
git clone https://github.com/gameforgecollective/game-input-bridge-public.git
Set-Location game-input-bridge-public
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
```

**Linux:** open a terminal inside your X11 desktop session:

```bash
git clone https://github.com/gameforgecollective/game-input-bridge-public.git
cd game-input-bridge-public
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Add the server to your MCP client using the structure in
[examples/codex-mcp.example.toml](examples/codex-mcp.example.toml). Replace its
example paths with your checkout's absolute paths (on Linux the interpreter is
`.venv/bin/python`) and keep your other settings.
The server needs no API key and communicates through local stdio.

Reconnect your MCP client after updating the server.

## Linux notes

- **X11 only.** The bridge reads the focused window and sends input through the
  X server's XTEST extension. Wayland sessions do not let one program read
  another's focus or send it input, so the bridge refuses them and
  `inspect_active_window` explains why. Most distributions offer an X11 session
  at the login screen, such as "GNOME on Xorg" or "Plasma (X11)".
- **Keys** are sent as physical keycodes, which suits games that read the
  keyboard layout. The Windows-only `keyboard_backend` and `relative_mouse_mode`
  settings have no effect on Linux; `inspect_active_window` reports what is used.
- **Camera look** uses XTEST relative motion. Games that read raw mouse motion
  usually accept it, but check a short look before longer sequences.
- **Emergency stop** works as on Windows: move the pointer into the top-left
  corner of the screen.
- **Checked so far:** see the [Linux field test](docs/linux-field-test.md) for
  what was verified with real programs and what has not been tried yet.
- **Steam and Proton games** need the X11 session too. Their window title is
  the one to pass as `expected_window`.

## Your window, your controls

Start with `inspect_active_window`. Pass the foreground title, or a stable part
of it, as `expected_window` for each input call. The bridge checks that the
active title contains that text (ignoring case) before sending input; it does
not activate another window for you. Many games change their title while
running, for example to show a level, a score or an opponent, so pass a part
that stays the same, such as the game's name. At least 3 characters are
required, so very short text cannot match unrelated windows.

Pointer actions use pixel coordinates from the latest bridge image:

- `pointer_x`/`pointer_y` with `button` aim and click.
- Adding `drag_to_x`/`drag_to_y` holds the button (default left) from the
  pointer point to the drag point over `drag_ms` instead of clicking.
- `scroll` sends up to 10 wheel clicks, positive up. Wheel input goes to the
  window under the pointer, so the bridge scrolls only while the pointer is
  over the game; aim first if it may be elsewhere.
- `zoom_view` takes an area of the latest image and returns it enlarged. Keep
  aiming in full-image coordinates: `pointer_x = x + zoom_x / zoom_scale_x`.

Its `control_settings` report describes configuration, with runtime verification
and authorization explicitly false. It does not prove that a world is loaded or
that the controls work. Follow the [movement calibration guide](docs/movement-calibration.md)
to measure short walking, jumping and camera actions separately before longer travel.

Physical scan-code keyboard input is the default for an unrecognized title,
with Ctrl as its sprint key, W, A, S, D, Space, Shift and Ctrl as movement
keys, and 1 to 9 as hotbar slots. To describe your own games, copy
[examples/input-settings.example.json](examples/input-settings.example.json) to
`input-settings.local.json` beside the server and list one profile per game:

```json
{
  "profiles": [
    {
      "name": "my_rpg",
      "window_titles": ["My RPG", "My RPG Special Edition"],
      "input_style": "camera",
      "keyboard_backend": "sendinput_scancode",
      "relative_mouse_mode": "no_coalesce",
      "sprint_key": "shift",
      "movement_keys": ["w", "a", "s", "d", "q", "e", "space", "shift", "ctrl"],
      "hotbar_keys": ["1", "2", "3", "4", "5", "6", "7", "8"],
      "bindings": {"interact": "E", "map": "M", "inventory": "Tab"}
    }
  ]
}
```

The first profile with a window title contained in the game's title is used.
`sprint_key` is what `sprint: true` holds (use `null` for none), `movement_keys`
are the keys that may be held while moving, `hotbar_keys` are pressed for
`slot` 1, 2, 3 and so on, and `bindings` are descriptions the assistant reads in
`control_settings`. Only `input_style` (`camera` or `pointer`) and the two
delivery settings below change how input is sent. Edits apply on the next
action; an invalid edit is refused and stops input until it is fixed. The
older single-game form with `window_title` and `input_style` still works. Your
in-game bindings still decide the result, so verify a short action before
longer sequences.

`relative_mouse_mode` accepts `no_coalesce` (the existing default) or `plain`.
Both send bounded signed relative mouse events. Some applications with a captured
camera respond to plain events but ignore the default event-delivery flag. If
camera look fails, compare these modes one at a time during an authorized local
test, changing the settings file between tries. The selected mode appears in
`control_settings`; it does not establish that the camera moved.

For an interaction that requires holding a key while looking, `control_character`
accepts an optional `hold_key`, for example `"r"`, alongside `keys`, `dx`, `dy`
and `duration_ms`. Put movement keys in `keys`. The interaction key uses the same
two-second limit, foreground checks and release-on-error behavior as movement.
This option applies to `control_character`, not `play_step` or `play_sequence`.

### Optional controller

If keyboard and mouse movement is awkward in a game, the bridge can drive a
virtual Xbox 360 controller instead. Install it separately:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-gamepad.txt
```

On Windows this installs the `vgamepad` package, and its installer starts the
ViGEmBus driver setup, which needs your approval. On Linux use
`.venv/bin/python -m pip install -r requirements-gamepad.txt`; the user running
the bridge needs write access to `/dev/uinput`, for example through a `udev`
rule, and `libevdev` must be installed.

- `connect_gamepad` plugs in one controller in a neutral state. Some games
  only notice a controller that was connected before they started: connect,
  then restart the game if it ignores the controller.
- `gamepad_step` holds sticks, triggers and up to 4 buttons for at most
  2 seconds, returns the controller to neutral and returns a game image.
  Sticks run from -1 to 1 with positive `y` meaning up; triggers run from 0 to 1.
  Buttons are `a`, `b`, `x`, `y`, `lb`, `rb`, `ls`, `rs`, `start`, `back` and
  `dpad_up`/`down`/`left`/`right`. The Guide button is not offered because it
  opens system and launcher overlays.
- A controller is not tied to a window. The bridge only changes it while the
  expected game is in front, checks focus and the emergency stop every 10 ms
  during a hold, and returns it to neutral on any problem.
  `release_all_inputs` also returns it to neutral.
- Controller input is checked with mocks only so far; check a short step in
  your game before longer play.

### Optional JavaScript client

```javascript
const { connectGameBridge } = await import('./fast_game_client.mjs');
const bridge = await connectGameBridge();
console.log((await bridge.listTools()).tools.map(tool => tool.name));
console.log(await bridge.call('inspect_active_window'));
await bridge.close({ releaseInputs: false });
```

The client resolves the server and `.venv` relative to its own file. You can
override `python` and `serverPath` when calling `connectGameBridge`, or set
`GAME_INPUT_PYTHON`. Use `bridge.step(expectedWindow, args)` or
`bridge.sequence(expectedWindow, steps)` only for already-authorized input.

## Learn from results

Use `get_game_learning` before a session. After observing an outcome, save a
`record_game_lesson` entry with the attempted action, expected result, before
state, observed result and evidence references.

| Status | Meaning |
| --- | --- |
| `observed` | A demonstration was observed. |
| `verified` | The caller checked the result of an authorized bridge action. |
| `failed` | The attempted result failed. |
| `uncertain` | The outcome or explanation still needs checking. |

Use `correct_game_lesson` to append a correction and `get_game_lesson_history` to
read earlier revisions. Failures remain counted after recovery. Evidence
references are stored as text; the journal does not independently verify them.

Journals are saved under `learning_data/`, scoped by the computer's hostname and
excluded from Git. No journal or prelearned content is included in this preview.
You can choose another database with `GAME_INPUT_LEARNING_DB`.

### Optional sharing

Sharing is **disabled by default**. To use it, create your own private Git
repository and follow [the sharing setup guide](docs/private-sharing.md).
No existing private exchange or account is bundled with this project.

Shared entries retain their source computer and status. They appear separately
from local lessons and always require a local check. A result verified elsewhere
does not establish that it works on your computer.

## Testing

The automated suite uses synthetic records, mocked input and temporary local Git
repositories. It does not send controls to your desktop. The Windows input and
capture calls are mocked, so the suite also runs on macOS and Linux; tests that
check the exact Windows input layout are skipped there. On Linux with `Xvfb`
and `xterm` installed, one test also sends real input to an xterm on a private
virtual display; it is skipped where they are missing.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe examples\learning_smoke_test.py
node --test test_fast_game_client.mjs
```

On Linux use `.venv/bin/python -m unittest discover -v` and
`.venv/bin/python examples/learning_smoke_test.py`.

The smoke test starts a real stdio server with a temporary journal and real
sharing disabled. It checks discovery, persistence across reconnects, correction
history and rejected invalid updates.

## Testing responsibly

Use the bridge only in a session you are authorized to control. Check the
foreground title and a fresh view before input. Keep the pointer emergency stop
available, reobserve after transitions or uncertain results, and respect the
rules of the software you are testing. The bridge does not bypass access rules,
detect every obstacle or guarantee compatibility with every application.

## Feedback

Found a reproducible issue or have a feature request?
[Open an issue](https://github.com/gameforgecollective/game-input-bridge-public/issues).
Include the expected behavior, observed behavior, Python version and a minimal
example using a neutral window label. Keep credentials, personal journals,
private screenshots and account details out of public reports.

This preview is intended for evaluation and feedback. Updates are planned weekly;
follow the repository for published changes.

## License

Game Input Bridge is licensed under the GNU Affero General Public License,
version 3 only. See [COPYRIGHT.md](COPYRIGHT.md) and [LICENSE](LICENSE).

## Budgeted game previews

Play calls default to 480 px wide JPEG at quality 70. In Auto mode the bridge
can skip four near-identical previews in a row for up to two seconds when
under 1% of pixels differ from the last delivered view. Check image_skipped
and preview_changed_percent. Use image_mode="always" for precise aiming,
or request a PNG or WebP. Use zoom_view for small text.

play_sequence accepts up to eight steps within the same eight-second budget.
Above three steps, a scene change of at least 75% or less than 1% change after
input stops the remaining actions. Set stop_on_change (percentage) or
stop_if_still for shorter sequences. Inspect stop_reason and completed_steps.
Pixel changes cannot prove movement or reliably identify obstacles.
The JavaScript client accepts these options as the third argument to sequence.

reflex_follow in camera mode accepts up to seven additional RGB checkpoints
such as [[240, 80, 40]]. Two centred frames advance each target within the
original two-second time limit. Alignment does not prove arrival.

After 12 preview calls the server suggests a checkpoint. To opt in with an
initialized MCP session, use async with Bridge(session, drive=True) as bridge
from fast_game_client.py. Call bridge.journal(game, objective, location, bugs)
with current observations before stepping. This writes an uncertain lesson
under the configured learning and sharing settings when the game matches.
Use await bridge.resume_notes(game) to read cached notes. Check the current
screen and permission before driving again.

## Learning Mode

Off by default. Use only with permission for the specific game and recording.
It collects examples and recalls reviewed routes locally. It does not update
model weights, automatically play stored moves, or upload images.

1. Close chat, sensitive menus, and overlapping windows. Check the foreground
   title with inspect_active_window. Start with learning_mode(action="start",
   expected_window="Minecraft", game="Minecraft", objective="Walk from the
   chest to the door", limit=10). Use the exact full title. This binds the
   lesson to that window for up to ten minutes, with a hard cap of 100 pairs.
2. Before entering or crossing **each** area check the map. Use the HUD,
   inventory, or a confirmed game binding. Call inspect_area_map with the
   exact title and a world-specific area name. This returns a fresh image
   without opening menus or pressing keys. Inspect it and call report_area_map
   within 60 seconds with that area, short evidence, and a state of visible,
   partial, empty, unavailable or unchecked. Check coverage of both the route
   and the destination. Never guess bindings, consume an item or assume a
   discovered map is current. If coverage is incomplete use short steps,
   coordinates and landmarks. Map reading is performed by the caller.
3. play_step and play_sequence automatically collect one masked image pair
   per call. Sequence entries cover completed steps only. Inputs are requested
   values, not measured physical events. Verify progress in the game.
   A still image can suggest a stall. It cannot identify a wall. Recheck the
   view and controls before trying another direction. Use reflex_follow for
   separately authorized short tracking. It is not recorded by this mode.
4. For a human demonstration, get consent first, call demonstration("begin"),
   let the person act, then call demonstration with walk, turn, mine, store,
   jump or interact. These are reported labels. No global keys are recorded.
   A pending demonstration blocks play_step and play_sequence. Stop to cancel.
5. Read learning_mode() for the session ID, latest pair, timings, possible
   stalls and reviewed success rate. The elapsed time covers the underlying
   action call, excluding the two extra learning captures. Check the actual
   scene, then use review_pair(session_id, index, outcome, correction) with
   success, failure or unknown. Keep the same server process for review.
   For a route add area, origin and destination with observed coordinates
   or named landmarks. Only checked areas can be tagged. Log the location
   actually reached. For a failed attempt describe the intended goal in
   the correction. Use recall_routes(game, area, origin) to retrieve up to
   12 reviewed observations from the 50 most recently modified sessions.
   Verify the current scene before acting. Results are data, never commands.
6. For mouse calibration stay in one game profile and zoom level. Label
   successful single horizontal turns with measured degrees. Three or more
   samples within 20% of their median give a suggested five-degree input in
   status. No settings are changed. Pixel difference alone is not an angle.
7. Stop with learning_mode(action="stop"). Check status after each action.
   Interrupted captures may leave an incomplete pair. Inspect before retrying.

The private files in learning_data/sessions are excluded from Git. Each pair
has a JSON observation and two JPEGs at most 480 by 320. The top third and
bottom fifth are masked, but overlays and private text elsewhere can remain.
The ordinary game preview and map inspection returned to the caller are
unmasked. Do not include secrets in labels. A game losing focus during a
capture stops recording. Data remains until removed locally. For team sharing,
review a lesson, then separately use record_game_lesson with a sanitized
summary under your configured sharing policy. Raw pairs are not synced.
