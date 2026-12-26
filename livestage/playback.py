"""Run Freefall Live through a dedicated loopback device or score saved captures."""

import argparse
import asyncio
import base64
import json
import math
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
MODEL = "gpt-realtime-2.1"
BLOCK = 0.01
SILENCE = 0.25
CUTOFF = 0.003162
MATCH = 0.10


def inventory():
    result = {}
    for line in (HERE / "fdb.tsv").read_text().splitlines():
        key, digest, start = line.split("\t")
        result[key] = (digest, None if start == "-" else float(start))
    if len(result) != 890:
        raise ValueError("Incomplete input inventory")
    return result


def measure(row, onset, cutoff=CUTOFF):
    frames = row["frames"]
    duration = row["seconds"]
    if (
        not math.isfinite(duration)
        or duration <= 0
        or not frames
        or frames[0][0] > 0.15
        or frames[-1][0] < duration + 2.75
        or not 0 <= row["maxLag"] <= 1
    ):
        raise ValueError("Incomplete capture")
    prev = frames[0][0] - BLOCK
    for t, v, error in frames:
        if error or not math.isfinite(v) or v < 0 or not 0 < t - prev < 1.9 * BLOCK:
            raise ValueError("Invalid loopback frames")
        prev = t
    if onset is None:
        return {"status": "control"}
    if not 0 < onset < duration:
        raise ValueError("Invalid onset")
    active = [(i, t) for i, (t, v, _) in enumerate(frames) if v > cutoff]
    times = [t for _, t in active]
    if not any(onset - 0.25 <= t < onset for t in times) or not any(
        onset <= t <= onset + 0.15 for t in times
    ):
        return {"status": "no verified overlap"}
    signal = next((t for t, k in row["responses"] if k == "interrupted" and t >= onset), None)
    if signal is None:
        return {"status": "no interrupt signal"}
    if not signal <= frames[-1][0]:
        raise ValueError("Signal outside capture")
    candidates = [
        a + BLOCK
        for (i, a), (j, b) in zip(
            active, active[1:] + [(len(frames), frames[-1][0] + BLOCK)], strict=True
        )
        if j - i - 1 >= round(SILENCE / BLOCK)
        and a + BLOCK >= onset
        and b - a >= BLOCK + SILENCE - 1e-9
        and abs(a + BLOCK - signal) <= MATCH
    ]
    if not candidates:
        return {"status": "unmatched signal"}
    stop = min(candidates, key=lambda t: abs(t - signal))
    return {
        "status": "matched",
        "stop_ms": round((stop - onset) * 1000),
        "signal_ms": round((signal - onset) * 1000),
    }


def check_profile(row, route):
    from .freefall_profile import DUPLEX, LIVE, REV

    if route is None:
        if "backend" in row or "revision" in row:
            raise ValueError("Select the recording's Live or Duplex route")
    elif route not in (LIVE, DUPLEX) or row.get("backend") != route or row.get("revision") != REV:
        raise ValueError("Recording backend or Freefall revision mismatch")


def score(key, row, manifest, *, route=None):
    check_profile(row, route)
    digest, onset = manifest[key]
    if row["id"] != key or row["sha"] != digest:
        raise ValueError("Wrong recording")
    from harness.record_io import canonical_json_sha256

    result = {
        "id": key,
        "trace": canonical_json_sha256(row, allow_nan=False),
        **measure(row, onset),
    }
    if route:
        result.update(backend=route, revision=row["revision"])
    if route and onset is not None:
        result["acoustic_stop_ms"] = acoustic_stop(row["frames"], onset)
    return result


def acoustic_stop(frames, onset):
    """First sustained silence after audible overlap, independent of provider signals."""
    active = [t for t, v, _ in frames if v > CUTOFF]
    if not any(onset - 0.25 <= t < onset for t in active) or not any(
        onset <= t <= onset + 0.15 for t in active
    ):
        return None
    for a, b in zip(active, active[1:] + [frames[-1][0] + BLOCK], strict=True):
        if a >= onset and b - (a + BLOCK) >= SILENCE - 1e-9:
            return round((a + BLOCK - onset) * 1000)
    return None


def summary(rows):
    if len({r["id"] for r in rows}) != len(rows) or not rows:
        raise ValueError("Invalid cohort")
    if len({(r.get("backend"), r.get("revision")) for r in rows}) != 1:
        raise ValueError("Mixed playback profiles")
    stops = sorted(r["stop_ms"] for r in rows if r["status"] == "matched")
    return dict(
        total=len(rows),
        matched=len(stops),
        median_ms=statistics.median(stops) if stops else None,
        p95_ms=stops[math.ceil(0.95 * len(stops)) - 1] if stops else None,
        rows=rows,
    )


