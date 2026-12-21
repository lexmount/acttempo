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

    def test_reply_after_other_agent_finished_remains_audible_on_its_own_side(self):
        import os
        import shutil
        import subprocess

        import soundfile as sf

        ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("FFmpeg required for live media export")
        render = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "scripts/render-comparisons.py")
        )
        with tempfile.TemporaryDirectory() as tmp:
            short = Path(tmp) / "short.wav"
            long = Path(tmp) / "long.wav"
            samples = np.zeros((48000, 2))
            sf.write(short, samples[:24000], 24000)
            samples[36000:38000, 1] = 0.25
            sf.write(long, samples, 24000)
            for side, paths in enumerate([(long, short), (short, long)]):
                inputs = [part for path in paths for part in ("-i", path, "-i", path)]
                raw = subprocess.check_output(
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        *inputs,
                        "-filter_complex",
                        ";".join(render["audio_filters"]()),
                        "-map",
                        "[audio]",
                        "-t",
                        "2",
                        "-f",
                        "f32le",
                        "-",
                    ],
                    timeout=10,
                )
                stereo = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
                self.assertGreater(float(stereo[36000:38000, side].mean()), 0.15)
                self.assertFalse(stereo[:, 1 - side].any())
