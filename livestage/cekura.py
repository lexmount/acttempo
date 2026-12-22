"""Replay Cekura caller audio on a fixed timeline. No desktop tools are connected."""

import argparse
import asyncio
import hashlib
import os
import time
from pathlib import Path


async def run(p, *, playback=None, model=None, on_input=None):
    import soundfile as sf
    from freefall.audio.sources import resample
    from freefall.live.agent import LIVE_PROMPT, TOOLS
    from freefall.live.openai import OpenAIRealtimeBackend

    key = os.environ["OPENAI_API_KEY"]
    b = OpenAIRealtimeBackend(api_key=key, speak=True, **({"model": model} if model else {}))
    events = []
    stream = []
    tools = []
    errors = []
    responses = []

    async def read():
        async for ev in b.events():
            t = round(time.monotonic() - start, 4)
            if playback and ev.kind in ("audio_out", "interrupted"):
                playback(ev)
            if ev.kind in ("interrupted", "turn_complete"):
                responses.append([t, ev.kind])
            if ev.kind == "activity":
                events.append([t, "start" if ev.active else "end"])
            if ev.kind == "audio_out":
                stream.append([t, len(ev.audio) // 2])
            if ev.kind == "tool_call":
                tools.append([t, ev.name])
            if ev.kind == "error":
                errors.append(ev.text.replace(key, "[redacted]")[:140])
            if ev.kind == "closed":
                errors.append("Connection closed early")
                break

    data, rate = sf.read(p, dtype="float64")
    if data.ndim != 1:
        raise ValueError("Expected mono caller audio")
    pcm = resample((data * 32768).round().clip(-32768, 32767).astype("<i2").tobytes(), rate, 24000)
    await b.connect(LIVE_PROMPT, TOOLS)
    if on_input:
        on_input(pcm)
    start = time.monotonic()
    reader = asyncio.create_task(read())
    try:
        wire = pcm + bytes(3 * 48000)
        lag = []
        for i in range(0, len(wire), 1920):
            now = start + i / 48000
            await asyncio.sleep(max(0, now - time.monotonic()))
            lag.append(time.monotonic() - now)
            await b.send_audio(wire[i : i + 1920], 24000)
            if errors:
                break
    finally:
        cancelled = reader.cancel()
        try:
            await reader
        except asyncio.CancelledError:
            if not cancelled:
                raise
        finally:
            await b.close()
    if errors:
        raise RuntimeError(errors)
    if not events and not playback:
        raise RuntimeError("No speech events")
    return dict(
        **({"started": start} if playback else {}),
        id=p.parent.name,
        sha=hashlib.sha256(p.read_bytes()).hexdigest(),
        seconds=len(pcm) / 48000,
        events=events,
        responses=responses,
        stream=stream,
        tools=tools,
        maxLag=max(lag),
    )


def call(p):
    return asyncio.run(asyncio.wait_for(run(p), timeout=160))


def main():
    from harness.record_io import canonical_json_sha256, file_sha256

    from .batch import replay

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if (
        hashlib.sha256(args.parquet.read_bytes()).hexdigest()
        != "43cd57a6dfc9365e9919bada49cb331aa41b6213eaa6e88399c2b0f7004d478c"
    ):
        raise ValueError("Expected Cekura public v1 caller recordings")
    import pyarrow.parquet as pq

    table = pq.read_table(args.parquet, columns=["conversation_id", "speaker_1_audio"])
    inputs = {}
    for row in table.to_pylist():
        key = row["conversation_id"]
        path = args.output / "audio" / key / "input.flac"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(row["speaker_1_audio"]["bytes"])
        inputs[key] = path
    if len(inputs) != 45:
        raise ValueError("Incomplete Cekura public inventory")
    profile = {
        "benchmark": "Cekura public f629c591",
        "route": "Freefall 9f629e4 gpt-realtime-2.1",
        "chunk_ms": 40,
        "tail_ms": 3000,
    }
    revision = canonical_json_sha256(
        {
            "adapter": file_sha256(__file__),
            "worker": file_sha256(Path(__file__).with_name("worker.py")),
            "runner": file_sha256(Path(__file__).with_name("batch.py")),
            "freefall": "9f629e494186bab87a19731037c3d03981a15d91",
        }
    )

    def execute(p):
        if args.worker:
            from .worker import invoke

            return invoke(args.worker, "cekura", path=p.absolute())
        return call(p)

    replay(inputs, args.output, profile, execute, revision=revision, workers=args.workers)


if __name__ == "__main__":
    main()
