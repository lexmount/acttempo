"""Capture a fresh, unscored trial. Only the task viewport and product audio are recorded."""

import argparse
import asyncio
import base64
import json
import os
import runpy
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

import numpy as np
import soundfile as sf

from livearena import action_live, browser_live, cekura, interruption, playback
from livearena.worker import device_lock

HERE = Path(__file__).resolve().parent
RATE = 24000
MAC = "259bcb80-aa2b-8291-1d11-6ff4ae36f8cb"
CASES = {
    "miniwob": "ascending-numbers",
    "cekura": "NB-21-x1-f-gb",
    "fdb": "user_interruption-1",
    "acoustic": "user_interruption/1",
    "macosworld": MAC,
}
# Show trusted clicks as they happen, including headless Chrome where there is no OS pointer.
POINTER = """() => window.addEventListener('pointerdown', e => {
 if (!e.isTrusted) return;
 const dot=document.createElement('div');
 dot.style.cssText='position:fixed;width:32px;height:32px;border:4px solid #f80;box-shadow:0 0 0 2px white;border-radius:50%;pointer-events:none;z-index:2147483647;left:'+(e.clientX-20)+'px;top:'+(e.clientY-20)+'px';
 document.body.append(dot);setTimeout(()=>dot.remove(),350);
},true)"""
SCOPE = """<!doctype html><style>body{font:26px system-ui;background:#102d29;color:white;margin:56px}
canvas{display:block;margin:16px 0 36px;background:#193c37}h2{font-size:32px}</style>
<h2>Live audio</h2>Caller<canvas width=780 height=124></canvas>
Agent<canvas width=780 height=124></canvas>
<script>window.update=([t,a,b])=>{
document.querySelector('h2').textContent='Live audio   ·   '+t.toFixed(1)+' s';
document.querySelectorAll('canvas').forEach((c,i)=>{
const ctx=c.getContext('2d'), h=Math.min(60,Math.sqrt([a,b][i])*84);
ctx.putImageData(ctx.getImageData(4,0,776,124),0,0);ctx.clearRect(776,0,4,124);
ctx.fillStyle=i?'#ffc176':'#8cecc8';ctx.fillRect(776,61-h,3,2*h+2)
})}</script>"""


class Capture:
    def __init__(self, folder):
        self.folder = folder
        self.start = None
        self.tracks = np.zeros((2, RATE * 180), dtype=np.float32)
        self.end = 0
        self.origin = time.time()
        self.packets = 0

    def pos(self):
        return round((time.time() - self.origin) * RATE)

    def options(self):
        self.video_start = time.time()
        return dict(record_video_dir=self.folder, record_video_size=self.viewport)

    async def bind(self, page):
        self.video_path = await page.video.path()

    async def observe(self, page):
        await self.bind(page)
        await page.evaluate(POINTER)
        await asyncio.sleep(0.4)

    def mark(self):
        if self.start is None:
            self.start = time.time()

    def input(self, data):
        self.mark()
        self.put(0, self.pos(), np.frombuffer(data, dtype="<i2") / 32768)

    def prompt(self, path):
        if self.sky:
            self.start = time.time() + sf.info(path.parent / "scope.wav").duration
            self.put(
                0, round((self.start - self.origin) * RATE), action_live.read_speech(path) / 32768
            )
        else:
            self.input(action_live.read_speech(path))

    def put(self, channel, pos, data):
        if pos < 0 or pos + len(data) > self.tracks.shape[1]:
            raise ValueError("Capture outside recording window")
        self.tracks[channel, pos : pos + len(data)] = data

    def output(self, data):
        pos = max(self.pos(), self.end)
        self.put(1, pos, np.frombuffer(data, dtype="<i2") / 32768)
        self.end = pos + len(data) // 2
        self.packets += 1

    def flush(self):
        self.tracks[1, self.pos() : self.end] = 0
        self.end = 0

    @contextmanager
    def meter(self, program):
        with subprocess.Popen([program, "175", "--pcm"], stdout=subprocess.PIPE, text=True) as proc:
            try:
                line = next((line for line in proc.stdout if line.startswith("ready,")), None)
                if not line:
                    raise RuntimeError("No audio clock")
                _, epoch, host = line.strip().split(",")

                def receive():
                    for line in proc.stdout:
                        kind, stamp, payload = line.strip().split(",")
                        if kind != "pcm":
                            raise RuntimeError("Audio stream stopped")
                        pos = round(
                            (float(stamp) - float(host) + float(epoch) - self.origin) * RATE
                        )
                        block = np.frombuffer(base64.b64decode(payload), dtype="<f4")
                        self.put(1, pos, block[::2])
                        self.packets += 1
                        self.last = time.time()

                reader = threading.Thread(target=receive, daemon=True)
                reader.start()
                yield
                if not reader.is_alive() or not self.packets or time.time() - self.last > 1:
                    raise RuntimeError("Lost product audio")
            finally:
                proc.terminate()
                proc.wait(timeout=5)
                if "reader" in locals():
                    reader.join(timeout=3)

    def save(self, case, result):
        if self.video_path.stat().st_size == 0:
            raise RuntimeError("Empty video")
        self.video_path.rename(self.folder / "screen.webm")

        if self.start is None or self.start < self.video_start:
            raise ValueError("No recording start")
        pos = round((self.start - self.origin) * RATE)
        sf.write(self.folder / "audio.wav", self.tracks[:, pos : self.pos()].T, RATE)
        files = {
            name: interruption.sha(self.folder / name) for name in ["screen.webm", "audio.wav"]
        }
        (self.folder / "trial.json").write_text(
            json.dumps(
                dict(
                    case=case,
                    task=CASES[case],
                    product="skydive" if self.sky else "freefall",
                    started=self.start,
                    trim=self.start - self.video_start,
                    packets=self.packets,
                    files=files,
                    result=result,
                ),
                allow_nan=False,
            )
        )


