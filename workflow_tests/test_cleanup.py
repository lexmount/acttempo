import asyncio
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from livearena.browser_live import sky_trial
from livearena.worker import invoke


class NativeCleanup(unittest.TestCase):
    def test_launcher_timeout_after_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "skydive.active"
            path = Path(tmp) / "task.html"
            page = Mock(
                url=path.as_uri(), bring_to_front=AsyncMock(), evaluate=AsyncMock(return_value=True)
            )
            actions = []

            def command(argv, **kw):
                actions.append(argv[-1])
                if argv[-1] == "start":
                    marker.touch()
                    raise subprocess.TimeoutExpired(argv, 10)
                return "ready"

            with (
                patch("subprocess.check_output", command),
                patch("pathlib.Path.cwd", return_value=Path(tmp)),
                self.assertRaises(subprocess.TimeoutExpired),
            ):
                asyncio.run(sky_trial(page, path, "test", "launcher", "typed", None))
            self.assertEqual(actions, ["check", "start", "stop"])
            self.assertFalse(marker.exists())

    def test_killed_worker_stops_only_its_own_session(self):
        for active in [False, True]:
            actions = []

            def run(argv, actions=actions, active=active, **kw):
                if argv[-1] == "stop":
                    actions.append("stop")
                    return
                if active:
                    (Path(kw["cwd"]) / "skydive.active").touch()
                raise subprocess.TimeoutExpired(argv, 230)

            with patch("subprocess.run", run), self.assertRaises(subprocess.TimeoutExpired):
                invoke(Path(os.sys.executable), "skydive", launcher="launcher")
            self.assertEqual(actions, ["stop"] if active else [])
