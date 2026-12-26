"""Offline integration test using a pinned MiniWoB++ checkout and installed Chrome."""

import asyncio
import io
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.decide.local import LocalDecider
from PIL import Image
from playwright.async_api import async_playwright

from livestage.action_live import PAGE, freefall
from livestage.browser_trial import run
from livestage.freefall_profile import LIVE, Screens, settings


async def check(root):
    color = "black"

    async def grab():
        out = io.BytesIO()
        Image.new("RGB", (200, 200), color).save(out, "PNG")
        return out.getvalue()

    ring = FrameRing()
    async with Screens(grab, ring, SessionClock(), settings()).running() as screen:
        first = ring.newest()
        await asyncio.sleep(0.31)
        assert first and ring.newest() is first and screen.stats["grabs"] >= 2
        color = "white"
        await asyncio.sleep(0.31)
        assert ring.newest() is not first and screen.stats["changes"] == 2
    task = "Drag the smaller box so that it is completely inside the larger box."
    record = dict(
        task=task, reference=task, trace=["cmd 1.1 drag 86 158 182 208", "cmd 1.2 click 100 345"]
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome")
        with patch("livestage.freefall_profile.decisions", LocalDecider):
            result = await run(
                browser, root / "miniwob/html/miniwob/drag-box.html", record, True, official=True
            )
        page = await browser.new_page(viewport={"width": 900, "height": 600})
        await page.set_content(PAGE.replace(" disabled", ""))
        with (
            patch(
                "freefall.live.make_backend",
                return_value=SimpleNamespace(name=LIVE, model="gemini-live-1"),
            ),
            patch("freefall.live.ProviderGrounder"),
            patch("freefall.live.agent.LiveAgent.start", new_callable=AsyncMock),
            patch("livestage.freefall_profile.decisions", LocalDecider),
        ):
            session = (await freefall(page, route=LIVE)).s

            async def deliver(line):
                return await session.request(1, "computer.commands", 1, cmds=[{"line": line}])

            assert (await deliver("click 250 380"))["ok"]
            assert not (await deliver("press cmd+q"))["ok"]
            assert await page.evaluate("window.events.map(e=>e[1])") == ["Blue"]
        await browser.close()
        if result["raw"] != 1:
            raise RuntimeError(result)
        print("Continuous capture and MiniWoB++ drag passed")


if __name__ == "__main__":
    asyncio.run(check(Path(sys.argv[1]).resolve()))
