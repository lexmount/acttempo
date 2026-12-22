import asyncio
import json
import runpy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from livearena.showcase import MEDIA, export, panel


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
                self.assertIn("独立补录" if language == "zh" else "Recorded separately", html)
                self.assertNotIn("Reconstructed", html)
                self.assertEqual(set(entry["recordings"]), {"skydive", "freefall"})
                self.assertEqual(len({v["screen.webm"] for v in entry["recordings"].values()}), 2)


class ReplyStream(unittest.IsolatedAsyncioTestCase):
    async def test_final_packet_failure_is_not_a_successful_capture(self):
        script = Path(__file__).resolve().parents[1] / "scripts/capture-reply.py"
        stream = runpy.run_path(str(script))["stream"]
        client = AsyncMock()
        sent = asyncio.Event()

        async def fail():
            await sent.wait()
            raise RuntimeError("backend failed")

        async def send(*args):
            sent.set()
            await asyncio.sleep(0)

        client.send_audio.side_effect = send
        with self.assertRaisesRegex(RuntimeError, "backend failed"):
            await stream(client, fail, bytes(1920), time.monotonic())
        client.close.assert_awaited_once()

    async def test_normal_stop_closes_the_backend(self):
        script = Path(__file__).resolve().parents[1] / "scripts/capture-reply.py"
        stream = runpy.run_path(str(script))["stream"]
        client = AsyncMock()
        await stream(client, asyncio.Event().wait, bytes(1920), time.monotonic())
        client.close.assert_awaited_once()


class RecordingPair(unittest.TestCase):
    def test_only_matching_intact_trials_can_be_paired(self):
        import hashlib

        script = Path(__file__).resolve().parents[1] / "scripts/render-comparisons.py"
        pair = runpy.run_path(str(script))["pair"]
        with tempfile.TemporaryDirectory() as tmp:
            left, right = [Path(tmp) / name for name in ("skydive", "freefall")]
            for folder in (left, right):
                folder.mkdir()
                files = {}
                for name in ("screen.webm", "audio.wav"):
                    data = (folder.name + name).encode()
                    (folder / name).write_bytes(data)
                    files[name] = hashlib.sha256(data).hexdigest()
                (folder / "trial.json").write_text(
                    json.dumps(
                        dict(case="miniwob", task="one", product=folder.name, trim=0.1, files=files)
                    )
                )
            self.assertEqual(len(pair(left, right)), 2)
            with self.assertRaises(ValueError):
                pair(right, left)
            manifest = right / "trial.json"
            original = manifest.read_text()
            manifest.write_text(original.replace('"one"', '"two"'))
            with self.assertRaises(ValueError):
                pair(left, right)
            manifest.write_text(original)
            (left / "audio.wav").write_bytes(b"incomplete")
            with self.assertRaises(ValueError):
                pair(left, right)
