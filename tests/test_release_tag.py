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

    def test_release_requires_a_runtime_change_and_a_matching_reason(self):
        from scripts.check_release import check_plan, previous_version

        previous = previous_version(["v0.1.9", "miniwob-inputs-v1", "v0.2.0"])
        self.assertEqual(previous, (0, 2, 0))
        for version, kind in [("0.2.1", "patch"), ("0.3.0", "minor"), ("1.0.0", "major")]:
            with self.subTest(version=version):
                notes = f"## {version} ({kind})\n\nUsers can replay sessions."
                check_plan(previous, version, notes, True)
                with self.assertRaises(ValueError):
                    check_plan(previous, version, notes, False)
        for version, kind, reason in [
            ("0.2.0", "patch", "Duplicate"),
            ("0.1.10", "patch", "Older"),
            ("0.4.0", "minor", "Skipped"),
            ("0.3.0", "patch", "Wrong bump"),
            ("0.3.0", "minor", "  "),
        ]:
            with self.subTest(version=version), self.assertRaises(ValueError):
                check_plan(
                    previous,
                    version,
                    f"## {version} ({kind})\n{reason}\n## 0.2.0 (minor)\nOld",
                    True,
                )

    def test_only_installation_settings_count_as_runtime_changes(self):
        from scripts.check_release import runtime_settings

        project = {"version": "1.0.0", "dependencies": ["example==1"]}
        self.assertEqual(
            runtime_settings(project),
            runtime_settings(dict(project, version="1.0.1", description="New headline")),
        )
        self.assertNotEqual(
            runtime_settings(project), runtime_settings(dict(project, dependencies=["example==2"]))
        )
