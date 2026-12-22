import json
import tempfile
import unittest
from pathlib import Path

from livestage.batch import replay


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
            replay(self.inputs, self.out, "ptt", recognize, revision="r1", workers=1)
        rows = replay(self.inputs, self.out, "ptt", recognize, revision="r1", workers=2)
        self.assertEqual(calls, ["first", "second", "second"])
        self.assertEqual(rows["second"]["text"], "second")

    def test_reject_changed_profile_audio_or_evidence(self):
        def run(profile):
            replay(
                self.inputs,
                self.out,
                profile,
                lambda p: {"size": p.stat().st_size},
                revision="r1",
                workers=2,
            )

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
            replay(self.inputs, self.out, "ptt", change, revision="r1", workers=1)
        self.assertFalse(list(self.out.glob("*.json")))

    def test_protocol_change_rejects_cached_results_and_legacy_bindings(self):
        from harness.record_io import canonical_json_sha256, file_sha256

        def call(_):
            return {"events": [1]}

        replay(self.inputs, self.out, "live", call, revision="r1", workers=1)
        with self.assertRaises(ValueError):
            replay(self.inputs, self.out, "live", call, revision="r2", workers=1)
        legacy = {
            "result": call(None),
            "binding": canonical_json_sha256(["live", "first", file_sha256(self.inputs["first"])]),
        }
        legacy["digest"] = canonical_json_sha256(legacy)
        (self.out / "first.json").write_text(json.dumps(legacy))
        with self.assertRaises(ValueError):
            replay(self.inputs, self.out, "live", call, revision="r1", workers=1)
