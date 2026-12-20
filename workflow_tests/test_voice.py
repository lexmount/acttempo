import runpy
import unittest
from pathlib import Path

measure = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))["measure"]


class TestCapture(unittest.TestCase):
    def test_interruption_comparison_uses_both_complete_cohorts(self):
        select = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))[
            "select_clips"
        ]
        paired = select(False, True)
        self.assertEqual(len(paired), 400)
        self.assertEqual(
            set(paired),
            {
                f"{source}/{i}"
                for source in ("user_interruption", "synthetic_user_interruption")
                for i in range(1, 201)
            },
        )
        self.assertTrue(set(select(False, False)) < set(paired) < set(select(True, False)))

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

    def test_pause_needs_an_annotated_overlap_and_250ms_of_quiet(self):
        def levels(active):
            return "\n".join(
                [
                    "ready,100,20",
                    *[f"{20 + i / 50},0.02,{0.2 if active(i) else 0}" for i in range(-30, 211)],
                    "end",
                ]
            )

        text = levels(lambda i: 20 <= i < 30 or 40 <= i < 50)
        # 200 ms of quiet at 0.6 s does not count. Sustained quiet begins at 1 s.
        self.assertEqual(measure(text, 100, 101, 1, 0.5)["quiet_ms"], 500)
        for other, onset in (
            (text, None),
            (levels(lambda i: i < 20), 0.5),
            (self.sample(0.2), 0.5),
        ):
            if isinstance(other, list):
                other = "\n".join(other)
            self.assertNotIn("quiet_ms", measure(other, 100, 101, 1, onset))

    def test_voice_waveform_preserves_levels_and_duration(self):
        from tempfile import TemporaryDirectory

        import numpy as np
        import soundfile as sf

        waveform = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))[
            "waveform"
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.wav"
            for rate in (16000, 24000, 48000):
                for subtype in ("PCM_16", "FLOAT"):
                    data = np.tile([0.0, 0.5, 0, -0.5], rate // 40)
                    sf.write(path, data, rate, subtype=subtype)
                    pcm = waveform(path)
                    self.assertEqual(len(pcm), 4800)
                    self.assertEqual((pcm.min(), pcm.max()), (-16384, 16384))
                    np.testing.assert_array_equal(pcm[:: 48000 // rate], data * 32768)
            sf.write(path, np.zeros(1000), 24000)
            with self.assertRaisesRegex(ValueError, "silent"):
                waveform(path)


class TestRecovery(unittest.TestCase):
    def test_unstarted_voice_session_can_retry_but_failed_cleanup_cannot(self):
        retryable = runpy.run_path(str(Path(__file__).parents[1] / "scripts/check-voice.py"))[
            "retryable"
        ]
        error = "Voice input not acknowledged\nCommand '[launcher, 'listen']' returned non-zero exit status 1."
        self.assertTrue(retryable(error))
        self.assertFalse(retryable(error + "\nCannot confirm idle Skydive composer"))
        self.assertFalse(retryable("Desktop not ready"))
