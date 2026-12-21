import json
import tempfile
import unittest
from pathlib import Path

from acttempo.showcase import MEDIA, export, panel


class Showcase(unittest.TestCase):
    def test_unrelated_or_changed_evidence_cannot_show_an_old_clip(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            self.assertIsNone(export("0" * 64, dest))
            self.assertEqual(list(dest.iterdir()), [])
            digest, item = next(iter(json.loads((MEDIA / "index.json").read_bytes()).items()))
            (dest / "index.json").write_text(json.dumps({digest: item}))
            (dest / item["file"]).write_bytes(b"bad video")
            with self.assertRaises(ValueError):
                export(digest, dest, dest)

    def test_one_clip_for_both_languages_with_a_text_alternative(self):
        for digest in json.loads((MEDIA / "index.json").read_bytes()):
            with tempfile.TemporaryDirectory() as tmp:
                item = export(digest, Path(tmp))
                for lang in ["en", "zh"]:
                    html = panel(item, lang)
                    self.assertIn(item[lang][1], html)
                    self.assertIn('preload="none"', html)
                    self.assertNotIn("autoplay", html)
                    self.assertIn(item["file"], html)
                self.assertEqual(len(list(Path(tmp).glob("*.mp4"))), 1)

    def test_recorded_example_matches_displayed_switch_latency(self):
        for sample in json.loads((MEDIA / "index.json").read_bytes()).values():
            if sample["kind"] != "capture":
                continue
            result = sample["events"]["result"]
            self.assertEqual(sample["task"], result["id"])
            if "onset" not in result:
                continue
            first_red = next(
                t for t, color in result["events"] if color == "Red" and t >= result["onset"]
            )
            for lang in ("en", "zh"):
                self.assertIn(f"{(first_red - result['onset']) / 1000:.3f}", sample[lang][2])
