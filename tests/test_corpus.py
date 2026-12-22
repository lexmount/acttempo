import json
import tempfile
import unittest
from pathlib import Path

from livestage.__main__ import evaluate
from livestage.corpus import digest


class CorpusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "audio").mkdir()
        self.wav = self.root / "audio/a.wav"
        self.wav.write_bytes(b"sample")
        self.task = dict(
            id="a",
            family="writing",
            reference="Save a note",
            source=digest(b"Save a note"),
        )
        self.data = dict(
            **self.task,
            audio=digest(b"sample"),
            text="Save note",
            seconds=3,
            recognition=1.1,
            clean=True,
            gate=False,
            error="",
        )

    def replay(self):
        (self.root / "a.json").write_text(json.dumps(self.data))
        return evaluate([self.task], self.root)

    def test_omitted_word_and_empty_recognition(self):
        self.assertEqual(self.replay()["edits"], 1)
        self.data.update(text="", error="No speech heard")
        self.assertEqual(self.replay()["edits"], 3)

    def test_tampering_or_missing_audio(self):
        self.wav.write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.replay()
        self.wav.unlink()
        with self.assertRaises(ValueError):
            self.replay()

    def test_invalid_record(self):
        for key, value in (
            ("id", "b"),
            ("source", ""),
            ("seconds", float("inf")),
            ("clean", 1),
            ("recognition", -1),
            ("text", None),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                previous = self.data[key]
                self.data[key] = value
                try:
                    self.replay()
                finally:
                    self.data[key] = previous
