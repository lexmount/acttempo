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

    def test_comparisons_have_audio_and_one_shared_timeline(self):
        for digest, entry in json.loads((MEDIA / "index.json").read_bytes()).items():
            item = export(digest, None)
            raw = (MEDIA / entry["file"]).read_bytes()
            self.assertIn(b"soun", raw)
            self.assertIn(b"mp4a", raw)
            for language in ("en", "zh"):
                html = panel(item, language)
                self.assertEqual(html.count("<video "), 1)
                self.assertNotIn(" muted", html)
                self.assertEqual(html.count('type="radio"'), 3)
                self.assertIn("Skydive", html)
                self.assertIn("Freefall", html)
                if item["task"] == "user_interruption/1":
                    self.assertIn("572", html)
                    self.assertIn("1.012", html)
