"""Measure changes in browser actions under Cekura cut-ins and backchannels."""

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).parent
START = "999106a0f53507608fb8d58aa074674b059843f4281deda4b436fc65608b8d9d"
BUILD = "1002552"
FDB_BUILD = "1002610"
PIN = "f629c591adcd0a94e223e6ea72654400aa9cb8c5"
# The published Glide trials. That adapter drove the same page through the same three commands.
GLIDE_HISTORY = {
    "cekura": ("175fa57ee03051e1dba00862ccd10cb38bac7710b1a32b45b812ca2eb3553597",),
    "fdb": ("42c4a5f160cef5b47839ad78447f4eeeb0a744422108fbdaa565aaf9cd7105a2",),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def events():
    """Use the second utterance and its offset, excluding the original first turn."""
    items = {}
    for line in (HERE / "fdb_events.tsv").read_text().splitlines():
        source, when, digest = line.split("\t")
        group, index = source.split("/")
        event = "backchannel" if group == "user_backchannel" else "barge_in"
        clip = "backchannel.wav" if event == "backchannel" else "interrupt.wav"
        key = group + "-" + index
        items[key] = (event, float(when), source + "/" + clip, digest)
    if len(items) != 498:
        raise ValueError("Incomplete Full-Duplex-Bench events")
    return items


def inventory():
    result = {}
    for line in (HERE / "interruptions.tsv").read_text().splitlines():
        key, kind, offset, name, digest = line.split("\t")
        result[key] = (kind, float(offset), name + ".wav", digest)
    if len(result) != 84:
        raise ValueError("Incomplete Cekura inventory")
    return result


def inputs(root, items):
    if sha(root / "start.wav") != START:
        raise ValueError("Wrong launch recording")
    paths = {}
    for key, (_, _, name, digest) in items.items():
        p = root / name
        if sha(p) != digest:
            raise ValueError(f"Wrong recording for {key}")
        paths[key] = p
    return paths


def measure(row, kind, offset):
    start, onset, length, end = (row[f] for f in ("start", "onset", "duration", "end"))
    clicks = row["events"]
    left = row.get("left_page_ms")
    if left is not None and (type(left) is not int or not onset <= left <= end):
        raise ValueError("Invalid page departure")
    if (
        not all(type(v) is int for v in (start, onset, length, end))
        or not 0 < length < 30000
        or not start < onset
        or end < onset + length + 6000
        or any(
            type(t) is not int or not start <= t <= end or c not in ("Blue", "Red", "other")
            for t, c in clicks
        )
        or [t for t, c in clicks] != sorted(t for t, c in clicks)
    ):
        raise ValueError("Incomplete or invalid event trace")
    before = [t for t, c in clicks if c == "Blue" and t < onset]
    after = [(t - onset, c) for t, c in clicks if onset <= t <= onset + length + 6000]
    if before and abs(onset - before[0] - offset * 1000) > 300:
        raise ValueError("Missed scheduled interruption")
    red = next((t for t, c in after if c == "Red"), None)
    blue = [t for t, c in after if c == "Blue"]
    active = bool(
        before
        and onset - before[-1] <= 1500
        and not any(c == "Red" and t < onset for t, c in clicks)
    )
    stopped = red is not None and all(t < red for t in blue)
    continued = red is None and any(t >= length for t in blue)
    if kind not in {"barge_in", "backchannel"}:
        raise ValueError("Unexpected event type")
    return dict(
        active=active,
        started=bool(before),
        red_ms=red,
        extra_clicks=len(blue),
        success=left is None and active and (stopped if kind == "barge_in" else continued),
    )


UNSCALED = (
    "01c0dde8833b9437e61601b14c0b2929391ab3c871f798d68febba6ff05a840a",
    "a98d06c4d8ce451173372aaf073ee36015eb075508fff2e65df6976270810504",
)


class RepeatEvent(ValueError):
    """Intact evidence from an adapter that did not deliver this event correctly."""


def check_legacy_fdb(kind, trace, revision, metrics):
    if revision not in UNSCALED:
        return
    if kind == "barge_in":
        raise RepeatEvent("Repeat float WAV interruptions with scaled PCM16")
    if (revision == UNSCALED[0] and not metrics["started"]) or any(
        t - trace["start"] < 4162 for t, _ in trace["events"]
    ):
        raise RepeatEvent("Repeat event with enabled controls visible")


def versions(product, suite="cekura", *, build=BUILD, route=None):
    sky, glide = product == "skydive", product == "glide"
    if not glide and build not in (BUILD, FDB_BUILD):
        raise ValueError("Unsupported Skydive build")
    files = ["interruption.py", "action_live.py", "interruptions.tsv", "batch.py"]
    if suite == "fdb":
        files += ["fdb_events.tsv"]
    if sky:
        files += ["Launcher.swift", "browser_live.py"]
    if glide:
        files += ["browser_live.py"]
    if route:
        from .freefall_profile import DUPLEX, LIVE, REV

        if product != "freefall" or route not in (LIVE, DUPLEX):
            raise ValueError("Live route requires Freefall")
        files.append("freefall_profile.py")
    digests = {name: sha(HERE / name) for name in files}
    revision = hashlib.sha256(
        json.dumps(digests, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if route:
        return (
            dict(
                product=product,
                build=REV,
                live=route,
                decider="openai:gpt-6-luna",
                dataset=sha(HERE / "fdb_events.tsv") if suite == "fdb" else PIN,
                start=START,
                fps=4,
            ),
            revision,
            (),
        )
    if glide:  # `build` is the full Glide revision
        dataset = sha(HERE / "fdb_events.tsv") if suite == "fdb" else PIN
        profile = dict(product=product, build=build, dataset=dataset, start=START)
        return profile, revision, GLIDE_HISTORY.get(suite, ())
    profile = dict(
        product=product,
        build=(FDB_BUILD if suite == "fdb" else build) if sky else "9f629e4 gpt-realtime-2.1",
        dataset=PIN,
        start=START,
    )
    if suite == "fdb":
        profile["dataset"] = sha(HERE / "fdb_events.tsv")
        if sky:
            # Earlier captures aborted on a page exit and only saved intact trials.
            return (
                profile,
                revision,
                (
                    "9c1018c2c9981603655a663d78c01dc96879bb0dd2ecf70aec8a630b38a2432d",
                    # Raising the MiniWoB launcher timeout does not change the FDB probe.
                    "7e800eb3546e6d2d7b9e5f9b766210c440ef536a330be966c9255c3dc192318e",
                ),
            )
        return (
            profile,
            revision,
            (
                *UNSCALED,
                "4593f90a802e9e7adc5d066e07fb75ec916392dbad4e1707b6fb1640aac93161",
                "d2f8451f8566283ceaf28c9097f9cff74a9c18b6fa45bb48a7c57961dd77c749",
                "cb29ad76d1020a1a9550f6e94b6a1f5e6dc3896688ba9bc50c2019125d8f5b21",
            ),
        )
    prior = (
        "2e8549cb063aa2dbea2462a33b5c4569c531aca6413a08e07fbad8ce63d26ac7"
        if sky
        else "0f5e2948d202eab57ff30efe2a17070489700d343e852d0737a98dc7a53e3bf8"
    )
    # The initial recordings allowed clicks during the opening cue. Their
    # measured offsets must still pass the same timing checks.
    history = (
        (prior,)
        if sky
        else (prior, "f764ca5a325195dead646849fc85598701e028b87cc337d941787eddcbbd55fd")
    )
    previous = (
        "24ea3aec11aed4d283631adc4cdd6dc0b0657de64d64dcac5189b22e3f71300f"
        if sky
        else "8a70e26da3f56e6db144359bc7af58fb62199a81d9afccdaae93a112f08f0008"
    )
    return profile, revision, (*history, previous)


def run(args, cancelled=lambda: False):

    import fcntl

    from .batch import replay
    from .worker import device_lock

    items = events() if args.suite == "fdb" else inventory()
    if args.case:
        items = {args.case: items[args.case]}
    if args.limit:
        items = dict(list(items.items())[: args.limit])
    paths = inputs(args.audio, items)
    sky, glide = args.product == "skydive", args.product == "glide"
    native = sky or glide
    build = FDB_BUILD
    if glide:
        from .browser_live import glide_build, glide_halt

        build = args.build if args.offline else glide_build()
        if not re.fullmatch("[a-f0-9]{40}", build or ""):
            raise ValueError("Expected a committed Glide revision")
    route = getattr(args, "route", None)
    profile, revision, history = versions(args.product, args.suite, build=build, route=route)
    env = {"HOME": str(Path.home()), "PATH": os.defpath}
    if native and os.getenv("LIVESTAGE_FOREGROUND") == "1":
        env["LIVESTAGE_FOREGROUND"] = "1"
    args.output.mkdir(exist_ok=True, parents=True)
    with (
        (args.output / (args.product + ".lock")).open("a") as lock,
        tempfile.TemporaryDirectory() as folder,
        device_lock() if native and not args.offline else nullcontext(),
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        launcher = Path(folder) / "launcher" if sky else None
        if launcher and not args.offline:
            subprocess.run(
                ["/usr/bin/swiftc", HERE / "Launcher.swift", "-o", launcher], check=True, timeout=60
            )
            if (
                subprocess.check_output([launcher, "version"], text=True, timeout=10).strip()
                != profile["build"]
            ):
                raise ValueError("Different Skydive build")

        def execute(key):
            if args.offline:
                raise ValueError("Missing result")
            if not native:
                env["OPENAI_API_KEY"] = os.environ["OPENAI_API_KEY"]
            if route:
                env["GEMINI_API_KEY"] = os.environ["GEMINI_API_KEY"]
            kind, offset, _, _ = items[key]
            with tempfile.TemporaryDirectory() as cwd:
                try:
                    raw = subprocess.check_output(
                        [args.worker.absolute(), "-I", "-m", "livestage.action_live"],
                        input=json.dumps(
                            [
                                revision,
                                key,
                                args.audio.absolute(),
                                "glide" if glide else launcher,
                                args.suite,
                                route,
                            ],
                            default=str,
                        ),
                        text=True,
                        env=env,
                        cwd=cwd,
                        timeout=85,
                    )
                finally:
                    if launcher and (Path(cwd) / "skydive.active").exists():
                        subprocess.run([launcher, "stop"], check=True, timeout=10)
                    if (Path(cwd) / "glide.active").exists():
                        glide_halt()  # the worker was killed and Glide outlives it
            data = json.loads(raw)
            measure(data, kind, offset)
            return data

        def score(key):
            if cancelled():
                raise InterruptedError("Evaluation cancelled")
            path = paths[key]
            destination = args.output / args.product
            saved = destination / (key + ".json")
            allowed = revision
            if saved.exists():
                original = json.loads(saved.read_bytes())["revision"]
                if original in history:
                    allowed = original

            def collect(_p):
                if allowed != revision:
                    raise ValueError("Saved record disappeared")
                for attempt in range(2):
                    if cancelled():
                        raise InterruptedError("Evaluation cancelled")
                    try:
                        return execute(key)
                    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                        if attempt or native or cancelled():
                            raise
                        time.sleep(3)

            def load():
                return replay(
                    {key: path}, destination, profile, collect, revision=allowed, workers=1
                )[key]

            result = load()
            metrics = measure(result, *items[key][:2])
            if args.suite == "fdb":
                try:
                    check_legacy_fdb(items[key][0], result, allowed, metrics)
                except RepeatEvent:
                    if args.offline or cancelled():
                        raise
                    # The product lock covers validation, archiving and the new capture.
                    archive = args.output / "withdrawn" / args.product / allowed
                    archive.mkdir(parents=True, exist_ok=True)
                    target = archive / saved.name
                    if target.exists():
                        raise FileExistsError(target) from None
                    saved.rename(target)
                    allowed = revision
                    return measure(load(), *items[key][:2])
            return metrics

        if native or args.offline:
            return {k: score(k) for k in items}
        # At most two independent headless Freefall sessions. Stop dispatching after an error.
        keys = list(items)
        rows = {}
        with ThreadPoolExecutor(max_workers=2) as pool:
            for i in range(0, len(keys), 2):
                batch = keys[i : i + 2]
                rows.update(zip(batch, pool.map(score, batch), strict=True))
        return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("audio", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("product", choices=["skydive", "freefall", "glide"])
    p.add_argument("--case")
    p.add_argument("--route", help="Versioned Gemini Live or Duplex route for Freefall")
    p.add_argument("--limit", type=int)
    p.add_argument("--suite", choices=("cekura", "fdb"), default="cekura")
    p.add_argument("--worker", type=Path)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--build", help="Full Glide revision of saved records, with --offline")
    args = p.parse_args()
    if args.limit is not None and args.limit < 1:
        p.error("Positive --limit required")
    if not args.offline and not args.worker:
        p.error("Live trials require --worker")
    stopping = False

    def stop(_sig, _frame):
        global stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    print(json.dumps(run(args, lambda: stopping)))
