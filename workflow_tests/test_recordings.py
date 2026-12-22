import unittest

from livestage.acoustic_pair import app_levels
from livestage.callers import callers
from livestage.recordings import delivery


class RecordingTests(unittest.TestCase):
    def test_controls_can_have_sound_without_an_interruption(self):
        row = dict(
            blocks=[[i / 100, 0.01, 0.2] for i in range(-40, 390)],
            begin=12,
            end=13,
            duration=1,
            onset=None,
            output_active=True,
            overlap=False,
        )
        self.assertEqual(app_levels(row, 1, None), (True, False))
        row["overlap"] = True
        with self.assertRaises(ValueError):
            app_levels(row, 1, None)

    def test_text_tool_requests_and_turns_do_not_count_as_audio(self):
        row = dict(
            id="test",
            sha="x",
            seconds=5,
            maxLag=0.1,
            stream=[],
            tools=[[1, "click"]],
            responses=[[2, "turn_complete"]],
        )
        self.assertFalse(delivery(row, "test", "x"))
        row["stream"] = [[2.1, 480]]
        self.assertTrue(delivery(row, "test", "x"))
        for stream in ([[1, 0]], [[4, 400], [3, 400]], [[9, 1]]):
            with self.assertRaises(ValueError):
                delivery(dict(row, stream=stream), "test", "x")
        with self.assertRaises(ValueError):
            delivery(row, "test", "other")

    def test_complete_caller_set(self):
        self.assertEqual(len(set(callers().values())), 45)
