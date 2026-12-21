"""Real input on Windows: the bridge sends keys, a key combination, text, clicks and
camera movement to a small test window, and the window reports what it received.

Opt-in only, because it takes over the keyboard and mouse for a few seconds:
set GIB_REAL_INPUT=1 on a Windows desktop nobody is using (the CI workflow does).
"""

import os
import queue
import sys
import threading
import time
import unittest

WINDOW_TITLE = "Game Input Bridge Smoke Test"


@unittest.skipUnless(sys.platform == "win32" and os.environ.get("GIB_REAL_INPUT") == "1",
                     "real Windows input; set GIB_REAL_INPUT=1 on an unused Windows desktop")
class WindowsRealInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ctypes
        cls.received = queue.Queue()
        cls.ready = threading.Event()
        cls.thread = threading.Thread(target=cls.run_window, daemon=True)
        cls.thread.start()
        if not cls.ready.wait(10):
            raise RuntimeError("The test window did not open.")
        import game_input_mcp as bridge
        cls.bridge = bridge
        user32 = ctypes.windll.user32
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if bridge.active_window_title() == WINDOW_TITLE:
                break
            # Foreground rules allow a process that just received input to take focus.
            user32.keybd_event(0x12, 0, 0, 0)          # Alt down/up unlocks SetForegroundWindow
            user32.keybd_event(0x12, 0, 2, 0)
            user32.SetForegroundWindow(cls.hwnd)
            time.sleep(0.2)
        else:
            raise RuntimeError(f"Could not bring the test window to the front "
                               f"(front: {bridge.active_window_title()!r}).")
        region = bridge.foreground_client_region()[1]
        import pyautogui
        pyautogui.moveTo(region["left"] + region["width"] // 2, region["top"] + region["height"] // 2)
        time.sleep(0.3)
        cls.drain()

    @classmethod
    def run_window(cls):
        import tkinter
        root = tkinter.Tk()
        root.title(WINDOW_TITLE)
        root.geometry("640x360+200+150")
        root.attributes("-topmost", True)
        root.bind("<KeyPress>", lambda e: cls.received.put(("down", e.keysym.lower())))
        root.bind("<KeyRelease>", lambda e: cls.received.put(("up", e.keysym.lower())))
        root.bind("<ButtonPress>", lambda e: cls.received.put(("click", e.num)))
        root.bind("<Motion>", lambda e: cls.received.put(("motion", e.x_root, e.y_root)))
        root.update()
        cls.hwnd = int(root.wm_frame(), 16)
        root.focus_force()
        cls.root = root
        cls.ready.set()
        root.mainloop()

    @classmethod
    def drain(cls, wait=0.3):
        time.sleep(wait)
        events = []
        while True:
            try:
                events.append(cls.received.get_nowait())
            except queue.Empty:
                return events

    def test_1_single_key_is_delivered_and_released(self):
        self.drain(0)
        self.bridge.tap_key(WINDOW_TITLE, "f", 80)
        events = [e for e in self.drain() if e[0] in ("down", "up")]
        self.assertIn(("down", "f"), events)
        self.assertIn(("up", "f"), events)

    def test_2_key_combination_is_held_together(self):
        self.drain(0)
        self.bridge.tap_chord(WINDOW_TITLE, ["shift", "tab"], 80)
        events = [e for e in self.drain() if e[0] in ("down", "up")]
        keys = [(kind, key.replace("_l", "")) for kind, key in events]
        tab_down = keys.index(("down", "tab"))
        self.assertLess(keys.index(("down", "shift")), tab_down)
        self.assertLess(tab_down, keys.index(("up", "shift")))

    def test_3_text_is_typed(self):
        self.drain(0)
        self.bridge.type_text(WINDOW_TITLE, "abc", interval_ms=30)
        typed = [key for kind, key in self.drain() if kind == "down"]
        self.assertEqual(typed, ["a", "b", "c"])

    def test_4_mouse_hold_and_double_click_reach_the_window(self):
        self.drain(0)
        self.bridge.hold_mouse_button(WINDOW_TITLE, "left", 60)
        step = self.bridge.validate_step_options({"button": "left", "clicks": 2, "click_ms": 40, "settle_ms": 0})
        hwnd, _ = self.bridge.foreground_client_region()
        self.bridge.execute_step(WINDOW_TITLE, step, hwnd)
        clicks = [e for e in self.drain() if e[0] == "click"]
        self.assertEqual(len(clicks), 3)

    def test_5_relative_mouse_moves_the_pointer(self):
        import pyautogui
        start = pyautogui.position()
        self.bridge.move_mouse(WINDOW_TITLE, 40, 20, 100)
        time.sleep(0.2)
        end = pyautogui.position()
        # Pointer acceleration can scale the distance; the direction must match.
        self.assertGreater(end[0] - start[0], 0)
        self.assertGreater(end[1] - start[1], 0)

    def test_6_input_stops_when_another_window_is_in_front(self):
        with self.assertRaisesRegex(ValueError, "no input was sent"):
            self.bridge.tap_key("Some Other Game", "f", 50)


if __name__ == "__main__":
    unittest.main()
