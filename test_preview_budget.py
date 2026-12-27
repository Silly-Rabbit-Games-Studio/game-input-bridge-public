import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
from PIL import Image
import offline_stubs
import game_input_mcp as m
import game_input_controls as controls
from test_game_reflex import SimulatedGame, RED
from fast_game_client import Bridge


class Budget(unittest.TestCase):
    def test_capture_budget(self):
        import time
        import game_input_view as view
        from test_reflex_tool import FakeCapture
        rect = dict(left=0, top=0, width=960, height=540)
        with (patch.object(view, "open_capture", return_value=FakeCapture()),
              patch.object(view, "foreground_client_region", return_value=(7, rect)),
              patch.object(m, "foreground_client_region", return_value=(7, rect)),
              patch.object(m, "require_target"), patch.object(m, "last_view", None),
              patch.object(m, "turn_count", 10), patch.object(m, "checkpoint_at", 0),
              patch.object(m, "preview_gate", m.PreviewGate())):
            def capture(mode):
                return m.capture_result("Minecraft", 7, {}, time.perf_counter(), image_mode=mode)
            first = capture("auto")
            self.assertEqual(first.structuredContent["image_width"], 480)
            self.assertEqual(len(first.content), 2)
            second = capture("auto")
            self.assertEqual(len(second.content), 1)
            self.assertIn("checkpoint_due", second.structuredContent)
            self.assertEqual(second.structuredContent["image_bytes"], 0)
            self.assertEqual(len(capture("always").content), 2)

    def test_gate(self):
        gate = m.PreviewGate()
        frame = Image.new("RGB",(480,270))
        self.assertFalse(gate.compare(1,frame,{},True,1))
        for i in range(4):
            self.assertTrue(gate.compare(1,frame,{},True,1.1))
        self.assertFalse(gate.compare(1,frame,{},True,1.2))
        self.assertFalse(gate.compare(1,frame,{},True,4))
        self.assertFalse(gate.compare(2,frame,{},True,4))
        self.assertFalse(gate.compare(2,frame,{},False,4))
        changed = frame.copy()
        changed.paste("red",(12,12,24,24))
        self.assertFalse(gate.compare(2,changed,{},True,4.1))

    def test_limits(self):
        controls.validate_sequence_steps([{}]*8)
        with self.assertRaises(ValueError):
            controls.validate_sequence_steps([{}]*9)
        with self.assertRaises(ValueError):
            controls.validate_sequence_steps([dict(keys=["w"],duration_ms=1400)]*8)
        with self.assertRaises(ValueError):
            m.play_sequence("Minecraft",[{}],stop_on_change=float("nan"))

    def test_route(self):
        sim = SimulatedGame(target_x=0)
        result = sim.run(color=RED,checkpoints=(RED,))
        self.assertEqual(result.stop_reason,"checkpoints_complete")
        self.assertEqual(result.reached,2)
        result = sim.run(color=RED,checkpoints=((0,0,255),))
        self.assertEqual(result.stop_reason,"target_lost")

    def test_guard(self):
        for color, reason in [("black","possible_stall"),("white","scene_change")]:
            rect = {"width":160,"height":90}
            frames = [(Image.new("RGB",(160,90),c),rect) for c in ("black", color)]
            with (patch.object(m,"require_target",return_value="Minecraft"),
                  patch.object(m,"foreground_client_region",return_value=(5,rect)),
                  patch.object(m,"grab_before_view",side_effect=[f for f, _ in frames]),
                  patch.object(m,"execute_step",return_value={"action_ms":1}) as step,
                  patch.object(m,"capture_result",side_effect=lambda *a,**k:a[2])):
                result = m.play_sequence("Minecraft",[dict(keys=["w"])]*8)
                self.assertEqual(step.call_count,1)
                self.assertEqual(result["stop_reason"],reason)
                self.assertFalse(result["sequence_completed"])


class Journal(unittest.IsolatedAsyncioTestCase):
    async def test_private_checkpoint(self):
        responses = [SimpleNamespace(isError=False,structuredContent=d) for d in
                     ({"checkpoint_due":"due","turn_count":12}, {}, {})]
        session = SimpleNamespace(call_tool=AsyncMock(side_effect=responses))
        client = Bridge(session,True)
        client.journal("Minecraft","Visit tavern","near door")
        await client.step("Minecraft")
        await client.resume_notes("Minecraft")
        self.assertEqual([x.args[0] for x in session.call_tool.call_args_list],
                         ["play_step","record_game_lesson","get_game_learning"])
        self.assertFalse(client.checkpoint_due)
