"""Live desktop observations and private recordings for OSWorld."""

import asyncio
import base64
import hashlib
import json
import time
from contextlib import asynccontextmanager


class DesktopFeed:
    """Keep control replies ordered and retain only the freshest video frame."""

    def __init__(self):
        self.replies = asyncio.Queue()
        self.updated = asyncio.Event()
        self.latest = None

    async def pump(self, reader):
        try:
            while line := await reader.readline():
                packet = json.loads(line)
                if "live" in packet:
                    self.latest = packet["live"]
                    self.updated.set()
                else:
                    await self.replies.put(packet)
        finally:
            await self.replies.put(None)

    async def paint(self, page, encoder, times):
        while True:
            await asyncio.wait_for(self.updated.wait(), 5)
            self.updated.clear()
            frame = self.latest
            async with asyncio.timeout(5):
                await page.evaluate(
                    """async jpeg=>{
                const next=new Image();
                next.src="data:image/jpeg;base64,"+jpeg;
                await next.decode();
                if(next.naturalWidth!==1920 || next.naturalHeight!==1080)
                    throw Error("Unexpected desktop size");
                img.src=next.src
            }""",
                    frame,
                )
                encoder.write(base64.b64decode(frame, validate=True))
                await encoder.drain()
            times.append(time.monotonic())

    @asynccontextmanager
    async def capture(self, page, path, ffmpeg, recordings):
        proc = await asyncio.create_subprocess_exec(
            ffmpeg,
            "-nostdin",
            "-loglevel",
            "error",
            "-use_wallclock_as_timestamps",
            "1",
            "-f",
            "mjpeg",
            "-framerate",
            "30",
            "-i",
            "pipe:0",
            "-fps_mode",
            "vfr",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-threads",
            "3",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-n",
            str(path),
            stdin=asyncio.subprocess.PIPE,
            env={},
        )
        times = []
        self.updated.clear()
        try:
            async with asyncio.TaskGroup() as tasks:
                task = tasks.create_task(self.paint(page, proc.stdin, times))
                async with asyncio.timeout(12):
                    while len(times) < 2:
                        await asyncio.sleep(0.02)
                start = time.monotonic()
                yield
                end = time.monotonic()
                task.cancel()
        finally:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 30)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        gap = max(b - a for a, b in zip(times, times[1:] + [end], strict=True))
        if proc.returncode or gap > 5 or not path.stat().st_size:
            raise RuntimeError("Interrupted OSWorld recording")
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        recordings.append(
            dict(
                file=path.name,
                frames=len(times),
                seconds=end - start,
                offset=start - times[0],
                max_gap=gap,
                sha256=digest,
            )
        )


def verify_recordings(trace, result):
    files = result.get("recordings")
    phases = trace / "phases.json"
    expected = json.loads(phases.read_bytes()) if phases.exists() else [result]
    if not files or len(files) != len(expected):
        raise ValueError("Missing live recording")
    if result.get("product") == "freefall":
        counts = result.get("observations", [])
        if len(counts) != len(expected) or any(
            not 0 < item["kept"] <= item["grabs"] for item in counts
        ):
            raise ValueError("Missing Freefall observations")
    for i, (clip, phase) in enumerate(zip(files, expected, strict=True)):
        path = trace / f"desktop-{i}.mp4"
        if (
            clip["file"] != path.name
            or path.is_symlink()
            or not path.is_file()
            or not path.stat().st_size
            or clip["frames"] < 2
            or not 0 <= clip["max_gap"] <= 5
            or not 0 <= clip["offset"] <= 12
            or not phase["seconds"] - 0.002 <= clip["seconds"] <= phase["seconds"] + 46
        ):
            raise ValueError("Invalid recording or timing")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != clip["sha256"]:
                raise ValueError("Recording hash mismatch")


@asynccontextmanager
async def freefall_display(stats):
    """Supply the pinned Freefall capturer with the isolated browser display."""
    import io

    from freefall.capture.capturer import Capturer
    from freefall.types import DisplayGeometry
    from PIL import Image

    class Browser:
        name = "osworld"

        def grab(self, display, max_edge):
            return self.image

    backend = Browser()
    lock = asyncio.Lock()
    worker = None

    async def sample():
        async with lock:
            # The observer sees the same viewport and controls as its executor.
            raw = await page.screenshot(type="png", timeout=4000)
            with Image.open(io.BytesIO(raw)) as image:
                if image.size != (1100, 800):
                    raise ValueError("Unexpected Freefall viewport")
                backend.image = image
                capturer.capture_once()

    async def continuous():
        while True:
            await asyncio.sleep(1 / capturer.fps)
            await sample()

    async def observe(source, ring, clock):
        nonlocal worker, page, capturer
        if worker is None:
            page = source
            capturer = Capturer(backend, DisplayGeometry(1, 0, 0, 1100, 800, 1), clock, ring)
            await sample()
            worker = tasks.create_task(continuous())
        else:
            await sample()

    page = capturer = None
    async with asyncio.TaskGroup() as tasks:
        try:
            yield observe
        finally:
            if worker is not None:
                worker.cancel()
    if not worker or not capturer.stats["kept"]:
        raise RuntimeError("Missing Freefall observations")
    stats.append({key: capturer.stats[key] for key in ("grabs", "kept")})
