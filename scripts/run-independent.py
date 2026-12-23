"""Run one queue per product and recover missing trials without replaying failed grades."""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
from pathlib import Path


def recordings():
    return dict(
        line.split("\t") for line in files("livestage").joinpath("wob.tsv").read_text().splitlines()
    )


def queue(args, product):
    native = product in ("skydive", "glide")
    env = {"HOME": str(Path.home()), "PATH": os.defpath}
    if native and os.getenv("LIVESTAGE_FOREGROUND") == "1":
        env["LIVESTAGE_FOREGROUND"] = "1"
    if not native and "OPENAI_API_KEY" in os.environ:
        env["OPENAI_API_KEY"] = os.environ["OPENAI_API_KEY"]
    cmd = [
        sys.executable,
        "-I",
        "-m",
        "livestage.browser_live",
        str(args.checkout),
        str(args.output),
        "--worker",
        str(args.worker),
    ]
    cmd += [f"--{product}"] if native else ["--model", args.model]
    prior = []
    if product != "glide":
        prior = args.prior_skydive if native else args.prior_freefall
    for version in prior or []:
        cmd += ["--prior-revision", version]
    failed = []
    for arm in ("typed", "audio"):
        folder = (args.output / product if native else args.output) / arm
        base = cmd + ([] if arm == "typed" else ["--audio", str(args.audio)])
        keys = [args.task] if args.task else sorted(recordings())

        def call(command):
            return subprocess.run(command, env=env, text=True, capture_output=True)

        def missing(keys=keys, folder=folder):
            return [key for key in keys if not (folder / (key + ".json")).exists()]

        if not native:
            if missing() and not env.get("OPENAI_API_KEY"):
                raise RuntimeError("Missing OPENAI_API_KEY for uncached Freefall requests")
            # Each worker owns a single simulation. Defer transient errors to the
            # end of the arm, so one broken task cannot starve unrelated cases.
            for attempt in range(2):
                todo = missing()
                if not todo:
                    break
                if attempt:
                    time.sleep(5)
                consecutive = 0
                for key in todo:
                    result = call(base + ["--task", key])
                    if result.returncode:
                        if "Provider failed for " not in result.stderr:
                            raise RuntimeError(result.stderr)
                        consecutive += 1
                        print(product, arm, key, "provider error", flush=True)
                        if consecutive >= 3:
                            raise RuntimeError("Three consecutive provider failures")
                    else:
                        consecutive = 0
            if missing():
                failed.extend((arm, k) for k in missing())
                continue
        previous = None
        stalls = 0
        while True:
            result = call(base + (["--task", args.task] if args.task else []))
            if not result.returncode:
                print(json.dumps(json.loads(result.stdout)), flush=True)
                break
            busy = "Composer busy" in result.stderr and product == "skydive"
            if not native or not (busy or "Execution context was destroyed" in result.stderr):
                raise RuntimeError(result.stderr)
            current = len(missing())
            stalls = stalls + 1 if current == previous else 0
            if stalls >= 2:
                raise RuntimeError(result.stderr)
            previous = current
            if not busy:
                continue
            from livestage.worker import device_lock

            with device_lock():
                subprocess.run(
                    ["/usr/bin/swift", str(Path(__file__).with_name("clear-blank.swift"))],
                    env=env,
                    check=True,
                    timeout=30,
                )
    if failed:
        raise RuntimeError(f"Missing trials {failed}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path)
    p.add_argument("audio", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("model")
    p.add_argument("--task")
    p.add_argument("--worker", type=Path, required=True)
    p.add_argument("--product", choices=["skydive", "freefall", "glide"])
    p.add_argument("--prior-skydive", action="append")
    p.add_argument("--prior-freefall", action="append")
    args = p.parse_args()
    if args.task and args.task not in recordings():
        p.error("Unknown task")
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(queue, args, k)
            for k in ([args.product] if args.product else ["skydive", "freefall"])
        ]
        for job in jobs:
            job.result()
