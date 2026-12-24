import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from livestage import release as pub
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

    def test_rebrand_keeps_verified_links_for_the_same_study_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "data.json"
            source.write_text(json.dumps(example()))
            for lang in ("en", "zh"):
                folder = root / lang
                folder.mkdir()
                title = pub.TITLES[lang]
                binding = dict(site_slug=lang, share_url=f"{pub.BASE}/v/{lang}", expected_version="ver_1")
                for old in ("Another study · Example", title.replace("LiveStage", "Example")):
                    target = dict(base_url=pub.BASE, title=old, visibility="public", **binding)
                    profile = folder / "profile.json"
                    profile.write_text(json.dumps(dict(language=lang, publication=target)))
                    with patch.dict(pub.TITLES, {lang: old}):
                        pub.package(source, folder, lang)
                    track = pub.track(folder, lang)
                    receipt = dict(verified=True, slug=lang, versionId="ver_1", title=old,
                                   base_url=pub.BASE, share_url=binding["share_url"],
                                   archive_sha256=pub.file_sha256(track.archive), officialVersionId=None)
                    track.receipt.write_text(json.dumps(receipt))
                    if old.startswith("Another"):
                        with self.assertRaisesRegex(ValueError, "separate publication"):
                            pub.package(source, folder, lang)
                        self.assertEqual(json.loads(profile.read_bytes())["publication"], target)
                pub.package(source, folder, lang)
                self.assertEqual(json.loads(profile.read_bytes())["publication"], dict(target, title=title))
                receipt.update(title=title, versionId="ver_2", archive_sha256=pub.file_sha256(track.archive))
                track.receipt.write_text(json.dumps(receipt))
            report = pub.metadata(root)["reports"]["miniwob-v1"]
            self.assertEqual(report["urls"], {lang: f"{pub.BASE}/v/{lang}" for lang in ("en", "zh")})

            for bad in ("https://example.org/v/zh", pub.BASE + "/v/../admin", pub.BASE + "/v/zh?token=x", ""):
                track.receipt.write_text(json.dumps(dict(receipt, share_url=bad)))
                with self.assertRaises(ValueError):
                    pub.metadata(root)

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

        with patch("livestage.release.distribution") as dist:
            for filename in ("licenses/NOTICE", "NOTICE"):
                dist.return_value.read_text.side_effect = {filename: "terms"}.get
                self.assertEqual(pub.installed_notice("NOTICE"), "terms")
