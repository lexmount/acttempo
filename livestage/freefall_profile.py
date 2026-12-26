"""Versioned Freefall worker. Keep historical replays on their original dependencies."""

import asyncio
import io
import json
import os
import time
from contextlib import asynccontextmanager
from importlib.metadata import distribution

REV = "88520b21c6afdb85ad616d3486ca6cf988a40eeb"
LUNA = "gpt-6-luna"
DUPLEX = "gemini-duplex:gemini-live-duplex-1"
LIVE = "gemini-live:gemini-live-1"
STT = "openai:gpt-4o-mini-transcribe"


def settings():
    from freefall.config import Config

    dist = distribution("freefall")
    src = json.loads(dist.read_text("direct_url.json") or "{}")
    url = f"https://github.com/walidboulanouar/freefall/archive/{REV}.zip"
    if dist.version != "0.3.1" or src.get("url") != url:
        raise ValueError("Install the pinned freefall-031.txt worker")
    cfg = Config(provider=f"openai:{LUNA}")
    if cfg.decider != cfg.provider or cfg.stt != STT or cfg.live_provider != LIVE:
        raise ValueError("Freefall defaults changed")
    if (
        cfg.fps,
        cfg.max_edge,
        cfg.jpeg_quality,
        cfg.heartbeat_s,
        cfg.frames_per_turn,
        cfg.max_tokens,
        cfg.confirmations,
        cfg.risk_fast_path,
        cfg.risk_threshold,
    ) != (4, 1280, 70, 2, 1, 600, True, True, 0.6):
        raise ValueError("Freefall capture, budget or safety defaults changed")
    return cfg


def terminal_outcome(error):
    """Keep completed provider stops distinct from connection and billing failures."""
    if error == "the planner returned no text":
        return "empty_response"
    if "response.incomplete" in error:
        if "max_output_tokens" in error:
            return "output_limit"
        if "max_messages" in error:
            return "message_limit"
    if "Invalid prompt: your prompt was flagged as potentially violating our usage policy" in error:
        return "policy_refusal"
    raise RuntimeError("Freefall planner request failed")


def decisions():
    from freefall.decide.openai_decisions import OpenAIDecisions

    return OpenAIDecisions(api_key=os.environ["OPENAI_API_KEY"])


class _Surface:
    name = "isolated"

    def grab(self, display, max_edge):
        return self.image


class Screens:
    """Apply Freefall's capture policy to a confined, asynchronous image source."""

    def __init__(self, grab, ring, clock, cfg):
        self.grab, self.ring, self.clock, self.cfg = grab, ring, clock, cfg
        self.lock = asyncio.Lock()
        self.stats = dict(grabs=0, kept=0, changes=0, max_gap_ms=0)
        self.last = self.capturer = None

    async def sample(self):
        from freefall.capture.capturer import Capturer
        from freefall.capture.gate import ChangeGate
        from freefall.types import DisplayGeometry
        from PIL import Image

        async with self.lock:
            t = self.clock.now()
            raw = await self.grab()
            with Image.open(io.BytesIO(raw)) as image:
                if max(image.size) > self.cfg.max_edge:
                    raise ValueError("Source exceeds the configured coordinate space")
                if self.capturer is None:
                    self.size = image.size
                    self.capturer = Capturer(
                        _Surface(),
                        DisplayGeometry(1, 0, 0, *image.size, 1),
                        self.clock,
                        self.ring,
                        fps=self.cfg.fps,
                        max_edge=self.cfg.max_edge,
                        jpeg_quality=self.cfg.jpeg_quality,
                        gate=ChangeGate(self.cfg.change_threshold, self.cfg.heartbeat_s),
                    )
                if image.size != self.size:
                    raise ValueError("Capture geometry changed")
                self.capturer.backend.image = image
                frame = self.capturer.capture_once()
            if self.last is not None:
                self.stats["max_gap_ms"] = max(
                    self.stats["max_gap_ms"], round(1000 * (t - self.last))
                )
            self.last = t
            self.stats["grabs"] += 1
            if frame:
                self.stats["kept"] += 1
                self.stats["changes"] += int(frame.changed)

    async def pump(self):
        while True:
            await asyncio.sleep(max(0, 1 / self.cfg.fps - (self.clock.now() - self.last)))
            await self.sample()

    @asynccontextmanager
    async def running(self):
        await self.sample()
        async with asyncio.TaskGroup() as group:
            loop = group.create_task(self.pump())
            try:
                yield self
            finally:
                loop.cancel()


