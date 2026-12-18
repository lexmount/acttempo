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
