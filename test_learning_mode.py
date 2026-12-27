import io
import json
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from PIL import Image
from game_learning_mode import LearningMode


class Lessons(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.time = 0
        self.lm = LearningMode(folder.name, lambda: self.time)
        image = io.BytesIO()
        Image.new("RGB", (640, 360), "white").save(image, "JPEG")
        self.snap = Mock(return_value=image.getvalue())
        self.execute = Mock(return_value=SimpleNamespace(isError=False, structuredContent={}))
        @self.lm.observe(threading.RLock(), self.snap)
        def act(expected_window="Minecraft", keys=None, tap=None, steps=None):
            return self.execute()
        self.act = act

    def start(self, limit=2):
        self.lm.start("Minecraft", "Test route", ("Minecraft", 3), limit)

    def test_off_and_expiry(self):
        self.act()
        self.start()
        self.time = 601
        self.act()
        self.snap.assert_not_called()
        self.assertEqual(self.lm.status()["reason"], "expired")

    def test_privacy_and_limit(self):
        self.start(1)
        self.act(keys=["w"], tap="SECRET")
        row = self.lm.status()["latest"]
        self.assertTrue(row["possible_stall"])
        self.assertFalse(self.lm.enabled())
        self.assertNotIn("SECRET", json.dumps(row))
        for key in ("before", "after"):
            with Image.open(self.lm.folder / row[key]) as im:
                self.assertLessEqual(im.width, 480)
                self.assertLess(im.getpixel((5, 5))[0], 5)
                self.assertGreater(im.getpixel((10, im.height//2))[0], 240)

    def test_wrong_target_and_focus(self):
        self.start()
        with self.assertRaises(ValueError):
            self.act("Browser")
        self.start()
        self.snap.side_effect = ValueError("focus")
        with self.assertRaises(ValueError):
            self.act()
        self.execute.assert_not_called()
        self.assertFalse(self.lm.enabled())

    def test_post_failure_does_not_repeat(self):
        self.start()
        self.snap.side_effect = [self.snap.return_value, ValueError("focus")]
        self.assertIs(self.act(), self.execute.return_value)
        self.execute.assert_called_once()
        self.assertFalse(self.lm.enabled())
        self.assertFalse(self.lm.rows)

    def test_demo_and_route_recall(self):
        self.start()
        self.lm.inspect("Lab")
        self.lm.report("Lab", "empty", "Empty map in hotbar")
        self.lm.demonstrate("begin", self.snap)
        with self.assertRaises(ValueError):
            self.act()
        self.lm.demonstrate("walk", self.snap)
        self.execute.assert_not_called()
        sid = self.lm.status()["session_id"]
        self.assertFalse(self.lm.routes("Minecraft", "Lab", ""))
        self.lm.review(sid, 1, "success", "", "Lab", "Gate", "Farm")
        self.lm.stop()
        fresh = LearningMode(self.lm.root)
        self.assertFalse(fresh.routes("Minecraft", "Other", ""))
        self.assertEqual(fresh.routes("Minecraft", "Lab", "Gate")[0]["destination"], "Farm")
        self.assertEqual(self.lm.status()["success_percent"], 100)
        with self.assertRaises(ValueError):
            self.lm.review("wrong", 1, "failure", "")

    def test_stopped_sequence(self):
        self.start()
        self.execute.return_value.structuredContent = {"completed_steps":1, "stop_reason":"scene_change"}
        self.act(steps=[dict(dx=5), dict(dx=20)])
        self.assertEqual(len(self.lm.rows[0]["actions"]), 1)
        self.assertEqual(self.lm.rows[0]["stop_reason"], "scene_change")

    def test_map_requires_fresh_matching_area(self):
        self.start()
        self.lm.inspect("Lab")
        with self.assertRaises(ValueError):
            self.lm.report("Elsewhere", "visible", "No")
        self.time = 61
        with self.assertRaises(ValueError):
            self.lm.report("Lab", "visible", "Old view")
        self.lm.inspect("Lab")
        self.act()
        with self.assertRaises(ValueError):
            self.lm.review(self.lm.folder.name, 1, "success", "", "Lab", "A", "B")

    def test_camera_suggestion_requires_three_consistent_labels(self):
        self.start(4)
        for i in range(1, 5):
            self.act(steps=[{"dx":20}])
            self.lm.review(self.lm.folder.name, i, "success", "", degrees=10 if i < 4 else 80)
            hint = self.lm.calibration()
            self.assertFalse(hint["applied"])
            self.assertEqual(hint.get("suggested_units_for_5_degrees"), 10 if i == 3 else None)
