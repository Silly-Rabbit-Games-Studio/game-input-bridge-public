"""Checks for the review fixes: reflex scaling and colour following, profile-driven
controls, key combinations, typing, double-click, mouse-hold focus and the
before/after change report. Fake input and capture only; nothing reaches the desktop."""

import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import offline_stubs  # noqa: F401  (must load before the bridge)
import game_input_controls as controls
import game_input_mcp as bridge
import game_reflex as reflex
from test_game_reflex import RED, SimulatedGame

bridge.IS_LINUX = False


class ReflexScalingTests(unittest.TestCase):
    def first_turn(self, target_x, target_y):
        game = SimulatedGame(target_x=target_x, target_y=target_y, size=(320, 180))
        game.run(color=RED, gain=0.3, duration_ms=20)
        return game.turns[0]

    def test_equal_pixel_offsets_turn_equally_on_both_axes(self):
        # 40 view pixels right vs 40 view pixels down on a 16:9 frame.
        dx, _ = self.first_turn(40 / 160, 0)
        _, dy = self.first_turn(0, 40 / 90)
        self.assertAlmostEqual(dx, dy, delta=1)

    def test_vertical_tracking_centres_without_overshoot(self):
        game = SimulatedGame(target_x=0.0, target_y=0.8, size=(320, 180))
        report = game.run(color=RED, gain=0.3)
        self.assertLess(abs(report.final_offset[1]), 0.1)
        self.assertEqual(report.crossings, 0)


class ReflexColourTests(unittest.TestCase):
    def test_target_whose_colour_shifts_slowly_is_still_followed(self):
        game = SimulatedGame(target_x=0.3)
        start, end = (220, 30, 30), (220, 100, 50)   # beyond the tolerance from the start

        def grab():
            game.t += 0.002
            share = min(1.0, game.t / 0.8)
            colour = tuple(round(a + (b - a) * share) for a, b in zip(start, end))
            image = Image.new("RGB", game.size, (90, 110, 90))
            x = game.size[0] / 2 + game.target[0] - game.yaw
            y = game.size[1] / 2 + game.target[1] - game.pitch
            ImageDraw.Draw(image).rectangle((x - 6, y - 6, x + 6, y + 6), fill=colour)
            return image

        report = reflex.run_reflex(reflex.ReflexGoal(duration_ms=1000, color=start, tolerance=30),
                                   grab=grab, check=lambda: None, turn=game.turn, point=game.point,
                                   now=game.now, sleep=game.sleep)
        self.assertEqual(report.stop_reason, "time")
        self.assertGreater(report.final_color[1], 60)
        self.assertGreater(max(abs(a - b) for a, b in zip(start, end)), 30)

    def test_reference_colour_cannot_drift_onto_something_else(self):
        picked = (200, 30, 30)
        reference = picked
        for _ in range(200):
            reference = reflex.follow_color(reference, (30, 200, 200), picked, 20)
        self.assertTrue(all(abs(r - p) <= 40 for r, p in zip(reference, picked)))

    def test_small_target_of_two_pixels_is_found(self):
        image = Image.new("RGB", (160, 90), (0, 0, 0))
        image.putpixel((10, 10), RED)
        image.putpixel((11, 10), RED)
        offset, count = reflex.find_color(image, RED, 20)
        self.assertEqual(count, 2)
        self.assertIsNotNone(offset)


class ChangeDetectionTests(unittest.TestCase):
    def test_colour_change_at_the_same_brightness_counts_as_change(self):
        before = Image.new("RGB", (40, 40), (255, 0, 0))
        after = Image.new("RGB", (40, 40), (0, 130, 0))     # nearly the same brightness
        self.assertEqual(before.convert("L").getpixel((0, 0)), after.convert("L").getpixel((0, 0)))
        self.assertEqual(reflex.changed_percent(before, after), 100)

    def test_view_change_reports_the_box_around_the_change(self):
        before = Image.new("RGB", (100, 50), (20, 20, 20))
        after = before.copy()
        ImageDraw.Draw(after).rectangle((50, 10, 59, 19), fill=(250, 250, 250))
        change = reflex.view_change(before, after)
        self.assertEqual(change["changed_box"], [0.5, 0.2, 0.6, 0.4])
        self.assertAlmostEqual(change["changed_percent"], 2.0)
        self.assertIsNone(reflex.view_change(before, before.copy())["changed_box"])