async def acoustic(c, path, launcher):
    from playwright.async_api import async_playwright

    if interruption.sha(path) != playback.inventory()[CASES["acoustic"]][0]:
        raise ValueError("Invalid caller audio")
    async with async_playwright() as pw:
        c.browser = await pw.chromium.launch(channel="chrome", headless=not launcher)
        page = await c.browser.new_page(**c.options(), viewport=c.viewport, service_workers="block")
        await c.bind(page)
        await page.context.route("**/*", lambda r: r.abort())
        await page.set_content(SCOPE)

        async def monitor():
            prev = c.pos()
            while True:
                await asyncio.sleep(0.05)
                if page.url != "about:blank" or page.context.pages != [page]:
                    raise RuntimeError("Left audio monitor")
                now = c.pos()
                peaks = np.max(np.abs(c.tracks[:, prev:now]), axis=1).tolist()
                prev = now
                if c.start:
                    await page.evaluate("v=>update(v)", [time.time() - c.start, *peaks])

        def command(name):
            return subprocess.check_output([launcher, name], timeout=18, text=True).strip()

        async def voice():
            if launcher:
                import sounddevice as sd

                samples = action_live.read_speech(path)
                device = browser_live.audio_device()
                if command("check") != "ready":
                    raise RuntimeError("Composer unavailable")
                await page.bring_to_front()
                if command("listen") != "listening":
                    raise RuntimeError("Voice unavailable")
                await asyncio.sleep(0.75)

                def play():
                    data = np.repeat(samples, 2)
                    with sd.OutputStream(
                        device=device, samplerate=48000, channels=2, dtype="int16"
                    ) as stream:
                        c.input(samples)
                        if stream.write(np.column_stack([data, data])):
                            raise RuntimeError("Audio underflow")

                await asyncio.to_thread(play)
                await asyncio.sleep(4)
                return dict(seconds=len(samples) / RATE)

            def feed(ev):
                if ev.kind == "interrupted":
                    c.flush()
                else:
                    c.output(ev.audio)

            return await cekura.run(path, playback=feed, model=playback.MODEL, on_input=c.input)

        try:
            async with asyncio.TaskGroup() as group:
                watch = group.create_task(monitor())
                result = await voice()
                watch.cancel()
        finally:
            if launcher and Path("skydive.active").exists():
                command("stop")
                Path("skydive.active").unlink()
            await page.context.close()
            await c.browser.close()
        return result


async def record_desktop(c, main, ns):
    """Attach recording to the unchanged, hash-pinned macOSWorld driver in this worker."""
    from unittest.mock import patch

    from playwright.async_api import Browser

    new_page = Browser.new_page

    async def recorded_page(browser, **kwargs):
        page = await new_page(browser, **c.options(), **kwargs)
        await c.bind(page)
        load = page.set_content

        async def load_task(*args, **kwargs):
            await load(*args, **kwargs)
            await page.evaluate(POINTER)

            def ready(stamp):
                if c.start is None:
                    c.start = stamp / 1000

            await page.expose_function("recordingReady", ready)
            await page.evaluate("""() => document.querySelector("img").addEventListener("load",
                () => window.recordingReady(Date.now()), {once:true})""")

        page.set_content = load_task
        return page

    with patch.object(Browser, "new_page", recorded_page):
        await main(ns)
    if c.start is None:
        raise RuntimeError("No guest display received")


