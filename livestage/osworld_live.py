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

    async def visible_start(self, frame):
        """Do not hand over a flat boot screen with only a cursor."""
        import io

        from PIL import Image, ImageStat

        async with asyncio.timeout(45):
            while True:
                with Image.open(io.BytesIO(base64.b64decode(frame, validate=True))) as image:
                    image.thumbnail((160, 90))
                    if max(ImageStat.Stat(image).stddev) >= 3:
                        return frame
                await self.updated.wait()
                self.updated.clear()
                frame = self.latest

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


# The panel is a JPEG, not a focusable remote desktop. Only the panel's
# own text box should receive local keystrokes (e.g. Ask user).
_KEY_NAMES = {
    "return": "enter",
    "escape": "esc",
    "delete": "backspace",
    "forwarddelete": "delete",
    "cmd": "ctrl",
    "control": "ctrl",
    "option": "alt",
    "rightcmd": "ctrl",
    "rightcontrol": "ctrl",
    "rightoption": "alt",
    "rightshift": "shift",
}


def guest_modifiers(held):
    return {_KEY_NAMES.get(k, k) for k in held} & {"ctrl", "shift", "alt"}


def guest_keyboard(events, allowed, held=()):
    if not held and events and all(e.kind == "unicode" for e in events):
        text = "".join(e.text for e in events)
        # Ctrl+V can paste a media clip into Shotcut even with no text field.
        if 0 < len(text) <= 256 and text.isascii() and text.isprintable():
            return "write " + text
        return "text " + text
    keys = [_KEY_NAMES.get(e.key, e.key) for e in events if e.kind == "key_down"]
    keys.extend(held)
    modifiers = ("ctrl", "alt", "shift")
    keys = [k for k in modifiers if k in keys] + [k for k in keys if k not in modifiers]
    chord = "+".join(keys)
    if chord in allowed:
        return chord
    if len(chord) == 1 and chord.isascii() and chord.isprintable():
        return "key " + chord
    return None


async def relay_input(page, result, allowed, held=()):
    """Return True when local Playwright event replay must be skipped."""
    if result.error:
        return True
    if result.command.verb in ("hold", "release") and result.command.args["key"] != "mouse":
        # Freefall tracks the held keys. Apply them atomically at each guest
        # action so a cancelled session cannot leave a physical key down.
        if any(e.kind == "key_down" and not guest_modifiers([e.key]) for e in result.events):
            result.error = UNMAPPED_KEY
            result.injected = False
        return not any(e.kind == "mouse_up" for e in result.events)
    if result.command.verb not in ("type", "press", "scroll"):
        return False
    if page.url != "about:blank" or page.context.pages != [page]:
        raise RuntimeError("Left guest")
    local = await page.evaluate("""() => {
        if (window.done || window.frames.length || document.title !== 'LiveStage · Ubuntu')
            throw Error('Inactive guest');
        return document.activeElement === field;
    }""")
    if result.command.verb == "scroll":
        # Freefall reports signed lines of 40 viewport pixels. Chrome on
        # the Ubuntu guest moves roughly 120 desktop pixels per wheel tick.
        event = next(e for e in result.events if e.kind == "scroll")
        sent = await page.evaluate(
            """async ([x,y,dx,dy]) => {
            const box = img.getBoundingClientRect();
            if (document.elementFromPoint(x,y) !== img) return false;
            const scale = 1920 / box.width;
            const ticks = n => Math.sign(n)*Math.min(20,Math.max(1,Math.round(Math.abs(n)*scale/3)));
            const px = Math.floor((x-box.left)*scale);
            const py = Math.floor((y-box.top)*1080/box.height);
            act(['wheel',px,py,ticks(dx),ticks(dy)].join(' '));
            await window.queue;
            return true;
        }""",
            [event.x, event.y, event.dx, event.dy],
        )
        if not sent:
            return False
        return True
    if local:
        return False
    command = guest_keyboard(result.events, allowed, held)
    if command is None:
        result.error = UNMAPPED_KEY
        result.injected = False
    else:
        await page.evaluate("cmd => { act(cmd); return window.queue }", command)
    return True


UNMAPPED_KEY = "Unsupported Ubuntu shortcut. Use the visible desktop controls."


def osworld_brain(base):
    class UbuntuBrain(base):
        def _stop_on_refused(self, cmd, why):
            # Brain has already recorded failure and given the planner feedback.
            # Only an adapter mapping miss is recoverable. Gate refusals still stop.
            if (
                cmd.verb in ("hold", "press", "type")
                and why == f"{cmd.verb} failed: {UNMAPPED_KEY}"
            ):
                return
            super()._stop_on_refused(cmd, why)

    return UbuntuBrain


def osworld_planner(provider):
    """Recover transient transport failures only before the first output."""

    class Planner(provider):
        async def stream(self, *args, **kwargs):
            from contextlib import aclosing

            import httpx

            for attempt in range(3):
                started = False
                try:
                    async with aclosing(super().stream(*args, **kwargs)) as response:
                        async for chunk in response:
                            started = True
                            yield chunk
                    return
                except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                    if started or attempt == 2:
                        raise
                    await asyncio.sleep(2**attempt)

    return Planner


def osworld_decider(provider, telemetry, *, first_timeout=4.5):
    """Retry transient read-only checks within Freefall's own decision deadline."""
    class Decisions(provider):
        async def decide(self, *args, **kwargs):
            import httpx

            for attempt in range(2):
                start = time.monotonic()
                try:
                    # Brain owns the 8 s deadline. Reserve time for a new
                    # connection if a read stalls, without extending that budget.
                    async with asyncio.timeout(first_timeout if not attempt else None):
                        return await super().decide(*args, **kwargs)
                except (Exception, asyncio.CancelledError) as exc:
                    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                    retry = not attempt and (
                        isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError))
                        or status in (502, 503, 504)
                    )
                    if telemetry is not None:
                        telemetry.event(
                            "decision_failure",
                            reason=f"http_{status}" if status else type(exc).__name__,
                            elapsed_ms=round((time.monotonic() - start) * 1000),
                            retry=retry,
                        )
                    if not retry:
                        raise
                    await asyncio.sleep(0.25)

    return Decisions
