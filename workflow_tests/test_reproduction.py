import hashlib
import runpy
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class ReproductionTests(unittest.TestCase):
    def test_stale_or_missing_evidence_does_not_publish_a_partial_report(self):
        reproduce = runpy.run_path(str(SCRIPTS / "reproduce.py"))["reproduce"]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "reports"
            with self.assertRaises(FileNotFoundError):
                reproduce(root, target)
            (root / "results").mkdir()
            (root / "results/standalone.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Different study"):
                reproduce(root, target)
            self.assertFalse(target.exists())
            target.mkdir()
            with self.assertRaises(FileExistsError):
                reproduce(root, target)

    def test_only_verified_members_are_installed_and_reused(self):
        tools = runpy.run_path(str(SCRIPTS / "prepare-studies.py"))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "clips.zip"
            selected = {"example/input.wav": hashlib.sha256(b"audio").hexdigest()}
            with ZipFile(src, "w") as z:
                z.writestr("example/input.wav", b"audio")
                z.writestr("../unwanted", b"other")
            dest = root / "data"
            with self.assertRaisesRegex(ValueError, "Wrong archive member"):
                tools["unpack"](src, dest, {"example/input.wav": "0" * 64})
            self.assertFalse(dest.exists())
            tools["unpack"](src, dest, selected)
            self.assertFalse((root / "unwanted").exists())
            tools["download"]("invalid:", dest, selected)
            (dest / "example/input.wav").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Changed input"):
                tools["download"]("invalid:", dest, selected)

    def test_live_desktop_profiles_can_be_scored(self):
        from livestage.desktop_report import suite_info

        runner = runpy.run_path(str(SCRIPTS / "desktop/remote.py"))
        for inventory in (SCRIPTS / "desktop").glob("*.tsv"):
            suite = inventory.stem
            for product in ("skydive", "freefall"):
                with self.subTest(suite=suite, product=product):
                    profile = runner["build_profile"](suite, product)
                    self.assertIn(runner["sign"](profile), suite_info(suite + "-1")[1][product])
