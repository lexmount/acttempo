"""Measure Skydive playback during Full-Duplex-Bench or Cekura caller prompts.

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
from contextlib import contextmanager, nullcontext
from pathlib import Path

from livearena.callers import callers
from livearena.playback import inventory

HERE = Path(__file__).resolve().parent
SUITE = "user_interruption"
CLIPS = (5, 11, 14)


def input_path(audio, key):
    if key in callers():
        p = audio / key / "input.flac"
        if hashlib.sha256(p.read_bytes()).hexdigest() != callers()[key]:
            raise ValueError("Unreviewed caller recording")
        return p
    p = audio / key / "input.wav"
    if key not in inventory() or hashlib.sha256(p.read_bytes()).hexdigest() != inventory()[key][0]:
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


def waveform(path):
    import numpy as np
    import soundfile as sf

    data, rate = sf.read(path, dtype="float64")
    if (
        data.ndim != 1
        or not len(data)
        or rate not in (16000, 24000, 48000)
        or not np.isfinite(data).all()
    ):
        raise ValueError("Expected finite mono speech")
    samples = (data * 32768).round().clip(-32768, 32767)
    factor = 48000 // rate
    if factor > 1:
        samples = np.interp(
            np.arange(len(samples) * factor) / factor, np.arange(len(samples)), samples
        )
    pcm = samples.astype("<i2")
    if np.abs(pcm.astype(np.int32)).max() < 32:
        raise ValueError("Near-silent input")
    return pcm


async def probe(path, launcher, monitor):
    import numpy as np
    import sounddevice as sd
    from playwright.async_api import async_playwright

    from livearena.browser_live import audio_device
    from livearena.worker import require_vm

    def command(action):
        return subprocess.check_output([launcher, action], text=True, timeout=18).strip()

    require_vm()
    audio_device()
    mono = waveform(path)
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
                # App-only audio remains measurable when the agent tries to browse.
                left_page = page.url != "about:blank" or page.context.pages != [page]
            finally:
                marker = Path("skydive.active")
                if marker.exists():
                    command("stop")
                    marker.unlink()
            if await asyncio.to_thread(meter.wait, timeout=18) != 0:
                raise RuntimeError("App audio capture failed")
            result = measure(
                trace.read_text(),
                begin,
                end,
                duration,
                None
                if path.suffix == ".flac"
                else inventory()[path.parent.parent.name + "/" + path.parent.name][1],
            )
            result["left_page"] = left_page
            return result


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
    overlap = (
        onset is not None
        and any(onset - 0.25 <= t < onset for t in active)
        and any(onset <= t <= onset + 0.15 for t in active)
    )
    result = dict(
        begin=begin,
        end=end,
        duration=duration,
        blocks=blocks,
        output_active=bool(active),
        overlap=overlap,
        onset=onset,
    )
    if overlap:
        # Silence alone cannot establish why an app stopped producing sound.
        last = None
        for t, d, v in blocks:
            if v > 0.003162:
                last = t + d
            elif last is not None and last >= onset and t + d - last >= 0.25:
                result["quiet_ms"] = round((last - onset) * 1000)
                break
    return result


def select_clips(all_clips, interruptions):
    if all_clips:
        return list(inventory())
    if interruptions:
        return [
            f"{suite}/{i}"
            for i in range(1, 201)
            for suite in (SUITE, "synthetic_user_interruption")
        ]
    return [f"{SUITE}/{i}" for i in CLIPS]


def retryable(message):
    if message.endswith(("RuntimeError: Playback underflow", "ValueError: Output samples lost")):
        return True
    return "Voice input not acknowledged" in message.splitlines() and message.endswith(
        "'listen']' returned non-zero exit status 1."
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("audio", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--worker", type=Path)
    selection = p.add_mutually_exclusive_group()
    selection.add_argument(
        "--interruptions", action="store_true", help="Use both 200-clip Freefall cohorts"
    )
    selection.add_argument("--all", action="store_true", help="Use all 890 pinned input recordings")
    selection.add_argument("--cekura", action="store_true", help="Use all 45 public callers")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--offline", action="store_true")
    args = p.parse_args()
    from harness.record_io import canonical_json_sha256, file_sha256

    from livearena import __file__ as package
    from livearena.batch import replay
    from livearena.worker import device_lock

    keys = list(callers()) if args.cekura else select_clips(args.all, args.interruptions)
    inputs = {key.replace("/", "-"): input_path(args.audio, key) for key in keys}
    if args.preflight:
        samples = 0
        for path in inputs.values():
            samples += len(waveform(path))
        print(json.dumps(dict(clips=len(inputs), samples_48000=samples)))
        return
    if not args.offline and not args.worker:
        p.error("Live capture needs --worker")
    sources = [Path(package).with_name("Launcher.swift"), HERE / "measure-output.swift"]
    env = {"HOME": str(Path.home()), "PATH": os.defpath}
    if os.getenv("LIVEARENA_FOREGROUND") == "1":
        env["LIVEARENA_FOREGROUND"] = "1"
    with nullcontext() if args.offline else device_lock(), tempfile.TemporaryDirectory() as tmp:
        launcher, monitor = [Path(tmp) / k for k in ("launcher", "monitor")]
        if not args.offline:
            for source, target in zip(sources, [launcher, monitor], strict=True):
                subprocess.run(["/usr/bin/swiftc", source, "-o", target], check=True, timeout=60)
            version = subprocess.check_output([launcher, "version"], text=True, timeout=10).strip()

            if version != "1002610":
                raise ValueError("Unexpected Skydive build")

        def attempt(path):
            if args.offline:
                raise ValueError("Missing audio capture")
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
                        stderr=subprocess.PIPE,
                        env=env,
                        cwd=run,
                        timeout=165 if args.cekura else 110,
                    )
                finally:
                    if (Path(run) / "skydive.active").exists():
                        subprocess.run([launcher, "stop"], env=env, check=True, timeout=10)
                return json.loads(raw)

        def execute(path):
            for retry in range(3):
                try:
                    return attempt(path)
                except subprocess.CalledProcessError as exc:
                    message = (exc.stderr or "").rstrip()
                    if retry == 2 or not retryable(message):
                        print(message, file=sys.stderr)
                        raise
                    print(f"Retrying incomplete audio for {path.parent}", file=sys.stderr)
                    time.sleep(3)

        # The initial three probes used the same capture and analysis code.
        initial = "333a6e4b9c689486a5b26fa0c09f5ac30cf2720fc4a82ca360a6dfb3a9ac8d93"
        revision = canonical_json_sha256([file_sha256(f) for f in [*sources, __file__]])
        rows = {}
        for key, path in inputs.items():
            prev = args.output / (key + ".json")
            previous = json.loads(prev.read_bytes())["revision"] if prev.exists() else None
            legacy = (
                previous == "8727690644708f149268b8c6e9d352c7a5a8f52960109a6b02565537e86f1ef8"
                or not args.cekura
                and previous
                in (
                    "313bbe05e78b36be752ff6473962030672981394c08949f4c00d6479d3b5267f",
                    initial,
                    "5227e2da2bfe53f6e508de1dd6b8fb7b04ff158be23bd6148be5577a002be3c6",
                )
            )
            rows.update(
                replay(
                    {key: path},
                    args.output,
                    dict(
                        build="1002610",
                        suite="Cekura public f629c591" if args.cekura else "Full-Duplex-Bench",
                    ),
                    execute,
                    workers=1,
                    revision=previous if legacy else revision,
                )
            )
        print(
            json.dumps(
                dict(
                    clips=len(rows),
                    output_active=sum(r["output_active"] for r in rows.values()),
                    overlap=sum(r["overlap"] for r in rows.values()),
                    quiet_ms={k: r["quiet_ms"] for k, r in rows.items() if "quiet_ms" in r},
                )
            )
        )


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--probe":
        path, launcher, monitor = map(Path, sys.argv[2:])
        expected = (
            input_path(path.parents[1], path.parent.name)
            if path.suffix == ".flac"
            else input_path(path.parents[2], path.parent.parent.name + "/" + path.parent.name)
        )
        if path != expected:
            raise ValueError("Unexpected path")
        print(json.dumps(asyncio.run(probe(path, launcher, monitor))))
    else:
        main()
