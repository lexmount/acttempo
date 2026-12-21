import runpy
import tempfile
import unittest
from pathlib import Path

import numpy as np

record = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/record-example.py"))


class LiveRecording(unittest.TestCase):
    def test_interrupt_removes_only_queued_reply_and_retains_caller(self):
        capture = record["Capture"](Path("unused"))
        now = 0
        capture.pos = lambda: now
        wave = np.full(2400, 8192, dtype="<i2").tobytes()
        capture.input(wave)
        capture.output(wave)
        now = 1200
        capture.flush()
        self.assertTrue(np.all(capture.tracks[0, :2400] == 0.25))
        self.assertTrue(np.all(capture.tracks[1, :1200] == 0.25))
        self.assertFalse(capture.tracks[1, 1200:].any())
        now = 2000
        capture.output(wave)
        self.assertTrue(np.all(capture.tracks[1, 2000:4400] == 0.25))

    def test_missing_video_cannot_create_a_completed_trial(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture = record["Capture"](Path(tmp))
            capture.video_path = Path(tmp) / "partial.webm"
            capture.video_path.touch()
            with self.assertRaises(RuntimeError):
                capture.save("miniwob", {})
            self.assertFalse((Path(tmp) / "trial.json").exists())