class AutoGainTests(unittest.TestCase):
    def test_overshoot_lowers_the_gain_during_the_goal(self):
        fixed = SimulatedGame(target_x=0.6, sensitivity=4.0).run(color=RED, gain=0.6)
        tuned = SimulatedGame(target_x=0.6, sensitivity=4.0).run(color=RED, gain=0.6, auto_gain=True)
        self.assertGreater(tuned.gain_changes, 0)
        self.assertLess(tuned.final_gain, 0.6)
        self.assertLessEqual(tuned.crossings, fixed.crossings)

    def test_sluggish_camera_raises_the_gain(self):
        report = SimulatedGame(target_x=0.8, sensitivity=0.02).run(
            color=RED, gain=0.05, duration_ms=1500, auto_gain=True)
        self.assertGreater(report.final_gain, 0.05)

    def test_steady_tracking_keeps_the_gain(self):
        report = SimulatedGame(target_x=0.5).run(color=RED, gain=0.3, auto_gain=True)
        self.assertEqual(report.final_gain, 0.3)


class ProfileControlTests(unittest.TestCase):
    def resolve(self, profile_name, **options):
        step = controls.validate_step_options({"settle_ms": 0, **options})
        return controls.resolve_step_for_profile(step, profile_name, controls.GAME_PROFILES[profile_name])

    def test_sprint_uses_each_profiles_own_key(self):
        self.assertIn("shift", self.resolve("online_mode", keys=["w"], sprint=True)["keys"])
        self.assertIn("ctrl", self.resolve("camera_mode", keys=["w"], sprint=True)["keys"])
        unverified = controls.resolve_step_for_profile(
            controls.validate_step_options({"keys": ["w"], "sprint": True}), "unverified",
            controls.UNVERIFIED_PROFILE)
        self.assertEqual(unverified["keys"], ["w", "ctrl"])

    def test_profiles_without_sprint_refuse_it(self):
        for name in ("pointer_mode", "alternate_camera_mode"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "no sprint key"):
                self.resolve(name, keys=["w"], sprint=True)

    def test_sprint_still_needs_forward(self):
        with self.assertRaisesRegex(ValueError, "requires W"):
            controls.validate_step_options({"keys": ["a"], "sprint": True})

    def test_strafe_keys_can_be_held_only_where_the_profile_lists_them(self):
        self.assertEqual(self.resolve("alternate_camera_mode", keys=["w", "q"])["keys"], ["w", "q"])
        with self.assertRaisesRegex(ValueError, "not a movement key"):
            self.resolve("camera_mode", keys=["w", "q"])
        with self.assertRaisesRegex(ValueError, "Opposing"):
            controls.validate_movement_keys(["q", "e"])

    def test_hotbar_slot_uses_the_profile_keys(self):
        self.assertEqual(self.resolve("camera_mode", slot=3)["slot_key"], "3")
        with patch.dict(controls.GAME_PROFILES, {"tiny_bar": {
                "window_title": "Tiny Bar", "keyboard_backend": "sendinput_scancode",
                "hotbar_keys": ["z", "x"]}}):
            self.assertEqual(self.resolve("tiny_bar", slot=2)["slot_key"], "x")
            with self.assertRaisesRegex(ValueError, "2 hotbar slots"):
                self.resolve("tiny_bar", slot=3)

    def test_keys_may_be_left_out(self):
        self.assertEqual(controls.validate_step_options({"keys": None})["keys"], [])
        self.assertEqual(controls.validate_step_options({})["keys"], [])

    def test_combinations_double_clicks_and_text_are_validated(self):
        self.assertEqual(controls.validate_chord(["Shift", "TAB"]), ["shift", "tab"])
        for bad in (["shift"], ["shift", "shift"], ["alt", "f4"], ["a", "b", "c", "d", "e"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                controls.validate_chord(bad)
        with self.assertRaisesRegex(ValueError, "needs a button"):
            controls.validate_step_options({"clicks": 2})
        for bad in ("", "x" * 201, "line\nbreak", "tab\there", "caf\u00e9"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                controls.validate_text(bad)


class SettingsFileTests(unittest.TestCase):
    def load(self, settings):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        shutil.copy2(Path(__file__).with_name("game_input_controls.py"), root / "game_input_controls.py")
        self.path = root / "input-settings.local.json"
        self.path.write_text(json.dumps(settings), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("isolated_controls_profiles", root / "game_input_controls.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    PROFILE = {"name": "my_rpg", "window_titles": ["My RPG", "My RPG Launcher Edition"],
               "input_style": "camera", "sprint_key": "shift",
               "movement_keys": ["w", "a", "s", "d", "space", "shift", "q", "e"],
               "hotbar_keys": ["1", "2", "3", "4"], "bindings": {"interact": "E", "map": "M"}}

    def test_per_game_profiles_drive_the_controls(self):
        module = self.load({"profiles": [self.PROFILE]})
        name, profile = module.game_profile_for_window("My RPG Launcher Edition - v1.2")
        self.assertEqual(name, "my_rpg")
        step = module.resolve_step_for_profile(
            module.validate_step_options({"keys": ["w", "q"], "sprint": True, "slot": 4}), name, profile)
        self.assertEqual(step["keys"], ["w", "q", "shift"])
        self.assertEqual(step["slot_key"], "4")
        report = module.control_settings_for_window("My RPG")
        self.assertEqual(report["bindings"]["map"], "M")
        self.assertEqual(report["sprint_key"], "shift")
        self.assertFalse(report["controls_authorized"])

    def test_a_sprint_key_outside_movement_keys_still_passes_validation(self):
        module = self.load({"profiles": [dict(self.PROFILE, sprint_key="r",
                                              movement_keys=["w", "a", "s", "d"])]})
        name, profile = module.game_profile_for_window("My RPG")
        step = module.resolve_step_for_profile(
            module.validate_step_options({"keys": ["w"], "sprint": True}), name, profile)
        self.assertEqual(module.validate_movement_keys(step["keys"]), ["w", "r"])

    def test_a_newly_added_movement_key_is_accepted_without_another_call_first(self):
        module = self.load({"profiles": [self.PROFILE]})
        with self.assertRaises(ValueError):
            module.validate_movement_keys(["i"])
        self.path.write_text(json.dumps({"profiles": [
            dict(self.PROFILE, movement_keys=["w", "a", "s", "d", "i"])]}), encoding="utf-8")
        os.utime(self.path, ns=(2, 2))
        self.assertEqual(module.validate_movement_keys(["i"]), ["i"])

    def test_edits_are_picked_up_without_restarting(self):
        module = self.load({"profiles": [self.PROFILE]})
        self.assertEqual(module.game_profile_for_window("Other Game")[0], "unverified")
        self.path.write_text(json.dumps({"profiles": [
            dict(self.PROFILE, window_titles=["Other Game"], sprint_key=None)]}), encoding="utf-8")
        os.utime(self.path, ns=(1, 1))
        name, profile = module.game_profile_for_window("Other Game")
        self.assertEqual(name, "my_rpg")
        self.assertIsNone(module.sprint_key_for(profile))

    def test_example_settings_file_is_valid(self):
        example = json.loads(Path(__file__).with_name("examples").joinpath(
            "input-settings.example.json").read_text(encoding="utf-8"))
        module = self.load(example)
        self.assertEqual(module.game_profile_for_window("Your Game Window")[0], "my_rpg")

    def test_invalid_profiles_are_refused(self):
        for entry in (dict(self.PROFILE, window_titles=[]),
                      dict(self.PROFILE, window_titles=["ab"]),
                      dict(self.PROFILE, sprint_key="alt"),
                      dict(self.PROFILE, movement_keys=["w", "f13"]),
                      dict(self.PROFILE, name="camera_mode"),
                      dict(self.PROFILE, max_hold_ms=9000),
                      dict(self.PROFILE, bindings={"sprint_key": "x"})):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.load({"profiles": [entry]})


class BridgeInputTests(unittest.TestCase):
    """Drives the bridge tools with fake pyautogui and SendInput."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.events = []
        self.title = "Camera Mode"
        bridge.held_keys.clear()
        bridge.held_buttons.clear()
        stack.enter_context(patch.object(bridge, "active_window_title", side_effect=lambda: self.title))
        stack.enter_context(patch.object(bridge, "send_keyboard_key", side_effect=lambda key, up, backend:
                                         self.events.append(("up" if up else "down", key))))
        for name in ("mouseDown", "mouseUp", "write"):
            stack.enter_context(patch.object(bridge.pyautogui, name, side_effect=lambda *a, _n=name, **kw:
                                             self.events.append((_n, kw.get("button", a[0] if a else None)))))
        stack.enter_context(patch.object(bridge.pyautogui, "failSafeCheck"))
        self.now = [0.0]
        stack.enter_context(patch.object(bridge.time, "perf_counter", side_effect=lambda: self.now[0]))
        stack.enter_context(patch.object(bridge.time, "sleep",
                                         side_effect=lambda s: self.now.__setitem__(0, self.now[0] + s)))

    def test_mouse_hold_is_released_when_focus_changes_mid_hold(self):
        calls = {"n": 0}

        def title():
            calls["n"] += 1
            return "Camera Mode" if calls["n"] < 5 else "Notepad"
        with patch.object(bridge, "active_window_title", side_effect=title):
            with self.assertRaisesRegex(ValueError, "changed during"):
                bridge.hold_mouse_button("Camera Mode", "left", 2000)
        self.assertEqual(self.events, [("mouseDown", "left"), ("mouseUp", "left")])
        self.assertLess(self.now[0], 0.1)
        self.assertFalse(bridge.held_buttons)

    def test_key_combination_is_held_in_order_and_released_in_reverse(self):
        bridge.tap_chord("Camera Mode", ["shift", "tab"], 50)
        self.assertEqual(self.events, [("down", "shift"), ("down", "tab"), ("up", "tab"), ("up", "shift")])
        self.assertFalse(bridge.held_keys)

    def test_typing_stops_when_focus_is_lost(self):
        calls = {"n": 0}

        def title():
            calls["n"] += 1
            return "Camera Mode" if calls["n"] < 4 else "Notepad"
        with patch.object(bridge, "active_window_title", side_effect=title):
            with self.assertRaisesRegex(RuntimeError, "after 1 of 5"):
                bridge.type_text("Camera Mode", "hello")
        self.assertEqual(self.events, [("write", "h")])

    def test_typing_sends_each_character(self):
        result = bridge.type_text("Camera Mode", "Hi 2!", interval_ms=10)
        self.assertEqual([value for _, value in self.events], list("Hi 2!"))
        self.assertEqual(result["typed_characters"], 5)

    def run_step(self, **options):
        step = bridge.validate_step_options({"settle_ms": 0, **options})
        with patch.object(bridge, "foreground_client_region", return_value=(7, {})):
            return bridge.execute_step(self.title, step, 7)

    def test_double_click_presses_the_button_twice(self):
        result = self.run_step(button="left", clicks=2, click_ms=30)
        self.assertEqual(self.events, [("mouseDown", "left"), ("mouseUp", "left"),
                                       ("mouseDown", "left"), ("mouseUp", "left")])
        self.assertEqual(result["clicks"], 2)

    def test_combination_in_a_step(self):
        self.run_step(tap_keys=["ctrl", "s"], tap_ms=20)
        self.assertEqual(self.events, [("down", "ctrl"), ("down", "s"), ("up", "s"), ("up", "ctrl")])

    def test_sprint_sends_the_profile_key(self):
        self.title = "Online Mode"
        with patch.object(bridge, "send_relative_mouse", return_value=0):
            self.run_step(keys=["w"], sprint=True, duration_ms=20)
        self.assertIn(("down", "shift"), self.events)
        self.assertNotIn(("down", "ctrl"), self.events)

    def test_refused_sprint_sends_nothing(self):
        self.title = "Pointer Mode"
        with self.assertRaisesRegex(ValueError, "no sprint key"):
            self.run_step(keys=["w"], sprint=True, slot=2, tap="e")
        self.assertEqual(self.events, [])

    def test_strafe_keys_can_be_held_in_the_alternate_profile(self):
        self.title = "Alternate Camera Mode"
        bridge.control_character(self.title, ["w", "q"], duration_ms=20)
        self.assertEqual(self.events[:2], [("down", "w"), ("down", "q")])
        self.title = "Camera Mode"
        self.events.clear()
        with self.assertRaisesRegex(ValueError, "not a movement key"):
            bridge.control_character(self.title, ["w", "q"], duration_ms=20)
        self.assertEqual(self.events, [])


class ChangeReportTests(unittest.TestCase):
    def test_play_step_reports_what_changed(self):
        region = {"left": 0, "top": 0, "width": 320, "height": 180}
        before = Image.new("RGB", (320, 180), (40, 40, 40))
        after = before.copy()
        ImageDraw.Draw(after).rectangle((160, 90, 239, 134), fill=(230, 230, 230))
        frames = iter([before, after])

        class Shot:
            def __init__(self, image):
                self.size = image.size
                self.raw = image.convert("RGBX").tobytes("raw", "BGRX")
        with ExitStack() as stack:
            stack.enter_context(patch.object(bridge, "active_window_title", return_value="Camera Mode"))
            stack.enter_context(patch.object(bridge, "foreground_client_region", return_value=(7, region)))
            stack.enter_context(patch("game_input_view.foreground_client_region", return_value=(7, region)))
            stack.enter_context(patch("game_input_view.grab_region", side_effect=lambda _r: Shot(next(frames))))
            stack.enter_context(patch.object(bridge.pyautogui, "failSafeCheck"))
            stack.enter_context(patch.object(bridge, "CallToolResult", side_effect=lambda **kw: kw))
            result = bridge.play_step("Camera Mode", settle_ms=0, view_format="png")
        change = result["structuredContent"]["view_change"]
        self.assertTrue(change["compared"])
        self.assertFalse(change["looks_unchanged"])
        for got, expected in zip(change["changed_box"], [160, 90, 240, 135]):
            self.assertAlmostEqual(got, expected, delta=2)   # measured on a reduced copy
        self.assertEqual(result["structuredContent"]["image_format"], "png")

    def test_no_change_is_reported_as_unchanged(self):
        same = Image.new("RGB", (64, 36), (10, 10, 10))
        change = bridge.describe_change(bridge.game_reflex.reduce_frame(same), same)
        self.assertTrue(change["looks_unchanged"])
        self.assertIsNone(change["changed_box"])


class CaptureHandleTests(unittest.TestCase):
    def test_capture_handle_is_reused_and_replaced_after_a_failure(self):
        import sys
        import types
        import game_input_view as view
        opened = []

        class Handle:
            def __init__(self):
                opened.append(self)
                self.fail = False

            def grab(self, region):
                if self.fail:
                    raise OSError("display changed")
                return "shot"

            def close(self):
                pass
        fake = types.SimpleNamespace(mss=Handle)
        view._captures.handle = None
        with patch.dict(sys.modules, {"mss": fake}):
            self.assertEqual(view.grab_region({}), "shot")
            self.assertEqual(view.grab_region({}), "shot")
            self.assertEqual(len(opened), 1)
            opened[0].fail = True
            self.assertEqual(view.grab_region({}), "shot")
            self.assertEqual(len(opened), 2)
        view._captures.handle = None


if __name__ == "__main__":
    unittest.main()
