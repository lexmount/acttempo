"""Replay English task audio into Freefall's push-to-talk entry, without desktop access."""

import argparse
import asyncio
import json
import subprocess
import time
from pathlib import Path

from .corpus import EDITIONS, digest, load


async def collect(args):
    from freefall.audio.local_speech import LocalTranscription
    from freefall.audio.sources import read_wav, resample
    from freefall.config import Config
    from freefall.decide.local import imperative
    from freefall.server.session import Session

    class Probe(Session):
        text = ""
        error = ""

        async def start(self, text, **kwargs):
            self.text = text

        async def emit(self, kind, **kwargs):
            self.error = kwargs.get("message", kind)

        async def stop(self):
            self.error = "stop"

    cases = list(load(args.checkout, args.suite))
    await LocalTranscription("whisper:small").warm()
    args.output.mkdir(parents=True)
    audio = args.output / "audio"
    audio.mkdir()
    for row in cases:
        uid, source = row["id"], row["reference"]
        if "[[" in source:
            raise ValueError("Embedded speech directives are not supported")
        wav = audio / (uid + ".wav")
        subprocess.run(
            [
                "say",
                "-v",
                "Samantha",
                "-r",
                "165",
                "-o",
                str(wav),
                "--data-format=LEI16@16000",
                "-f",
                "-",
            ],
            input=source.encode(),
            check=True,
            timeout=45,
        )
        pcm, rate = read_wav(wav)
        probe = Probe(Config(stt="whisper:small", decider="local"))
        start = time.perf_counter()
        await probe.listen(resample(pcm, rate, 24000))
        elapsed = time.perf_counter() - start
        result = dict(
            id=uid,
            family=row["family"],
            source=row["source"],
            audio=digest(wav.read_bytes()),
            seconds=len(pcm) / 2 / rate,
            recognition=elapsed,
            text=probe.text,
            error=probe.error,
            clean=imperative(source),
            gate=imperative(probe.text),
        )
        (args.output / (uid + ".json")).write_text(json.dumps(result), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=EDITIONS)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    asyncio.run(collect(parser.parse_args()))
