"""Capture a fresh unscored Freefall voice buffer without host audio routing."""

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path


async def stream(b, read, wire, start):
    reader = asyncio.create_task(read())
    try:
        for i in range(0, len(wire), 1920):
            await asyncio.sleep(max(0, start + i / 48000 - time.monotonic()))
            if reader.done():
                await reader
                raise RuntimeError("early close")
            await b.send_audio(wire[i : i + 1920], 24000)
    finally:
        try:
            stopping = reader.cancel()
            await asyncio.wait({reader})
            if not (stopping and reader.cancelled()):
                await reader
                raise RuntimeError("early close")
        finally:
            await b.close()


async def run(p, out):
    import numpy as np
    import soundfile as sf
    from freefall.audio.sources import resample
    from freefall.live.agent import LIVE_PROMPT, TOOLS
    from freefall.live.openai import OpenAIRealtimeBackend

    data, rate = sf.read(p, dtype="float64")
    if data.ndim != 1:
        raise ValueError("Expected mono speech")
    pcm = resample((data * 32768).round().clip(-32768, 32767).astype("<i2").tobytes(), rate, 24000)
    b = OpenAIRealtimeBackend(api_key=os.environ["OPENAI_API_KEY"], speak=True)
    await b.connect(LIVE_PROMPT, TOOLS)
    playback = np.zeros(len(pcm) // 2 + 72000, dtype="<i2")
    log = []
    start = time.monotonic()

    async def read():
        end = 0
        async for ev in b.events():
            now = round((time.monotonic() - start) * 24000)
            if ev.kind == "audio_out":
                arr = np.frombuffer(ev.audio, dtype="<i2")
                pos = max(now, end)
                end = min(pos + len(arr), len(playback))
                if pos < end:
                    playback[pos:end] = arr[: end - pos]
            elif ev.kind == "interrupted":
                playback[now:] = 0
                end = now
            elif ev.kind == "error":
                raise RuntimeError("audio backend error")
            if ev.kind in ("audio_out", "activity", "interrupted", "turn_complete"):
                log.append([now, ev.kind, end])

    await stream(b, read, pcm + bytes(2 * 48000), start)
    sf.write(out + ".wav", playback, 24000)
    Path(out + ".json").write_text(
        json.dumps(dict(input=hashlib.sha256(p.read_bytes()).hexdigest(), events=log))
    )
    print("Captured", len(log), "events")


if __name__ == "__main__":
    if len(sys.argv) != 3 or any(
        Path(sys.argv[2] + suffix).exists() for suffix in (".wav", ".json")
    ):
        raise SystemExit("Supply an input WAV and a new output prefix")
    asyncio.run(run(Path(sys.argv[1]), sys.argv[2]))