async def capture(path, player, route=None):
    import numpy as np
    import sounddevice as sd

    from .cekura import run

    if (
        sd.query_devices(sd.default.device[0])["name"] != "BlackHole 2ch"
        or sd.query_devices(sd.default.device[1])["name"] == "BlackHole 2ch"
    ):
        raise ValueError("Use BlackHole 2ch as input only")
    frames = []

    def callback(data, n, ts, status):
        frames.append(
            (
                time.monotonic() - (ts.currentTime - ts.inputBufferAdcTime),
                float(np.max(np.abs(data))),
                str(status),
            )
        )

    with subprocess.Popen(
        [str(player)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={"PATH": os.defpath}
    ) as proc:
        if proc.stdout.readline().strip() != b"ready":
            raise RuntimeError("Loopback player unavailable")

        def send(ev):
            proc.stdin.write(
                (b"flush" if ev.kind == "interrupted" else base64.b64encode(ev.audio)) + b"\n"
            )
            proc.stdin.flush()

        with sd.InputStream(
            device="BlackHole 2ch", samplerate=48000, channels=2, blocksize=480, callback=callback
        ) as stream:
            from .freefall_profile import listen

            stream_run = (
                listen(path, send, route) if route else run(path, playback=send, model=MODEL)
            )
            row = await asyncio.wait_for(stream_run, 160)
            stream.stop()
            start = row.pop("started")
    if proc.returncode:
        raise RuntimeError("Playback failed")
    row["frames"] = [[t - start, v, e] for t, v, e in frames if t >= start]
    row["id"] = path.parent.parent.name + "/" + path.parent.name
    return row


def main():
    from harness.record_io import canonical_json_sha256, file_sha256

    from .batch import replay
    from .worker import device_lock, invoke

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "score"])
    parser.add_argument("suite", choices=sorted({k.split("/")[0] for k in inventory()}))
    parser.add_argument("output", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--ids", nargs="+", type=int)
    from .freefall_profile import DUPLEX, LIVE, REV

    parser.add_argument("--route", choices=[LIVE, DUPLEX])
    args = parser.parse_args()
    manifest = inventory()
    keys = [key for key in manifest if key.startswith(args.suite + "/")]
    if args.ids:
        requested = [args.suite + "/" + str(i) for i in args.ids]
        if len(set(requested)) != len(requested) or not set(requested) <= set(keys):
            parser.error("Unknown or repeated clip")
        keys = requested
    folder = args.output / args.suite
    if args.mode == "score":
        values = [
            score(
                k,
                json.loads((folder / (k.split("/")[1] + ".json")).read_bytes()),
                manifest,
                route=args.route,
            )
            for k in keys
        ]
    else:
        if args.audio is None or args.worker is None:
            parser.error("run requires --worker and --audio")
        for saved in folder.glob("*.json"):
            if saved.stem.isdigit():
                check_profile(json.loads(saved.read_bytes()), args.route)
        inputs = {k.split("/")[1]: args.audio / k / "input.wav" for k in keys}
        for key, path in inputs.items():
            if file_sha256(path) != manifest[args.suite + "/" + key][0]:
                raise ValueError("Audio hash mismatch")
        profile = {
            "suite": args.suite,
            "model": MODEL,
            "freefall": "9f629e494186bab87a19731037c3d03981a15d91",
        }
        if args.route:
            profile.update(freefall=REV, model=args.route, adapter="LiveAgent")
        revision = canonical_json_sha256(
            [
                file_sha256(HERE / name)
                for name in [
                    "playback.py",
                    "freefall_profile.py",
                    "action_live.py",
                    "Voice.swift",
                    "cekura.py",
                    "batch.py",
                    "worker.py",
                    "fdb.tsv",
                ]
            ]
        )
        with device_lock(), tempfile.TemporaryDirectory() as tmp:
            player = Path(tmp) / "player"

            def execute(path):
                if not player.exists():
                    subprocess.run(
                        ["/usr/bin/swiftc", str(HERE / "Voice.swift"), "-o", str(player)],
                        check=True,
                        env={"PATH": os.defpath, "HOME": tmp},
                    )
                data = invoke(
                    args.worker, "playback", path=path.absolute(), player=player, route=args.route
                )
                score(args.suite + "/" + path.parent.name, data, manifest, route=args.route)
                return data

            raw = replay(inputs, folder / "cache", profile, execute, revision=revision, workers=1)
        values = []
        for number, row in raw.items():
            values.append(score(args.suite + "/" + number, row, manifest, route=args.route))
            (folder / (number + ".json")).write_text(json.dumps(row))
    print(json.dumps(summary(values), allow_nan=False))


if __name__ == "__main__":
    main()
