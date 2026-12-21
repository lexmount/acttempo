"""Run MiniWoB++ in Chrome with Freefall Responses or native Skydive."""

import argparse
import json
import os
import subprocess
import tempfile
from contextlib import nullcontext
from pathlib import Path

from .miniwob import same_page

PIN = "63ef788082fc5f51bd8f134ff8135831f6621457"


def audio_device():
    import sounddevice as sd

    devices = [i for i, d in enumerate(sd.query_devices()) if d["name"] == "BlackHole 2ch"]
    if devices != [sd.default.device[0]] or sd.default.device[1] in devices:
        raise ValueError("Use BlackHole 2ch as input only")
    return devices[0]


def speech(path):
    import numpy as np
    import sounddevice as sd
    import soundfile as sf
    from freefall.audio.sources import resample

    def read(p):
        data, rate = sf.read(p, dtype="int16")
        if data.ndim != 1:
            raise ValueError("Expected mono speech")
        return np.frombuffer(resample(data.tobytes(), rate, 48000), dtype="<i2")

    audio = np.concatenate([read(path.parent / "scope.wav"), read(path)])
    with sd.OutputStream(
        device=audio_device(), samplerate=48000, channels=2, dtype="int16"
    ) as stream:
        if stream.write(np.column_stack([audio, audio])):
            raise RuntimeError("Input underflow")


async def sky_trial(page, path, reference, launcher, arm, wav, *, capture=None):
    import asyncio
    import time

    def command(action):
        return subprocess.check_output([launcher, action], text=True, timeout=18).strip()

    if arm == "audio":
        audio_device()
    if command("check") != "ready":
        raise RuntimeError("Skydive is paused")
    await page.bring_to_front()
    if not same_page(path.as_uri(), page.url) or not await page.evaluate("document.hasFocus()"):
        raise RuntimeError("Test page not focused")
    start = time.monotonic()
    marker = Path.cwd() / "skydive.active"
    try:
        if command("listen" if arm == "audio" else "start") != (
            "listening" if arm == "audio" else "submitted"
        ):
            raise RuntimeError("No acknowledgement")
        if arm == "audio":
            await asyncio.sleep(0.65)
            if capture:
                capture.prompt(wav)
            await asyncio.to_thread(speech, wav)
        async with asyncio.timeout(75):
            while True:
                if not same_page(path.as_uri(), page.url) or page.context.pages != [page]:
                    raise RuntimeError("Left test page")
                done, reward = await page.evaluate("[WOB_DONE_GLOBAL,WOB_RAW_REWARD_GLOBAL]")
                if done:
                    return dict(
                        id=path.stem,
                        arm=arm,
                        reference=reference,
                        done=True,
                        raw=reward,
                        elapsed_ms=round((time.monotonic() - start) * 1000),
                    )
                await asyncio.sleep(0.15)
    finally:
        if marker.exists():
            command("stop")
            marker.unlink()


async def trial(path, arm, wav, model, launcher=None, *, capture=None):
    if launcher:
        from .worker import require_vm

        require_vm()

    from freefall.providers.openai_responses import OpenAIResponses
    from playwright.async_api import async_playwright

    from .browser_trial import run

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=launcher is None,
            env={"PATH": os.defpath, "HOME": os.environ["HOME"]},
        )
        page = await browser.new_page(
            **(capture.options() if capture else {}),
            viewport=dict(width=900, height=600),
            accept_downloads=False,
            service_workers="block",
        )
        await page.context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(path.parent.parent.as_uri() + "/")
                else route.abort()
            ),
        )
        await page.context.route_web_socket("**/*", lambda ws: ws.close())
        await page.goto(path.as_uri(), timeout=12000)
        await page.wait_for_function(
            "window.WOB_TASK_READY && window.core && core.cover_div", timeout=5000
        )
        await page.evaluate(
            "Math.seedrandom(1);core.EPISODE_MAX_TIME=65000;core.startEpisodeReal();document.body.style.zoom='2'"
        )
        reference = (
            await page.locator("#query").inner_text(timeout=3000)
            or "Complete the task shown on screen."
        )
        if launcher:
            if capture:
                await capture.observe(page)
            try:
                return await sky_trial(page, path, reference, launcher, arm, wav, capture=capture)
            finally:
                if capture:
                    await page.context.close()
        if capture:
            await capture.observe(page)
            capture.prompt(wav)
        else:
            await page.context.close()
        task = reference
        if arm == "audio":
            from freefall.audio.local_speech import LocalTranscription
            from freefall.audio.sources import read_wav

            pcm, rate = read_wav(wav)
            task = await LocalTranscription("whisper:small").transcribe(pcm, rate)
            if not task.strip():
                raise ValueError("Empty transcription")
        provider = OpenAIResponses(model, api_key=os.environ["OPENAI_API_KEY"])
        row = await run(
            browser,
            path,
            dict(reference=reference, task=task),
            True,
            live=provider,
            page=page if capture else None,
        )
        return dict(id=path.stem, arm=arm, reference=reference, task=task, model=model, **row)