async def run(args):
    root = args.input
    case = args.case
    key = CASES[case]
    sky = args.product == "skydive"
    if sky:
        os.environ.pop("OPENAI_API_KEY", None)
    elif not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("Freefall requires OPENAI_API_KEY")
    if case == "miniwob" and not args.audio:
        raise ValueError("MiniWoB++ requires --audio")
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        allowed = {
            "HOME",
            "PATH",
            "LIVEARENA_FOREGROUND",
            "LIVEARENA_TART",
            "TART_HOME",
            "OPENAI_API_KEY",
        }
        for name in list(os.environ):
            if name not in allowed:
                del os.environ[name]
        launcher = None
        if sky:
            launcher = Path(tmp) / "launcher"
            for source, exe in [
                (HERE.parent / "livearena/Launcher.swift", launcher),
                (HERE / "measure-output.swift", "meter"),
            ]:
                subprocess.run(["swiftc", source, "-o", exe], check=True, timeout=60)
            if subprocess.check_output([launcher, "version"], text=True).strip() != "1002610":
                raise ValueError("Unexpected Skydive build")
        c = Capture(args.output)
        c.sky = sky
        c.viewport = (
            dict(width=1100, height=800) if case == "macosworld" else dict(width=900, height=600)
        )
        if case == "macosworld":
            if not args.ssh:
                raise ValueError("Provide guest SSH wrapper")
            fresh = runpy.run_path(str(HERE / "desktop/fresh.py"))["fresh"]
            with fresh(
                Path(os.environ["LIVEARENA_TART"]),
                Path(os.environ["TART_HOME"]),
                args.base,
                args.ssh,
            ) as ip:
                os.environ["LIVEARENA_GUEST_IP"] = ip
                remote = runpy.run_path(str(HERE / "desktop/remote.py"))
                ns = argparse.Namespace(
                    checkout=root,
                    suite="calculator",
                    output=args.output / "guest",
                    product=args.product,
                    case=MAC,
                    ssh=args.ssh,
                    offline=False,
                    prior_profile=[],
                )
                c.origin = time.time()
                with c.meter("./meter") if sky else nullcontext():
                    await record_desktop(c, remote["main"], ns)
                result = json.loads((ns.output / args.product / (MAC + ".json")).read_bytes())
        else:
            with (
                device_lock() if sky else nullcontext(),
                c.meter("./meter") if sky else nullcontext(),
            ):
                if case == "acoustic":
                    result = await acoustic(c, root / key / "input.wav", launcher)
                elif case == "miniwob":
                    path = root / "miniwob/html/miniwob" / f"{key}.html"
                    if subprocess.check_output(
                        ["git", "-C", root, "rev-parse", "HEAD"], text=True
                    ).strip() != browser_live.PIN or subprocess.check_output(
                        [
                            "git",
                            "-C",
                            root,
                            "status",
                            "--porcelain",
                            "--ignored",
                            "--",
                            "miniwob/html",
                        ]
                    ):
                        raise ValueError("Wrong checkout")
                    c.wav = args.audio / f"{key}.wav"
                    if (
                        interruption.sha(c.wav)
                        != dict(
                            line.split()
                            for line in (interruption.HERE / "wob.tsv").read_text().splitlines()
                        )[key]
                        or interruption.sha(args.audio / "scope.wav")
                        != "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
                    ):
                        raise ValueError("Wrong voice input")
                    result = await browser_live.trial(
                        path, "audio", c.wav, "gpt-6-luna", launcher, capture=c
                    )
                else:
                    items = interruption.inventory() if case == "cekura" else interruption.events()
                    clip = interruption.inputs(root, {key: items[key]})[key]
                    result = await action_live.trial(
                        root / "start.wav", clip, items[key][1], launcher, capture=c
                    )
        c.save(case, result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=CASES)
    p.add_argument("product", choices=("freefall", "skydive"))
    for key in ["input", "output", "--audio", "--ssh"]:
        p.add_argument(key, type=lambda v: Path(v).resolve())
    p.add_argument("--base", default="livearena-sequoia")
    asyncio.run(run(p.parse_args()))
