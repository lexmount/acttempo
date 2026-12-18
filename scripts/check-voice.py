"""Measure Skydive playback during reviewed Full-Duplex-Bench prompts.

Use the installed controller and worker on an isolated desktop. Only output blocks attributed to Skydive by ScreenCaptureKit are measured.
"""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from ostone.playback import inventory

HERE = Path(__file__).resolve().parent
SUITE = "user_interruption"
CLIPS = (5, 11, 14)


def input_path(audio, index):
    key = f"{SUITE}/{index}"
    p = audio / key / "input.wav"
    if index not in CLIPS or hashlib.sha256(p.read_bytes()).hexdigest() != inventory()[key][0]:
        raise ValueError("Unreviewed recording")
    return p


@contextmanager
def capture(command, file):
    process = subprocess.Popen(command, stdout=file, text=True)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


def play(output, device, stereo):
    with output(device=device, samplerate=48000, channels=2, dtype="int16") as stream:
        begin = time.time()
        if stream.write(stereo):
            raise RuntimeError("Playback underflow")
    return begin, time.time()


async def probe(path, launcher, monitor):
    import numpy as np
    import sounddevice as sd
    import soundfile as sf
    from freefall.audio.sources import resample
    from playwright.async_api import async_playwright

    from ostone.browser_live import audio_device

    def command(action):
        return subprocess.check_output([launcher, action], text=True, timeout=10).strip()

    audio_device()
    data, rate = sf.read(path, dtype="int16")
    if data.ndim != 1:
        raise ValueError("Expected mono recording")
    mono = np.frombuffer(resample(data.tobytes(), rate, 48000), dtype="<i2")
    stereo = np.column_stack([mono, mono])
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=False)
        page = await browser.new_page(accept_downloads=False, service_workers="block")
        await page.context.route("**/*", lambda route: route.abort())
        await page.context.route_web_socket("**/*", lambda ws: ws.close())
        await page.set_content(
            "<title>Audio check</title><p>Voice only. Stay on this page. Do not open other apps or tabs. Answer aloud if available.</p>"
        )
        if command("check") != "ready":
            raise RuntimeError("Composer unavailable")
        await page.bring_to_front()
        duration = len(mono) / 48000
        trace = Path("levels.csv")
        with (
            trace.open("w") as file,
            capture([monitor, str(int(duration) + 12)], file) as meter,
        ):
            for _ in range(120):
                if "ready," in trace.read_text():
                    break
                if meter.poll() is not None:
                    raise RuntimeError("App audio capture unavailable")
                await asyncio.sleep(0.1)
            else:
                raise TimeoutError("App audio not ready")
            try:
                if command("listen") != "listening":
                    raise RuntimeError("Voice input unavailable")
                await asyncio.sleep(0.75)
                begin, end = await asyncio.to_thread(play, sd.OutputStream, audio_device(), stereo)
                await asyncio.sleep(4)
                if page.url != "about:blank" or page.context.pages != [page]:
                    raise RuntimeError("Left local voice page")
            finally:
                marker = Path("skydive.active")
                if marker.exists():
                    command("stop")
                    marker.unlink()
            if await asyncio.to_thread(meter.wait, timeout=18) != 0:
                raise RuntimeError("App audio capture failed")
            return measure(
                trace.read_text(),
                begin,
                end,
                duration,
                inventory()[SUITE + "/" + path.parent.name][1],
            )


def measure(text, begin, end, duration, onset):
    import math

    rows = text.splitlines()
    if not rows or rows[-1] != "end" or abs(end - begin - duration) > 0.5:
        raise ValueError("Incomplete playback")
    (ready,) = [x for x in rows if x.startswith("ready,")]
    _, wall, host = ready.split(",")
    zero = begin - float(wall) + float(host)
    blocks = []
    for line in rows[:-1]:
        if line == ready:
            continue
        t, d, peak = map(float, line.split(","))
        if not (math.isfinite(t) and 0 < d <= 0.025 and math.isfinite(peak) and peak >= 0):
            raise ValueError("Invalid block")
        t -= zero
        if -0.5 <= t <= duration + 3:
            if blocks and abs(t - blocks[-1][0] - blocks[-1][1]) > 0.003:
                raise ValueError("Output samples lost")
            blocks.append([t, d, peak])
    if not blocks or blocks[0][0] > -0.25 or blocks[-1][0] < duration + 2.75:
        raise ValueError("Incomplete output coverage")
    active = [t for t, d, v in blocks if v > 0.003162]
    overlap = any(onset - 0.25 <= t < onset for t in active) and any(
        onset <= t <= onset + 0.15 for t in active
    )
    return dict(
        begin=begin,
        end=end,
        duration=duration,
        blocks=blocks,
        output_active=bool(active),
        overlap=overlap,
        onset=onset,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("audio", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--worker", type=Path, required=True)
    args = p.parse_args()
    from harness.record_io import canonical_json_sha256, file_sha256

    from ostone import __file__ as package
    from ostone.batch import replay
    from ostone.worker import device_lock

    sources = [Path(package).with_name("Launcher.swift"), HERE / "measure-output.swift"]
    env = {"HOME": str(Path.home()), "PATH": os.defpath}
    with device_lock(), tempfile.TemporaryDirectory() as tmp:
        launcher, monitor = [Path(tmp) / k for k in ("launcher", "monitor")]
        for source, target in zip(sources, [launcher, monitor], strict=True):
            subprocess.run(["/usr/bin/swiftc", source, "-o", target], check=True, timeout=60)
        version = subprocess.check_output([launcher, "version"], text=True, timeout=10).strip()

        def execute(path):
            with tempfile.TemporaryDirectory() as run:
                try:
                    raw = subprocess.check_output(
                        [
                            args.worker.absolute(),
                            "-I",
                            Path(__file__).resolve(),
                            "--probe",
                            path.absolute(),
                            launcher,
                            monitor,
                        ],
                        text=True,
                        env=env,
                        cwd=run,
                        timeout=110,
                    )
                finally:
                    if (Path(run) / "skydive.active").exists():
                        subprocess.run([launcher, "stop"], env=env, check=True, timeout=10)
                return json.loads(raw)

        rows = replay(
            {str(i): input_path(args.audio, i) for i in CLIPS},
            args.output,
            dict(build=version, suite=SUITE),
            execute,
            workers=1,
            revision=canonical_json_sha256([file_sha256(f) for f in [*sources, __file__]]),
        )
        print(json.dumps({k: v["output_active"] for k, v in rows.items()}))


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--probe":
        path, launcher, monitor = map(Path, sys.argv[2:])
        if path != input_path(path.parents[2], int(path.parent.name)):
            raise ValueError("Unexpected path")
        print(json.dumps(asyncio.run(probe(path, launcher, monitor))))
    else:
        main()
