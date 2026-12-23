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

    def test_release_plan_checks_committed_build_inputs(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        script = Path(__file__).resolve().parents[1] / "scripts/check_release.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=Test",
                        "-c",
                        "user.email=test@example.org",
                        "-c",
                        "commit.gpgsign=false",
                        *args,
                    ],
                    cwd=root,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )

            def commit():
                git("add", ".")
                git("commit", "-m", "candidate")

            def plan():
                return subprocess.run(
                    [sys.executable, script, "--plan"], cwd=root, capture_output=True, text=True
                )

            git("init", "-q")
            config = root / "pyproject.toml"
            config.write_text('[project]\nname="livestage"\nversion="0.3.0"\n')
            commit()
            git("tag", "v0.3.0")
            candidate = config.read_text().replace("0.3.0", "0.3.1")
            (root / "uv.lock").write_text('[[package]]\nname="livestage"\nversion="0.3.1"\n')
            (root / "CHANGELOG.md").write_text("## 0.3.1 (patch)\nInclude missing resources.")
            config.write_text(candidate + 'description="Copy edit"\n[tool.ruff]\nline-length=90\n')
            commit()
            config.write_text(candidate + '[build-system]\nrequires=["setuptools"]\n')
            rejected = plan()
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("No package", rejected.stderr)
            for change in [
                '[tool.setuptools.package-data]\nlivestage=["*.tsv"]',
                '[tool.setuptools.packages.find]\ninclude=["livestage*"]',
                '[build-system]\nrequires=["setuptools>=77"]',
                '[project.gui-scripts]\napp="livestage.cli:main"',
                'license-files=["LICENSE"]',
            ]:
                with self.subTest(change=change):
                    config.write_text(candidate + change + "\n")
                    commit()
                    result = plan()
                    self.assertEqual(result.returncode, 0, result.stderr)
            config.write_text(candidate)
            (root / "MANIFEST.in").write_text("include LICENSE\n")
            commit()
            result = plan()
            self.assertEqual(result.returncode, 0, result.stderr)
