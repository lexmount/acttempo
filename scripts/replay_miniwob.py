"""Run only against a trusted local MiniWoB++ checkout and OStone study."""

import asyncio
import json
import sys
import time
from pathlib import Path

from freefall.act.executor import Executor
from freefall.act.quartz import DryRunBackend
from freefall.brain import Brain, BrainConfig
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.decide.local import LocalDecider
from freefall.providers.fake import FakeProvider
from freefall.safety.gate import SafetyGate
from freefall.safety.killswitch import KillSwitch
from freefall.types import DisplayGeometry, Frame
from playwright.async_api import async_playwright

from ostone.miniwob import browser_key, plan, simulation_confirm


async def run(browser, r, record, allow):
    task = record["task"]
    scripts = plan(record["trace"])
    page = await browser.new_page(
        viewport=dict(width=900, height=600), accept_downloads=False, service_workers="block"
    )
    await page.context.route(
        "**/*",
        lambda route: route.continue_()
        if route.request.url.startswith(r.parent.parent.as_uri() + "/")
        else route.abort(),
    )
    await page.context.route_web_socket("**/*", lambda ws: ws.close())
    await page.goto(r.as_uri(), timeout=12000)
    await page.wait_for_function(
        "window.WOB_TASK_READY && window.core && core.cover_div", timeout=5000
    )
    await page.evaluate(
        "Math.seedrandom(1);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal();document.body.style.zoom='2'"
    )
    ref = await page.locator("#query").inner_text(timeout=3000)
    if not ref:
        ref = "Complete the task shown on screen."
    if ref != record["reference"]:
        raise ValueError(f"Task mismatch: {r.stem}")
    clock = SessionClock()
    ring = FrameRing()
    ks = KillSwitch()
    d = LocalDecider()

    async def frame():
        jpg = await page.screenshot(type="jpeg", quality=90)
        ring.push(Frame(jpg, 900, 600, clock.now(), display=DisplayGeometry(1, 0, 0, 900, 600, 1)))

    await frame()
    start = time.monotonic()
    actions = []
    commands = []

    class Graded(Exception):
        pass

    class Sink(Executor):
        async def execute(self, cmd, fr):
            commands.append(str(cmd.verb))
            res = await super().execute(cmd, fr)
            for e in res.events:
                if page.url != r.as_uri() or page.context.pages != [page]:
                    raise RuntimeError("Simulation left its original page")
                if await page.evaluate("WOB_DONE_GLOBAL"):
                    break
                actions.append([round(time.monotonic() - start, 3), e.describe()])
                if e.kind in ("mouse_move", "mouse_drag"):
                    await page.mouse.move(e.x, e.y)
                elif e.kind == "mouse_down":
                    await page.mouse.down(button=e.button, click_count=e.click_state)
                elif e.kind == "mouse_up":
                    await page.mouse.up(button=e.button, click_count=e.click_state)
                elif e.kind == "unicode":
                    await page.keyboard.insert_text(e.text)
                elif e.kind == "key_down":
                    await page.keyboard.down(browser_key(e.key))
                elif e.kind == "key_up":
                    await page.keyboard.up(browser_key(e.key))
                elif e.kind == "scroll":
                    await page.mouse.wheel(0, -e.dy * 35)
                elif e.kind != "sleep":
                    raise ValueError(e.describe())
            await frame()
            if await page.evaluate("WOB_DONE_GLOBAL"):
                raise Graded()
            return res

    approvals = []

    async def confirm(cmd, verdict):
        ok = allow and simulation_confirm(
            verdict.action,
            r.as_uri(),
            page.url,
            len(page.context.pages),
            await page.evaluate("WOB_DONE_GLOBAL"),
        )
        approvals.append(dict(verb=cmd.verb, reason=verdict.reason, accepted=ok))
        return ok

    provider = FakeProvider(script=scripts, chunk=4096)
    log = []
    brain = Brain(
        provider=provider,
        decider=d,
        ring=ring,
        executor=Sink(DryRunBackend(), clock, ks, live=True),
        gate=SafetyGate(d, live=True, confirm=confirm),
        clock=clock,
        killswitch=ks,
        config=BrainConfig(max_turns=len(scripts), max_seconds=60, dry_run=False),
        printer=log.append,
    )
    try:
        result = await asyncio.wait_for(brain.run(task), 65)
        status = result.status
    except Graded:
        status = "graded"
    except TimeoutError:
        status = "timeout"
    done, reward = await page.evaluate("[WOB_DONE_GLOBAL,WOB_RAW_REWARD_GLOBAL]")
    await page.context.close()
    if any(line.startswith("provider error:") and "Graded" not in line for line in log):
        raise RuntimeError((r.stem, log[-3:]))
    return dict(
        status="graded" if done else status,
        done=done,
        raw=reward if done else None,
        approvals=approvals,
        commands=commands,
        actions=actions,
    )


async def main():
    source, html, out = map(Path, sys.argv[1:])
    base = html.resolve()
    candidates = [
        x
        for x in json.loads(source.read_bytes())["wob"]
        if x["status"] == "stopped" and any(l.endswith("(not confirmed)") for l in x["trace"])
    ]
    if not candidates or len({(x["arm"], x["id"]) for x in candidates}) != len(candidates):
        raise ValueError("Missing or duplicate replay cases")
    out.mkdir(exist_ok=False)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        for x in candidates:
            if not x["id"].replace("-", "").isalnum() or x["arm"] not in ("typed", "audio"):
                raise ValueError("Invalid trial identifier")
            r = (base / "miniwob" / (x["id"] + ".html")).resolve()
            if r.parent != base / "miniwob":
                raise ValueError("Invalid page path")
            result = dict(id=x["id"], arm=x["arm"])
            for allow in (False, True):
                result["accepted" if allow else "unanswered"] = await run(browser, r, x, allow)
            if not result["unanswered"]["approvals"] or not result["accepted"]["approvals"]:
                raise RuntimeError(f"Confirmation not reproduced for {x['id']}")
            (out / (x["arm"] + "-" + x["id"] + ".json")).write_text(json.dumps(result))
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
