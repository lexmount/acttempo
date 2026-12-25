"""Run a single uninterrupted Game Bench session in a fresh Chrome profile."""

import argparse
import asyncio
import hashlib
import json
import platform
import plistlib
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import games
from .worker import code_id, device_lock, invoke


def runner_id():
    root = Path(__file__).parent
    return hashlib.sha256(
        (code_id() + digest(root / "Launcher.swift") + digest(root / "games.json")).encode()
    ).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_menu(text):
    inventory = text.split("50 games, five abilities\n")[-1].strip()
    if hashlib.sha256(inventory.encode()).hexdigest() != games.RULES:
        raise ValueError("Game Bench inventory or rules changed")


async def observe(page, frame, output, mode):
    body = frame.locator("body")
    rows = []
    for i, (name, _) in enumerate(games.GAMES, 1):
        async with asyncio.timeout(games.limit(i) + 25):
            await body.get_by_text(f"{i} / 50", exact=True).wait_for(timeout=12000)
            while True:
                if page.url != games.SOURCE or page.context.pages != [page]:
                    raise RuntimeError("Left Game Bench")
                text = (await body.inner_text(timeout=3000)).strip()
                lines = text.splitlines()
                if lines[:2] != [f"{i} / 50", name] or ("Exit practice" in lines) != (
                    mode != "test"
                ):
                    raise ValueError("Unexpected game transition")
                if lines[-2] in ("Passed", "Time up", "Gave up"):
                    rows.append(dict(id=i, name=name, result=text))
                    (output / f"{i:02}.txt").write_text(text, encoding="utf-8")
                    break
                await asyncio.sleep(0.12)
        if mode != "test":
            break
    return rows


async def run(output, mode, launcher=None, build=None):
    from playwright.async_api import async_playwright

    from .worker import require_vm

    output = Path(output)
    check = mode == "check"
    if not check:
        require_vm()

    def command(action):
        return subprocess.check_output([launcher, action], timeout=20, text=True).strip()

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=check)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            locale="en-US",
            accept_downloads=False,
            service_workers="block",
            record_video_dir=output,
        )
        page = await context.new_page()
        try:
            await page.goto(games.SOURCE, wait_until="domcontentloaded")
            iframe = page.locator("iframe.fs-frame")
            src = urlsplit(await iframe.get_attribute("src") or "")
            if src.netloc or src.scheme or src.path != "/artifact-site/api/preview/ALJn_HAWlm4P" or parse_qs(src.query).get(
                "v"
            ) != [games.REVISION]:
                raise ValueError("Unexpected Game Bench revision")
            frame = iframe.content_frame
            start = frame.get_by_text("Start test", exact=True)
            await start.wait_for(timeout=60000)
            validate_menu(await frame.locator("body").inner_text())
            seed = frame.locator('input[type="number"]')
            await seed.fill("1")
            if await seed.input_value() != "1":
                raise ValueError("Seed not set")
            if not check and (command("version") != build or command("check") != "ready"):
                raise RuntimeError("Skydive is not ready")
            # All games are bundled. Keep leaderboard submission and navigation offline.
            await context.set_offline(True)
            await page.bring_to_front()
            if page.url != games.SOURCE or page.context.pages != [page]:
                raise RuntimeError("Unexpected Chrome tab")
            if mode == "test":
                await start.click()
            else:
                await frame.get_by_text(games.GAMES[0][0], exact=True).last.click()
            await frame.get_by_text("1 / 50", exact=True).wait_for(timeout=10000)
            if check:
                # Exercise the visible practice controls without producing a score.
                await frame.get_by_text("Exit practice", exact=True).wait_for()
                await asyncio.sleep(3.5)
                await frame.get_by_text("Give up", exact=True).click(timeout=5000)
                await frame.get_by_text("Click again to give up", exact=True).click(timeout=3000)
            elif page.url != games.SOURCE or not await page.evaluate("document.hasFocus()"):
                raise RuntimeError("Game Bench lost focus")
            elif command("games") != "submitted":
                raise RuntimeError("Skydive did not acknowledge the task")
            rows = await observe(page, frame, output, mode)
        finally:
            if not check and Path("skydive.active").exists():
                command("stop")
                Path("skydive.active").unlink()
            await context.close()
            await browser.close()
        video = await page.video.path()
        if not video.stat().st_size:
            raise RuntimeError("Missing video")
        video.rename(output / "session.webm")
        return dict(
            edition=games.LIVE,
            source=games.SOURCE,
            revision=games.REVISION,
            language="en",
            seed=1,
            mode=mode,
            product="Skydive" if not check else None,
            build=build,
            runner=runner_id(),
            rules=games.RULES,
            video=digest(output / "session.webm"),
            rows=rows,
        )


