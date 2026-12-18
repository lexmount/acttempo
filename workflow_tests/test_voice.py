import runpy
import unittest
from pathlib import Path

measure = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))["measure"]


class TestCapture(unittest.TestCase):
    def sample(self, peak=0):
        return ["ready,100,20", *[f"{20 + i / 50},0.02,{peak}" for i in range(-30, 211)], "end"]

    def test_zero_output_remains_unmeasured(self):
        data = measure("\n".join(self.sample()), 100, 101, 1, 0.5)
        self.assertFalse(data["output_active"])
        self.assertFalse(data["overlap"])
        self.assertNotIn("stop_ms", data)

    def test_overlap_requires_audio_and_no_gaps(self):
        lines = self.sample(0.2)
        self.assertTrue(measure("\n".join(lines), 100, 101, 1, 0.5)["overlap"])
        del lines[48]
        with self.assertRaises(ValueError):
            measure("\n".join(lines), 100, 101, 1, 0.5)

    def test_playback_rejects_underflow_and_closes_stream(self):
        from unittest.mock import MagicMock

        play = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))["play"]
        stream = MagicMock()
        stream.return_value.__enter__.return_value.write.return_value = True
        with self.assertRaisesRegex(RuntimeError, "underflow"):
            play(stream, 7, b"audio")
        stream.return_value.__exit__.assert_called_once()
        stream.return_value.__enter__.return_value.write.return_value = False
        begin, end = play(stream, 7, b"audio")
        self.assertLessEqual(begin, end)

    def test_failed_capture_reaps_a_stuck_child(self):
        import subprocess
        import sys

        capture = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))[
            "capture"
        ]
        command = [sys.executable, "-c", "import time; time.sleep(60)"]
        with self.assertRaises(TimeoutError):
            with capture(command, subprocess.DEVNULL) as child:
                raise TimeoutError("no ready signal")
        self.assertIsNotNone(child.returncode)
