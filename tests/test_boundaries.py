import os
import runpy
import subprocess
import unittest
from array import array
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from livestage.action_live import stream_audio

remote = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/desktop/remote.py"))


class TrialBoundaries(unittest.IsolatedAsyncioTestCase):
    async def test_partial_audio_chunk_finishes_before_controls_unlock(self):
        clock = 0.0
        sends = []

        async def wait(delay):
            nonlocal clock
            clock += delay

        agent = Mock()
        agent.feed_audio.side_effect = lambda data: sends.append((clock, len(data)))
        with patch("time.monotonic", lambda: clock), patch("asyncio.sleep", wait):
            await stream_audio(agent, array("h", [0] * 1200))
        self.assertEqual(sends, [(0, 1920), (0.04, 480)])
        self.assertAlmostEqual(clock, 0.05)

    async def test_failed_stop_closes_guest_before_returning(self):
        browser = AsyncMock()
        page = browser.new_page.return_value
        page.url = "about:blank"
        page.context.pages = [page]
        pipe = Mock(wait=AsyncMock())
        failure = subprocess.CalledProcessError(1, "stop")
        with (
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=pipe)),
            patch("subprocess.check_output", side_effect=["ready", "submitted", failure]) as launch,
            patch.object(Path, "exists", return_value=True),
            patch.object(Path, "unlink") as unlink,
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                await remote["drive"](
                    browser, Mock(), {"task": {"en": "Finish"}}, "launcher", "navigation"
                )
        self.assertEqual(launch.call_count, 3)
        unlink.assert_not_called()
        pipe.stdin.close.assert_called_once()
        pipe.wait.assert_awaited_once()
        page.context.close.assert_awaited_once()

    def test_policy_refusal_is_terminal_but_connection_failure_is_retryable(self):
        classify = remote["planner_error"]
        self.assertEqual(
            classify(
                "Invalid prompt: your prompt was flagged as potentially violating our usage policy."
            ),
            "policy_refusal",
        )
        with (
            patch.dict(os.environ, OPENAI_API_KEY="secret"),
            self.assertRaisesRegex(RuntimeError, "connection"),
        ):
            classify("connection reset")

    async def test_resume_never_reads_another_writers_partial_result(self):
        import fcntl
        import tempfile
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = SimpleNamespace(
                output=root,
                checkout=root,
                suite="navigation",
                product="freefall",
                case=None,
                offline=True,
            )
            (root / "freefall").mkdir()
            result = root / "freefall" / "task.json"
            result.write_text("{")
            with (
                (root / "desktop.lock").open("a") as lock,
                patch.dict(remote["main"].__globals__, tasks=lambda *_: {"task": b"task"}),
            ):
                fcntl.flock(lock, fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    await remote["main"](args)
                self.assertEqual(result.read_text(), "{")
