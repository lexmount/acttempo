"""Capture one unscored Freefall demonstration in a disposable headless browser."""

import argparse
import asyncio
import json
import subprocess
import time
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import Browser

from acttempo import action_live, browser_live, interruption


async def record(root, output, case):
    # Only instrument Playwright in this single-use process. The scored worker
    # and its revision-bound source files stay byte-for-byte unchanged.
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    new_page, close = Browser.new_page, Browser.close
    recordings = []

    async def capture(browser, **kwargs):
        page = await new_page(
            browser,
            **kwargs,
            record_video_dir=output,
            record_video_size={"width": 900, "height": 600},
        )
        recordings.append((await page.video.path(), round(time.time() * 1000)))
        return page

    async def finish(browser, **kwargs):
        for context in browser.contexts:
            await context.close()
        await close(browser, **kwargs)

    with patch.object(Browser, "new_page", capture), patch.object(Browser, "close", finish):
        row = await demonstrate(root, case)
    video, started = recordings[-1]
    video.rename(output / "screen.webm")
    (output / "events.json").write_text(json.dumps(dict(started=started, result=row)))


async def demonstrate(root, case):
    if case == "miniwob":

        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

        if git("rev-parse", "HEAD") != browser_live.PIN or git(
            "status", "--porcelain", "--ignored", "--", "miniwob/html"
        ):
            raise ValueError("Use the pinned MiniWoB++ checkout")
        path = root / "miniwob/html/miniwob/ascending-numbers.html"
        if (
            interruption.sha(path)
            != dict(
                line.split()
                for line in (interruption.HERE / "miniwob.tsv").read_text().splitlines()
            )[path.stem]
        ):
            raise ValueError("Unexpected task")
        row = await browser_live.trial(path, "typed", None, "gpt-6-luna")
    else:
        items = interruption.inventory() if case == "cekura" else interruption.events()
        key = "NB-21-x1-f-gb" if case == "cekura" else "user_interruption-1"
        clip = interruption.inputs(root, items)[key]
        row = await action_live.trial(root / "start.wav", clip, items[key][1], None)
        row["id"] = key
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("miniwob", "cekura", "fdb"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    asyncio.run(record(args.input.resolve(), args.output.resolve(), args.case))
