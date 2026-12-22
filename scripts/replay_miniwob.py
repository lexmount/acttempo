"""Replay saved MiniWoB++ plans without a live provider."""

import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

from livearena.browser_trial import run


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
