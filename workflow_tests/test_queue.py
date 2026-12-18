import io
import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

script = runpy.run_path(str(Path(__file__).parents[1] / "scripts/run-independent.py"))


class QueueTests(unittest.TestCase):
    def test_provider_outage_does_not_retry_terminal_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(
                checkout=root,
                output=root,
                worker="worker",
                model="test",
                task=None,
                audio=root,
                prior_freefall=None,
            )
            calls = []

            def run(cmd, **kwargs):
                if "--task" in cmd:
                    key = cmd[cmd.index("--task") + 1]
                    arm = "audio" if "--audio" in cmd else "typed"
                    calls.append((arm, key))
                    if len(calls) == 1:
                        return SimpleNamespace(returncode=1, stderr="Provider failed for first")
                    (root / arm / (key + ".json")).write_text('{"done":true,"raw":-1}')
                return SimpleNamespace(returncode=0, stdout="{}")

            for arm in ["typed", "audio"]:
                (root / arm).mkdir()
                (root / arm / "prior.json").write_text('{"done":true,"raw":-1}')
            queue = script["queue"]
            with (
                patch.dict(queue.__globals__, recordings=lambda: ["prior", "first", "second"]),
                patch("time.sleep"),
                patch("subprocess.run", run),
                patch.dict(os.environ, OPENAI_API_KEY="test"),
                redirect_stdout(io.StringIO()),
            ):
                queue(args, "freefall")
                self.assertEqual(
                    calls,
                    [
                        ("typed", "first"),
                        ("typed", "second"),
                        ("typed", "first"),
                        ("audio", "first"),
                        ("audio", "second"),
                    ],
                )
                calls.clear()
                del os.environ["OPENAI_API_KEY"]
                queue(args, "freefall")
                self.assertFalse(calls)
