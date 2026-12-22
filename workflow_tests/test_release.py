import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from livearena import release as pub
from workflow_tests.test_paired import example


class TestRelease(unittest.TestCase):
    def test_transient_read_only(self):
        client = pub.YoursClient("test")
        with (
            patch.object(
                pub.PublicationClient,
                "request",
                side_effect=[(429, b"", {}), (200, b"", {}), (503, b"", {})],
            ) as request,
            patch.object(pub.time, "sleep"),
        ):
            self.assertEqual(client.request(pub.BASE, "/read")[0], 200)
            self.assertEqual(client.request(pub.BASE, "/write", b"data")[0], 503)
            with self.assertRaises(ValueError):
                client.request("https://example.com", "/read")
            self.assertEqual(request.call_count, 3)

    def test_links(self):
        doc = pub.entry(
            '<html lang="zh"><a href="../en/">English</a><a href="tasks.html">Tasks</a></html>',
            "zh",
        )
        self.assertIn('href="en/"', doc)
        self.assertIn('href="zh/tasks.html"', doc)

    def test_changed_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "data.json"
            source.write_text(json.dumps(example()))
            pub.package(source, root / "en", "en")
            track = pub.track(root / "en", "en")
            track.archive.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                track.validate_package()


class WheelMetadata(unittest.TestCase):
    def test_read_notice_from_both_wheel_layouts(self):

        with patch("livearena.release.distribution") as dist:
            for filename in ("licenses/NOTICE", "NOTICE"):
                dist.return_value.read_text.side_effect = {filename: "terms"}.get
                self.assertEqual(pub.installed_notice("NOTICE"), "terms")
