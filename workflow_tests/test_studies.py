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


class UbuntuTests(unittest.TestCase):
    def test_partial_credit_survives_site_snapshot_and_bilingual_report(self):
        from livestage.paired import build
        from livestage.reproduce import totals

        a = dict(
            score=0.25, actions=1, first_ms=350, elapsed_ms=9300, status="finish", model="1002633"
        )
        b = dict(
            score=0,
            actions=0,
            first_ms=None,
            elapsed_ms=1800,
            status="unconfirmed",
            model="gpt-6-luna",
            max_tokens=16384,
        )
        rows = [dict(id=f"{i:03}", skydive=a, freefall=b) for i in range(1, 109)]
        rows[0]["freefall"] = dict(b, guest_confirmations=11, status="asked")
        rows[1]["freefall"] = dict(b, status="max_turns")
        raw = json.dumps(dict(edition="osworld-v2.1", rows=rows)).encode()
        study = Study(raw)
        snapshot = study.snapshot()
        self.assertEqual(snapshot["samples"][0]["skydive"], 0.25)
        self.assertEqual(snapshot["performance"]["freefall"]["times"]["first"]["n"], 0)
        self.assertEqual(totals(study)["skydive"], 0.25)
        with TemporaryDirectory() as name:
            root = Path(name)
            source = root / "input.json"
            source.write_bytes(raw)
            build(source, root / "report")
            for language in ("en", "zh"):
                folder = root / "report" / language
                self.assertIn(
                    "Confirmation required" if language == "en" else "操作需要人工确认",
                    (folder / "ubuntu-108.html").read_text(),
                )
                self.assertIn(
                    "Planner turn limit" if language == "en" else "达到规划轮数上限",
                    (folder / "ubuntu-002.html").read_text(),
                )
                self.assertIn("25.0", (folder / "index.html").read_text())
                self.assertIn(
                    "11 requests" if language == "en" else "11 次操作",
                    (folder / "index.html").read_text(),
                )
                self.assertIn("ubuntu-108.html", (folder / "tasks.html").read_text())
                self.assertIn("0.250", (folder / "ubuntu-108.html").read_text())
                self.assertEqual((folder / "paired.json").read_bytes(), raw)
