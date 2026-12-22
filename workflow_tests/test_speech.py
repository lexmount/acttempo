import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from livestage.action_live import read_speech
from livestage.interruption import UNSCALED, check_legacy_fdb, versions


class SpeechTests(unittest.TestCase):
    def decode(self, values, subtype="FLOAT"):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "speech.wav"
            sf.write(path, np.array(values, dtype=np.float64), 24000, subtype=subtype)
            return read_speech(path)

    def test_same_waveform_reaches_worker_at_same_level(self):
        signal = [-1, -0.75, -0.25, 0, 0.125, 0.5, 0.75]
        for subtype in ("FLOAT", "PCM_16"):
            with self.subTest(subtype=subtype):
                pcm = self.decode(signal, subtype)
                self.assertEqual(pcm.dtype, np.dtype("<i2"))
                self.assertEqual(pcm.tolist(), [-32768, -24576, -8192, 0, 4096, 16384, 24576])

    def test_over_range_saturates_without_wrapping(self):
        self.assertEqual(self.decode([-1.4, 1, 1.2]).tolist(), [-32768, 32767, 32767])

    def test_unusable_prompt_cannot_start_a_trial(self):
        for values in ([0] * 240, [0.00003] * 240, [float("nan"), 0.9], [[0.4, -0.4]]):
            with self.assertRaises(ValueError):
                self.decode(values)

    def test_legacy_silent_interruptions_are_invalid_even_with_correct_actions(self):
        _, _, history = versions("freefall", "fdb")
        self.assertTrue(set(UNSCALED).issubset(history))
        trace = {"start": 0, "events": [[5000, "Blue"], [8000, "Red"]]}
        for revision in UNSCALED:
            with self.assertRaisesRegex(ValueError, "float WAV"):
                check_legacy_fdb("barge_in", trace, revision, {"started": True})
            check_legacy_fdb("backchannel", trace, revision, {"started": True})

    def test_resume_archives_only_verified_bad_audio_and_survives_a_restart(self):
        import json
        from types import SimpleNamespace
        from unittest.mock import patch

        from harness.record_io import canonical_json_sha256 as sign

        from livestage.interruption import events, run, sha

        profile, current, _ = versions("freefall", "fdb")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(
                output=root,
                product="freefall",
                suite="fdb",
                audio=root,
                offline=True,
                case=None,
                limit=None,
                worker=root / "worker",
            )
            folder = root / "freefall"
            folder.mkdir()
            audio = root / "sample.wav"
            audio.write_bytes(b"sample")
            files = {}
            records = {}
            for key, rev in [
                ("user_interruption-1", UNSCALED[0]),
                ("user_backchannel-1", UNSCALED[0]),
                (
                    "synthetic_user_interruption-1",
                    "d2f8451f8566283ceaf28c9097f9cff74a9c18b6fa45bb48a7c57961dd77c749",
                ),
            ]:
                files[key] = audio
                onset = 5000 + round(events()[key][1] * 1000)
                trace = dict(
                    start=0,
                    onset=onset,
                    duration=1000,
                    end=onset + 7000,
                    events=[[5000, "Blue"], [onset - 50, "Blue"], [onset + 1300, "Blue"]],
                )
                row = dict(
                    revision=rev, binding=sign([rev, profile, key, sha(audio)]), result=trace
                )
                row["digest"] = sign(row)
                path = folder / (key + ".json")
                path.write_text(json.dumps(row))
                records[key] = path.read_bytes()
            bad = folder / "user_interruption-1.json"
            with (
                patch("livestage.interruption.inputs", return_value=files),
                patch("livestage.interruption.events", return_value={k: events()[k] for k in files}),
                patch.dict("os.environ", OPENAI_API_KEY="test"),
                patch("subprocess.check_output") as worker,
            ):
                with self.assertRaisesRegex(ValueError, "float WAV"):
                    run(args)
                self.assertFalse((root / "withdrawn").exists())
                args.offline = False
                bad.write_bytes(records[bad.stem].replace(b'"start": 0', b'"start": 1'))
                with self.assertRaisesRegex(ValueError, "damaged"):
                    run(args)
                self.assertFalse((root / "withdrawn").exists())
                worker.assert_not_called()
                bad.write_bytes(records[bad.stem])
                worker.side_effect = RuntimeError("disconnected")
                with self.assertRaisesRegex(RuntimeError, "disconnected"):
                    run(args)
                self.assertFalse(bad.exists())
                self.assertEqual(
                    (root / "withdrawn" / "freefall" / UNSCALED[0] / bad.name).read_bytes(),
                    records[bad.stem],
                )
                worker.side_effect = None
                worker.return_value = json.dumps(json.loads(records[bad.stem])["result"])
                run(args)
                run(args)
                self.assertEqual(worker.call_count, 2)
                self.assertEqual(json.loads(bad.read_bytes())["revision"], current)
                for k in files:
                    if k != bad.stem:
                        self.assertEqual((folder / (k + ".json")).read_bytes(), records[k])
