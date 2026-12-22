import asyncio
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from livearena.desktop_report import pair

DESKTOP = Path(__file__).resolve().parents[1] / "scripts" / "desktop"
REMOTE = runpy.run_path(str(DESKTOP / "remote.py"))


class WorkspaceTests(unittest.TestCase):
    def test_skydive_timeout_keeps_the_initial_frame(self):
        page = AsyncMock(url="about:blank")
        page.context.pages = [page]
        browser = AsyncMock()
        browser.new_page.return_value = page
        pipe = Mock(wait=AsyncMock())
        pipe.stdout.readline = AsyncMock(return_value=b"/9j/2Q==")

        async def evaluate(script, *args):
            if args:
                rpc = page.expose_binding.call_args.args[1]
                await rpc({"frame": page.main_frame}, "screen")

        page.evaluate.side_effect = evaluate
        page.wait_for_function.side_effect = TimeoutError()
        task = {"id": "test", "task": {"en": "Create a document"}}
        drive = REMOTE["drive"]
        with (
            patch.dict("sys.modules", {"playwright.async_api": Mock(TimeoutError=TimeoutError)}),
            patch.dict(drive.__globals__, voice_start=AsyncMock()),
            patch("asyncio.create_subprocess_exec", return_value=pipe),
            patch("subprocess.check_output", return_value="ready"),
            patch.object(Path, "exists", return_value=False),
        ):
            status, actions = asyncio.run(drive(browser, Mock(), task, "launcher", "workspace"))
        self.assertEqual(status, "timeout")
        self.assertEqual([action[1] for action in actions], ["screen"])

    def test_unprovisioned_project_stops_before_opening_xcode(self):
        guest = Mock()
        guest.call.side_effect = [None, RuntimeError("Missing fixture")]
        task = {"id": "test", "pre_command": "open -a Xcode /Users/ec2-user/Documents/BenchmarkApp"}
        with self.assertRaisesRegex(RuntimeError, "Missing fixture"):
            REMOTE["Guest"].workspace(guest, task)
        for call in guest.call.call_args_list:
            self.assertNotIn("open -a", call.args[0])

    def test_reject_reused_mac_before_initializing_documents(self):
        task = {"id": "test", "grading_command": [], "pre_command": "open -a Pages"}
        guest = Mock()
        with self.assertRaises(ValueError):
            asyncio.run(
                REMOTE["run_case"]("workspace", guest, json.dumps(task), None, {}, None, None)
            )
        guest.call.assert_not_called()
        guest.workspace.assert_not_called()
        guest.reset.assert_not_called()

    def test_partial_run_cannot_be_reported_as_complete(self):
        inventory = (DESKTOP / "workspace.tsv").read_text()
        published = {
            row.split()[0]
            for path in DESKTOP.glob("*.tsv")
            if path.stem != "workspace"
            for row in path.read_text().splitlines()
        }
        extra = {row.split()[0] for row in inventory.splitlines()}
        self.assertEqual(len(extra), 49)
        self.assertFalse(published & extra)
        with self.assertRaisesRegex(ValueError, "both complete"):
            pair(
                dict(
                    edition="workspace-1", inventory=inventory, runs={"freefall": {}, "skydive": {}}
                )
            )

    def test_silent_start_cannot_trigger_an_evaluation(self):
        import tempfile
        import wave

        with tempfile.TemporaryDirectory() as directory:
            with wave.open(str(Path(directory) / "input.wav"), "wb") as stream:
                stream.setparams((1, 2, 24000, 0, "NONE", ""))
                stream.writeframes(bytes(48000))
            launch = Mock()
            with self.assertRaisesRegex(RuntimeError, "Silent"):
                asyncio.run(REMOTE["voice_start"](Path(directory) / "launcher", launch))
            launch.assert_not_called()

    def test_safari_can_receive_a_paper_link_but_not_multiline_code(self):
        route = REMOTE["workspace_text"]
        link = "https://neurips.cc/virtual/2024/poster/94798"
        self.assertEqual(route("Safari", "text " + link, True), "url " + link)
        self.assertIsNone(route("Safari", "text " + link, False))
        self.assertIsNone(route("Safari", "text line one\nline two", True))
        self.assertIsNone(route("Terminal", "text " + link, True))
        self.assertTrue(route("Pages", "text line one\nline two", True).startswith("source "))