async def transcription(wav):
    from freefall.audio.sources import read_wav
    from freefall.audio.stt import make_stt

    cfg = settings()
    pcm, rate = read_wav(wav)
    start = time.monotonic()
    text = await make_stt(cfg.stt, cfg).transcribe(pcm, rate)
    return text, round(1000 * (time.monotonic() - start))


async def listen(path, playback, route):
    """Feed native 24 kHz mic blocks to LiveAgent with no desktop permissions."""
    import hashlib

    from freefall.live import LiveAgent, LiveEvent, Resolver, make_backend
    from freefall.server.session import Session

    from .action_live import read_speech

    if route not in (DUPLEX, LIVE):
        raise ValueError("Unknown Freefall Live route")
    responses, stream = [], []
    cfg = settings()
    cfg.live_provider = route

    class AudioOnly(Session):
        async def emit(self, *args, **kw):
            if kw.get("interrupted"):
                responses.append([time.monotonic() - start, "interrupted"])
                playback(LiveEvent("interrupted"))

        async def emit_media(self, channel, data):
            if channel == 3:
                stream.append([time.monotonic() - start, len(data) // 2])
                playback(LiveEvent("audio_out", audio=data))

        async def start(self, *args, **kwargs):
            raise RuntimeError("No desktop in the audio test")

        async def live_act(self, lines):
            return ["denied: no desktop"]

        async def query(self):
            return []

    s = AudioOnly(cfg)
    pcm = read_speech(path).tobytes()
    agent = LiveAgent(
        s,
        make_backend(route, cfg, silence_ms=cfg.live_silence_ms),
        Resolver(s.query, None, s.ring.newest),
        decisions(),
        speak=True,
    )
    s.live = agent
    start = time.monotonic()
    try:
        await agent.start()
        start = time.monotonic()
        wire = pcm + bytes(3 * 48000)
        lag = []
        for i in range(0, len(wire), 1920):
            due = start + i / 48000
            await asyncio.sleep(max(0, due - time.monotonic()))
            lag.append(time.monotonic() - due)
            if (
                agent.audio_q.full()
                or agent.closed
                or agent.metrics.errors
                or any(t.done() for t in agent.loops)
            ):
                raise RuntimeError("Incomplete LiveAgent stream")
            agent.feed_audio(wire[i : i + 1920])
        await asyncio.sleep(len(wire) / 48000 - (time.monotonic() - start))
        if agent.metrics.errors or agent.closed or not agent.audio_q.empty():
            raise RuntimeError("Incomplete LiveAgent stream")
        return dict(
            started=start,
            seconds=len(pcm) / 48000,
            maxLag=max(lag),
            stream=stream,
            sha=hashlib.sha256(path.read_bytes()).hexdigest(),
            responses=responses,
            backend=agent.backend.name,
            revision=REV,
        )
    finally:
        await agent.close()


@asynccontextmanager
async def ubuntu_display(stats):
    """Keep a single capture clock for the lifetime of one isolated Ubuntu panel."""
    from contextlib import AsyncExitStack

    async with AsyncExitStack() as stack:
        screens = None

        async def observe(page, ring, clock):
            nonlocal screens
            if screens is not None:
                if screens.ring is not ring:
                    raise RuntimeError("Ubuntu session changed")
                return await screens.sample()

            async def grab():
                if (
                    page.url != "about:blank"
                    or page.context.pages != [page]
                    or page.viewport_size != {"width": 1100, "height": 800}
                ):
                    raise RuntimeError("Unexpected Freefall viewport")
                return await page.screenshot(type="png", timeout=4000)

            screens = Screens(grab, ring, clock, settings())
            await stack.enter_async_context(screens.running())

        yield observe
    if not screens or not screens.stats["kept"]:
        raise RuntimeError("Missing Freefall observations")
    stats.append(screens.stats)