def main():
    from harness.record_io import canonical_json_sha256, file_sha256

    from .batch import replay
    from .worker import device_lock, invoke

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    method = parser.add_mutually_exclusive_group(required=True)
    method.add_argument("--model")
    method.add_argument(
        "--skydive", action="store_true", help="Use a dedicated, disposable macOS test desktop"
    )

    parser.add_argument("--task")
    parser.add_argument(
        "--prior-revision",
        action="append",
        default=[],
        help="Also verify and reuse a reviewed earlier adapter digest",
    )
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--audio", type=Path)
    args = parser.parse_args()
    if not args.worker:
        parser.error("Specify --worker")

    def git(*cmd):
        return subprocess.check_output(["git", "-C", str(args.checkout), *cmd], text=True).strip()

    if git("rev-parse", "HEAD") != PIN or git(
        "status", "--porcelain", "--ignored", "--", "miniwob/html"
    ):
        raise ValueError("Use a clean pinned MiniWoB++ checkout")
    root = args.checkout.resolve() / "miniwob/html/miniwob"
    files = {p.stem: p for p in root.glob("*.html")}
    if len(files) != 130:
        raise ValueError("Incomplete suite")
    if args.task:
        files = {args.task: files[args.task]}
    arm = "audio" if args.audio else "typed"
    profile = dict(
        suite=PIN,
        model=args.model,
        arm=arm,
        seed=1,
        zoom=2,
        provider="skydive" if args.skydive else "freefall-responses",
    )
    paths = {key: args.audio / (key + ".wav") if args.audio else p for key, p in files.items()}

    if args.audio:
        expected = dict(
            line.split("\t")
            for line in Path(__file__).with_name("wob.tsv").read_text().splitlines()
        )
        for name, path in paths.items():
            if file_sha256(path) != expected[name]:
                raise ValueError(f"Unexpected recording for {name}")

    def execute(path):
        if args.skydive:
            return invoke(
                args.worker,
                "skydive",
                path=files[path.stem],
                launcher=launcher,
                arm=arm,
                wav=path.absolute(),
            )

        return invoke(
            args.worker,
            "browser",
            path=files[path.stem],
            arm=arm,
            wav=path.absolute(),
            model=args.model,
        )

    revision = canonical_json_sha256(
        [
            file_sha256(Path(__file__).with_name(name))
            for name in [
                "Launcher.swift",
                "browser_trial.py",
                "browser_live.py",
                "miniwob.py",
                "batch.py",
                "worker.py",
            ]
        ]
    )
    with tempfile.TemporaryDirectory() as tmp, device_lock() if args.skydive else nullcontext():
        if args.skydive:
            launcher = Path(tmp) / "launcher"
            subprocess.run(
                [
                    "/usr/bin/swiftc",
                    str(Path(__file__).with_name("Launcher.swift")),
                    "-o",
                    str(launcher),
                ],
                check=True,
            )
            profile["build"] = subprocess.check_output([launcher, "version"], text=True).strip()
            if args.audio:
                profile["scope"] = file_sha256(args.audio / "scope.wav")
                if (
                    profile["scope"]
                    != "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
                ):
                    raise ValueError("Wrong scope prompt")
        else:
            profile["freefall"] = "9f629e494186bab87a19731037c3d03981a15d91"
        folder = (args.output / "skydive" if args.skydive else args.output) / arm

        def no_retry(path):
            raise RuntimeError("Missing prior evidence")

        results = {}
        for prior in set(args.prior_revision):
            previous = {}
            for name in paths:
                dest = folder / (name + ".json")
                if dest.is_file() and json.loads(dest.read_bytes()).get("revision") == prior:
                    previous[name] = paths[name]
            if previous:
                results.update(
                    replay(previous, folder, profile, no_retry, revision=prior, workers=1)
                )
        remaining = {k: p for k, p in paths.items() if k not in results}
        if remaining:
            results.update(
                replay(remaining, folder, profile, execute, revision=revision, workers=1)
            )
    print(
        json.dumps(
            dict(
                profile=profile,
                total=len(results),
                passed=sum(r["done"] and r["raw"] == 1 for r in results.values()),
            )
        )
    )


if __name__ == "__main__":
    main()
