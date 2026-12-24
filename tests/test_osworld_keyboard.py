import importlib.util
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from livestage.osworld_live import guest_keyboard, osworld_planner, relay_input

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
GUEST = runpy.run_path(str(SCRIPTS / "osworld-guest.py"))


def press(*keys):
    return [SimpleNamespace(kind="key_down", key=k) for k in keys]


class KeyboardTests(unittest.IsolatedAsyncioTestCase):
    async def test_unstarted_requests_only(self):
        class TransportError(Exception):
            pass

        class Provider:
            calls = 0

            async def stream(self, responses):
                self.calls += 1
                for item in responses.pop(0):
                    if isinstance(item, Exception):
                        raise item
                    yield item

        transport = SimpleNamespace(
            TimeoutException=TransportError,
            NetworkError=TransportError,
            RemoteProtocolError=TransportError,
        )
        with patch.dict(sys.modules, httpx=transport), patch("asyncio.sleep"):
            planner = osworld_planner(Provider)()
            sequence = [[TransportError()], ["click"]]
            self.assertEqual([s async for s in planner.stream(sequence)], ["click"])
            self.assertEqual(planner.calls, 2)
            for sequence, error, n in [
                ([["click", TransportError()]], TransportError, 1),
                ([[TransportError()]] * 3, TransportError, 3),
                ([[ValueError()]], ValueError, 1),
            ]:
                planner = osworld_planner(Provider)()
                with self.assertRaises(error):
                    async for _ in planner.stream(sequence):
                        pass
                self.assertEqual(planner.calls, n)

    def test_decision_summary_excludes_model_content(self):
        counts = runpy.run_path(str(SCRIPTS / "osworld-client.py"))["DecisionCounts"]()
        self.assertTrue(counts)
        counts.event("decision_error", error="private detail")
        counts.event(
            "decision",
            answers=[
                dict(name="needs_replan", probability=0.1),
                dict(name="needs_replan", probability=0.6),
                dict(name="step_done", probability=0.9),
                dict(name="private", choice="private"),
            ],
        )
        self.assertEqual(
            dict(counts.counts), dict(errors=1, needs_replan=2, replan_requested=1, step_done=1)
        )

    def test_modifier_is_released_after_failed_click(self):
        log = []

        @contextmanager
        def hold(keys):
            log.append(keys)
            try:
                yield
            finally:
                log.append("released")

        def click(x, y):
            log.append((x, y))
            raise RuntimeError("interrupted")

        gui = SimpleNamespace(hold=hold, click=click)
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            exec(GUEST["action"]("with shift click 20 30"), {"g": gui})
        self.assertEqual(log, [["shift"], (20, 30), "released"])
        for cmd in ["with alt grade", "with bad click 20 30", "with shift drag 0 0 1920 10"]:
            with self.assertRaises(ValueError):
                GUEST["action"](cmd)

    def test_scroll_preserves_direction_and_distance(self):
        for delta in [1, -7, 13]:
            self.assertIn(f"g.scroll({delta})", GUEST["action"](f"wheel 20 30 0 {delta}"))
        for invalid in ("wheel 0 1080 0 1", "wheel 0 0 0 -21"):
            with self.assertRaises(ValueError):
                GUEST["action"](invalid)

    def test_guest_commands(self):
        for keys, expected in [
            (["cmd", "o"], "ctrl+o"),
            (["option", "f"], "alt+f"),
            (["option", "control", "o"], "ctrl+alt+o"),
            (["shift", "cmd", "s"], "ctrl+shift+s"),
            (["return"], "enter"),
            (["delete"], "backspace"),
            (["forwarddelete"], "delete"),
            (["escape"], "esc"),
            (["s"], "key s"),
        ]:
            with self.subTest(keys=keys):
                cmd = guest_keyboard(press(*keys), GUEST["GUEST_KEYS"])
                self.assertEqual(expected, cmd)
                self.assertIn("g.", GUEST["action"](cmd))
        self.assertIn("g.press", GUEST["action"]("key s"))
        for keys in [["cmd", "option", "t"], ["grade"], ["o", "s"], ["control", "alt", "t"]]:
            self.assertIsNone(guest_keyboard(press(*keys), GUEST["GUEST_KEYS"]))
        with self.assertRaises(ValueError):
            GUEST["action"]("key s; exit()")

    def test_short_input_does_not_paste_the_clipboard(self):
        value = """A crop '"; (42) /tmp/a-b.txt"""
        events = [SimpleNamespace(kind="unicode", text=t) for t in [value[:8], value[8:]]]
        cmd = guest_keyboard(events, GUEST["GUEST_KEYS"])
        writes = []
        gui = SimpleNamespace(write=lambda text, interval: writes.append(text))
        exec(GUEST["action"](cmd), {"g": gui})
        self.assertEqual(writes, [value])
        for invalid in ("write a\nb", "write " + "x" * 257):
            with self.assertRaises(ValueError):
                GUEST["action"](invalid)

    @unittest.skipUnless(importlib.util.find_spec("freefall"), "requires the Mac worker")
    async def test_executor_to_guest_through_real_browser(self):
        from freefall.brain import Brain
        from freefall.clock import ActionTiming
        from freefall.commands import Command, parse_line
        from freefall.decide.local import LocalDecider
        from playwright.async_api import async_playwright

        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["bash", SCRIPTS / "osworld-build.sh", tmp], check=True)
            free = runpy.run_path(str(Path(tmp) / "ubuntu_executor.py"))["free"]

        panel = runpy.run_path(str(SCRIPTS / "osworld-client.py"))["panel"]
        sent = []
        text = "two words 中文 " * 30

        async def relay(result, keys):
            return await relay_input(page, result, GUEST["GUEST_KEYS"], keys)

        async def actions(brain, request):
            self.assertEqual(brain.decider.name, "openai:gpt-6-luna")

            async def execute(verb, **args):
                return await brain.executor.execute(Command(verb, args, ""), brain.ring.newest())

            brain.gate.decider = LocalDecider()
            brain.task = request
            for index, key in enumerate(("f2", "ctrl+right", "volumeup", "left")):
                raw = "press " + key
                await brain._dispatch(
                    parse_line(raw), ActionTiming(1, index, raw), brain.ring.newest()
                )
            self.assertEqual(sent, ["f2", "ctrl+right", "left"])
            self.assertTrue(any("Unsupported Ubuntu" in entry for entry in brain.feedback))
            self.assertFalse(brain.killswitch.stopped)
            sent.clear()
            down = await execute("hold", key="shift")
            self.assertFalse(down.error)
            self.assertEqual(brain.executor.held.keys, ["shift"])
            up = await execute("release", key="shift")
            self.assertFalse(up.error)
            self.assertFalse(brain.executor.held.keys)
            await execute("press", keys=["cmd", "l"])
            await execute("type", text=text)
            await execute("press", keys=["return"])
            self.assertEqual(sent, ["ctrl+l", "text " + text, "enter"])
            rejected = await execute("press", keys=["control", "alt", "t"])
            self.assertTrue(rejected.error)
            self.assertFalse(rejected.injected)
            await page.locator("input").focus()
            await execute("type", text="local")
            self.assertEqual(await page.locator("input").input_value(), "local")
            self.assertEqual(len(sent), 3)
            await page.locator("#send").click()
            await page.evaluate("window.queue")
            self.assertEqual(sent[3:], ["text local"])
            await page.evaluate("img.style.height='500px'")
            for dy in [40, -400]:
                await execute("scroll", x=330, y=230, dx=0, dy=dy)
            self.assertTrue(sent[-1].startswith("wheel "))
            self.assertEqual(int(sent[-2].split()[-1]), -1)
            self.assertGreater(int(sent[-1].split()[-1]), 1)
            brain._stop_on_refused(parse_line("press f2"), "press denied")
            self.assertTrue(brain.killswitch.stopped)
            await page.evaluate("window.done=true")
            return SimpleNamespace(status="done")

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome")
            try:
                page = await browser.new_page(viewport={"width": 1100, "height": 800})
                await page.expose_function("remote", lambda cmd: sent.append(cmd) or True)
                await page.set_content(panel(True))
                with (
                    patch.object(Brain, "run", actions),
                    patch.dict(os.environ, OPENAI_API_KEY="test"),
                ):
                    self.assertEqual(
                        await free(page, "test", relay=relay, confirm=AsyncMock(return_value=True)),
                        "finish",
                    )
            finally:
                await browser.close()


class FixtureTests(unittest.TestCase):
    def test_resume_interrupted_install_but_not_bad_packages(self):
        from unittest.mock import Mock

        install = GUEST["install_flatpak"]
        command = ["flatpak", "install", "app"]
        execute = Mock(side_effect=[Exception("Connection reset by peer"), None])
        with patch("time.sleep"), patch("time.monotonic", side_effect=[0, 1, 3100]):
            install(execute, command)
        self.assertEqual(execute.call_count, 2)
        execute.assert_called_with(command, check=True, timeout=1100)
        invalid = Mock(side_effect=Exception("Invalid signature"))
        with self.assertRaisesRegex(Exception, "Invalid signature"):
            install(invalid, command)
        invalid.assert_called_once()
