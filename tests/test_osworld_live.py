import asyncio
import hashlib
import importlib.util
import io
import json
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from livestage.osworld import RELEASE, pending
from livestage.osworld_compare import compare
from livestage.osworld_live import DesktopFeed, freefall_display


class LiveTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(importlib.util.find_spec("freefall"), "requires the installed worker")
    async def test_freefall_sees_changes_while_the_executor_is_idle(self):
        from freefall.capture.ring import FrameRing
        from freefall.clock import SessionClock
        from PIL import Image

        def pixels(color):
            out = io.BytesIO()
            Image.new("RGB", (1100, 800), color).save(out, format="PNG")
            return out.getvalue()

        page = Mock(screenshot=AsyncMock(return_value=pixels("white")))
        ring = FrameRing()
        stats = []
        async with freefall_display(stats) as observe:
            await observe(page, ring, SessionClock())
            before = ring.newest()
            page.screenshot.return_value = pixels("black")
            async with asyncio.timeout(3):
                while ring.newest() is before:
                    await asyncio.sleep(0.05)
            self.assertNotEqual(before.jpeg, ring.newest().jpeg)
        self.assertGreaterEqual(stats[0]["kept"], 2)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_late_action_ack_cannot_overwrite_a_live_frame(self):
        panel = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "panel"
        ]
        for live in (False, True):
            script = panel(live).split("<script>")[1].split("</script>")[0]
            result = subprocess.check_output(
                [
                    "node",
                    "-e",
                    """
                    global.window=global;
                    global.document={querySelector:()=>({decode:async()=>{}}),querySelectorAll:()=>[]};
                    global.remote=async()=>{img.src='fresh';return 'older'};
                """
                    + script
                    + """
                    act('enter');
                    queue.then(()=>console.log(img.src));
                """,
                ],
                text=True,
            )
            self.assertEqual(result.strip(), "fresh" if live else "data:image/jpeg;base64,older")

    async def test_broken_encoder_stops_the_trial_without_a_recording(self):
        feed = DesktopFeed()
        encoder = Mock(returncode=1, wait=AsyncMock())
        encoder.stdin.drain = AsyncMock(side_effect=[None, None, BrokenPipeError()])
        page = Mock(evaluate=AsyncMock())
        clips = []

        async def frames():
            while True:
                feed.latest = "YWJj"
                feed.updated.set()
                await asyncio.sleep(0.05)

        producer = asyncio.create_task(frames())
        try:
            with patch("asyncio.create_subprocess_exec", return_value=encoder):
                with self.assertRaises(ExceptionGroup) as error:
                    async with feed.capture(page, Path("unused"), "ffmpeg", clips):
                        await asyncio.sleep(1)
                        self.fail("The agent kept running after losing the encoder")
                self.assertIsInstance(error.exception.exceptions[0], BrokenPipeError)
            self.assertEqual(clips, [])
            encoder.stdin.close.assert_called_once()
        finally:
            producer.cancel()
            await asyncio.gather(producer, return_exceptions=True)

    async def test_frames_arrive_without_actions_and_cannot_become_replies(self):
        reader = asyncio.StreamReader()
        feed = DesktopFeed()
        pump = asyncio.create_task(feed.pump(reader))
        reader.feed_data(b'{"live":"one"}\n')
        await asyncio.wait_for(feed.updated.wait(), 1)
        self.assertEqual(feed.latest, "one")
        self.assertTrue(feed.replies.empty())
        reader.feed_data(b'{"id":"044"}\n{"live":"two"}\n{"live":"three"}\n{"score":0}\n')
        reader.feed_eof()
        await pump
        self.assertEqual(feed.latest, "three")
        self.assertEqual(
            [await feed.replies.get() for _ in range(3)], [{"id": "044"}, {"score": 0}, None]
        )

    def test_live_mode_requires_explicit_recordable_ids(self):
        script = Path(__file__).parents[1] / "scripts/run-osworld.sh"
        with tempfile.TemporaryDirectory() as folder:
            for ids in ([], ["020", "050"]):
                failed = subprocess.run(
                    ["bash", script, "unused", "unused", folder, "guest", *ids],
                    env={"OSWORLD_LIVE": "1"},
                    capture_output=True,
                )
                self.assertEqual(failed.returncode, 2)
                self.assertFalse(list(Path(folder).iterdir()))

    def test_resume_needs_an_intact_video_for_each_product_and_phase(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runs = root / "live-runs"
            trials = [dict(id="044", product=p, sha256="d" * 64) for p in ("skydive", "freefall")]
            plan = dict(tasks_verified=True, release=RELEASE, trials=trials)
            (root / "plan.json").write_text(json.dumps(plan))
            for trial in trials:
                product = trial["product"]
                trace = runs / product / "044" / "trial"
                trace.mkdir(parents=True)
                (trace / "initial.jpg").write_bytes(b"still")
                (trace / "steps.json").write_text("[]")
                clip = trace / "desktop-0.mp4"
                clip.write_bytes(b"recorded")
                meta = dict(
                    file=clip.name,
                    sha256=hashlib.sha256(clip.read_bytes()).hexdigest(),
                    offset=0.1,
                    seconds=9,
                    frames=90,
                    max_gap=0.2,
                )
                record = dict(
                    trial,
                    release=RELEASE,
                    trace=trace.name,
                    status="finish",
                    seconds=9,
                    actions=0,
                    score=0,
                    model="1002638",
                    recordings=[meta],
                )
                if product == "freefall":
                    record.update(
                        model="gpt-6-luna", max_tokens=16384, observations=[dict(grabs=36, kept=5)]
                    )
                for parent in (trace, trace.parent):
                    (parent / "result.json").write_text(json.dumps(record))
                self.assertEqual(pending(plan, runs, product, ["044"]), [])
                self.assertEqual(pending(plan, root / "runs", product, ["044"]), ["044"])
            report, pairs = compare(root, ["044"])
            self.assertEqual(report["mean"], dict(skydive=0, freefall=0))
            self.assertEqual(len(pairs[0]["clips"]), 2)
            self.assertEqual(report["rows"][0]["freefall"]["kept"], 5)
            (trace / "phases.json").write_text('[{"seconds":9},{"seconds":4}]')
            with self.assertRaisesRegex(ValueError, "Missing live recording"):
                compare(root, ["044"])
            (trace / "phases.json").unlink()
            clip.write_bytes(b"altered")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                compare(root, ["044"])
            clip.unlink()
            with self.assertRaisesRegex(ValueError, "Invalid recording"):
                compare(root, ["044"])


class DecisionTransportTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(importlib.util.find_spec("httpx"), "requires worker HTTP client")
    async def test_retry_only_transient_decision_failures(self):
        import httpx
        from livestage.osworld_live import osworld_decider

        class Provider:
            async def decide(self, *args, **kwargs):
                return await request(*args, **kwargs)

        telemetry = Mock()
        client = osworld_decider(Provider, telemetry)()
        request = AsyncMock(side_effect=[httpx.ReadError("private"), "ok"])
        self.assertEqual(await client.decide(["step_done"]), "ok")
        self.assertEqual(request.await_count, 2)
        self.assertNotIn("private", str(telemetry.mock_calls))
        for error in (asyncio.CancelledError(), ValueError(), httpx.HTTPStatusError(
            "denied", request=Mock(), response=Mock(status_code=403)
        )):
            request = AsyncMock(side_effect=error)
            with self.assertRaises(type(error)):
                await client.decide(["risk"])
            self.assertEqual(request.await_count, 1)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "requires worker image decoder")
    async def test_wait_for_visible_desktop_before_handoff(self):
        import base64
        from PIL import Image, ImageDraw

        def frame(ready):
            im = Image.new("RGB", (1920, 1080), "#222222")
            draw = ImageDraw.Draw(im)
            draw.rectangle((12, 12, 18, 18), fill="white")
            if ready:
                draw.rectangle((120, 150, 960, 800), fill="white")
            buf = io.BytesIO()
            im.save(buf, "JPEG")
            return base64.b64encode(buf.getvalue()).decode()

        feed = DesktopFeed()
        blank, desktop = frame(False), frame(True)
        pending = asyncio.create_task(feed.visible_start(blank))
        await asyncio.sleep(0)
        self.assertFalse(pending.done())
        feed.latest = desktop
        feed.updated.set()
        self.assertEqual(await asyncio.wait_for(pending, 1), desktop)
        self.assertEqual(await feed.visible_start(desktop), desktop)

    @unittest.skipUnless(importlib.util.find_spec("httpx"), "requires worker HTTP client")
    async def test_stalled_read_reconnects_without_extending_brain_deadline(self):
        from livestage.osworld_live import osworld_decider

        class Provider:
            calls = 0

            async def decide(self):
                self.calls += 1
                if self.calls == 1:
                    await asyncio.Event().wait()
                return "ok"

        telemetry = Mock()
        client = osworld_decider(Provider, telemetry, first_timeout=0.01)()
        async with asyncio.timeout(0.5):
            self.assertEqual(await client.decide(), "ok")
        self.assertEqual(client.calls, 2)
        self.assertEqual(telemetry.event.call_args.kwargs["reason"], "TimeoutError")
        self.assertTrue(telemetry.event.call_args.kwargs["retry"])
        client.calls = 0
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0.001):
                await client.decide()
        self.assertEqual(client.calls, 1)