def verify(output, mode, record):
    if (
        record.get("mode") != mode
        or record.get("runner") != runner_id()
        or record.get("revision") != games.REVISION
        or record.get("rules") != games.RULES
        or record.get("video") != digest(output / "session.webm")
    ):
        raise ValueError("Stale session or changed recording")
    if (
        record.get("edition") != games.LIVE
        or record.get("seed") != 1
        or record.get("source") != games.SOURCE
    ):
        raise ValueError("Wrong Game Bench profile")
    rows = record["rows"]
    if len(rows) != (50 if mode == "test" else 1):
        raise ValueError("Incomplete Game Bench session")
    for i, row in enumerate(rows, 1):
        if row["result"] != (output / f"{i:02}.txt").read_text(encoding="utf-8"):
            raise ValueError("Changed game evidence")
    if mode != "test":
        lines = rows[0]["result"].splitlines()
        if (
            "Exit practice" not in lines
            or lines[:2] != ["1 / 50", games.GAMES[0][0]]
            or lines[-2] not in ("Gave up", "Passed", "Time up")
        ):
            raise ValueError("Incomplete practice session")
        return dict(mode=mode, outcome=lines[-2], scored=False)
    graded = games.read(record)
    return dict(
        mode=mode,
        passed=sum(r["runs"]["skydive"]["passed"] for r in graded),
        games=len(rows),
        points=games.points(graded),
    )


def check_system():
    info = Path("/Applications/ChatGPT.app/Contents/Resources/Skydive.app/Contents/Info.plist")
    if not info.is_file():
        return
    app = plistlib.loads(info.read_bytes())
    required = app.get("LSMinimumSystemVersion")
    current = platform.mac_ver()[0]
    if current and required and tuple(map(int, current.split("."))) < tuple(map(int, required.split("."))):
        raise RuntimeError(
            f"Skydive {app['CFBundleVersion']} requires macOS {required} or newer, "
            f"found {current}. Use a compatible Mac or --check for the browser alone."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", type=Path, default=Path(".venv/worker/bin/python"))
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--check", action="store_true", help="Test Chrome practice controls without a product"
    )
    modes.add_argument(
        "--practice", action="store_true", help="Run Skydive on one unscored practice game"
    )
    modes.add_argument(
        "--skydive", action="store_true", help="Run all 50 games, without submitting"
    )
    args = parser.parse_args()
    mode = "check" if args.check else "practice" if args.practice else "test"
    output = args.output.resolve()
    target = output / ("games.json" if mode == "test" else "practice.json")
    receipt = output/"session.sha256"
    if target.exists():
        if not receipt.is_file() or digest(target) != receipt.read_text().strip():
            parser.error("Changed or unfinished Game Bench evidence")
        result = verify(output, mode, json.loads(target.read_bytes()))
    else:
        if output.exists():
            parser.error("Interrupted or different session. Keep it and choose a fresh directory.")
        if not args.worker.is_file():
            parser.error("Install the Game Bench worker first")
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp)
            if args.check:
                output.mkdir(parents=True)
                record = invoke(args.worker, "games", mode=mode, output=output)
            else:
                try:
                    check_system()
                except RuntimeError as exc:
                    parser.error(str(exc))
                launcher = staging / "launcher"
                with device_lock():
                    subprocess.run(
                        [
                            "/usr/bin/swiftc",
                            Path(__file__).with_name("Launcher.swift"),
                            "-o",
                            launcher,
                        ],
                        check=True,
                    )
                    try:
                        build = subprocess.check_output(
                            [launcher, "version"], text=True, timeout=10
                        ).strip()
                    except subprocess.CalledProcessError as exc:
                        if exc.returncode == 2:
                            parser.error("Start Skydive and sign in before running games")
                        raise
                    output.mkdir(parents=True)
                    record = invoke(
                        args.worker,
                        "games",
                        mode=mode,
                        output=output,
                        launcher=launcher,
                        build=build,
                    )
        result = verify(output, mode, record)
        partial = target.with_suffix(".tmp")
        partial.write_text(json.dumps(record, indent=2) + "\n")
        receipt.write_text(digest(partial)+"\n")
        partial.rename(target)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
