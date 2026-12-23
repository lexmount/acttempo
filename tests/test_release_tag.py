import unittest

from scripts.check_release import check_version


class ReleaseTests(unittest.TestCase):
    def test_only_canonical_locked_version(self):
        project = dict(name="livestage", version="0.1.0")
        check_version("v0.1.0", project, [project])
        for tag in ("v0.01.0", "v1", "0.1.0", "v0.1.1", "v0.1.0rc1", "miniwob-inputs-v1"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                check_version(tag, project, [project])
        with self.assertRaises(ValueError):
            check_version("v0.1.0", project, [dict(project, version="0.0.1")])
