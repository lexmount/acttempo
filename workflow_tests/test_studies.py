import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from livestage.catalog import EDITIONS
from livestage.playback import inventory
from livestage.studies import ADAPTERS, Study


class StudyTests(unittest.TestCase):
    def test_known_editions_have_a_renderer_and_unknown_inputs_fail_closed(self):
        self.assertTrue(all(spec["kind"] in ADAPTERS for spec in EDITIONS.values()))
        for value in (None, {}, {"edition": "made-up"}, {"edition": "macosworld-217"}):
            with self.assertRaises(ValueError):
                Study(json.dumps(value).encode())

    def test_new_evidence_drives_both_outputs_without_old_observations(self):
        rows = []
        for key, (sha, onset) in inventory().items():
            arm, number = key.split("/")
            if arm not in ("user_interruption", "synthetic_user_interruption"):
                continue
            passed = number == "2"
            rows.append(
                dict(
                    arm=arm,
                    id=number,
                    onset=onset,
                    sha=sha,
                    sky_active=True,
                    sky_overlap=False,
                    free_active=passed,
                    sky_trace="a" * 64,
                    free_trace="b" * 64,
                    status="matched" if passed else "no verified overlap",
                    stop_ms=123 if passed else None,
                    signal_ms=120 if passed else None,
                )
            )
        with TemporaryDirectory() as folder:
            source = Path(folder) / "results.json"
            source.write_text(json.dumps(dict(edition="fdb-acoustic-1", rows=rows)))
            output = Path(folder) / "report"
            cmd = [sys.executable, "-m", "livestage.cli"]
            result = subprocess.check_output([*cmd, "snapshot", source])
            [snapshot] = json.loads(result)
            self.assertIsNone(snapshot["observation"])
            self.assertEqual(sum(r["freefall"] for r in snapshot["samples"]), 2)
            self.assertEqual(
                snapshot["performance"]["freefall"]["times"]["silence"]["medianMs"], 123
            )
            subprocess.run([*cmd, "report", source, output], check=True)
            for lang in ("zh", "en"):
                home = (output / lang / "index.html").read_text()
                self.assertIn("2/400", home)
                self.assertNotIn("lighthouse", home)
                self.assertNotIn("399/400", home)
                self.assertNotIn("没有播放语音回答", home)
                self.assertNotIn("All 400 app tracks were silent", home)
                for label in ("v1.5", "v1.0"):
                    self.assertIn(label, (output / lang / "findings.html").read_text())
                self.assertEqual((output / lang / "paired.json").read_bytes(), source.read_bytes())
