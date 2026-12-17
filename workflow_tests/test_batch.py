import json
import tempfile
import unittest
from pathlib import Path

from osstone.batch import replay


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "output"
        self.inputs = {key: self.root / key for key in ("first", "second")}
        for key, path in self.inputs.items():
            path.write_text(key)

    def test_resume_after_failure_only_replays_missing_audio(self):
        calls = []

        def recognize(path):
            calls.append(path.name)
            if len(calls) == 2:
                raise ConnectionError()
            return {"text": path.read_text()}

        with self.assertRaises(ConnectionError):
            replay(self.inputs, self.out, "ptt", recognize, workers=1)
        rows = replay(self.inputs, self.out, "ptt", recognize, workers=2)
        self.assertEqual(calls, ["first", "second", "second"])
        self.assertEqual(rows["second"]["text"], "second")

    def test_reject_changed_profile_audio_or_evidence(self):
        def run(profile):
            replay(self.inputs, self.out, profile, lambda p: {"size": p.stat().st_size}, workers=2)

        run("voice")
        with self.assertRaises(ValueError):
            run("typed")
        self.inputs["first"].write_text("new recording")
        with self.assertRaises(ValueError):
            run("voice")
        self.inputs["first"].write_text("first")
        path = self.out / "second.json"
        row = json.loads(path.read_text())
        row["result"]["size"] = 0
        path.write_text(json.dumps(row))
        with self.assertRaises(ValueError):
            run("voice")

    def test_reject_mutation_during_measurement(self):
        def change(path):
            path.write_text("different audio")
            return {"valid": True}

        with self.assertRaises(ValueError):
            replay(self.inputs, self.out, "ptt", change, workers=1)
        self.assertFalse(list(self.out.glob("*.json")))
