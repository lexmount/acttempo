"""Own both evaluation process groups for the lifetime of the paired command."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def notify_group(pgid, sig):
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        return False
    return True


def cleanup(children, grace):
    # A worker can outlive its controller. The group ID remains valid in that case.
    groups = {p.pid for p in children if notify_group(p.pid, signal.SIGTERM)}
    deadline = time.monotonic() + grace
    while groups and time.monotonic() < deadline:
        for p in children:
            p.poll()
        groups = {g for g in groups if notify_group(g, 0)}
        if groups:
            time.sleep(0.05)
    for g in groups:
        notify_group(g, signal.SIGKILL)
    for p in children:
        p.wait()


def supervise(jobs, grace=20):
    cancelled = 0

    def stop(signum, _frame):
        nonlocal cancelled
        cancelled = signum

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    for stage in jobs:
        children = []
        try:
            for cmd, env in stage:
                if cancelled:
                    return 128 + cancelled
                children.append(subprocess.Popen(cmd, env=env, start_new_session=True))
            while True:
                if cancelled:
                    return 128 + cancelled
                statuses = [p.poll() for p in children]
                if any(statuses):
                    status = next(s for s in statuses if s)
                    return 128 - status if status < 0 else status
                if None not in statuses:
                    break
                time.sleep(0.1)
        finally:
            cleanup(children, grace)
    return 128 + cancelled if cancelled else 0


if __name__ == "__main__":
    audio, output, *options = sys.argv[1:]
    if options not in ([], ["--suite", "fdb"]):
        raise SystemExit("Usage: paired-interruptions.py AUDIO OUTPUT [--suite fdb]")
    scripts = Path(__file__).resolve().parent
    worker = scripts.parent / ".venv/worker/bin/python"
    python = [sys.executable, "-I"]
    clean = dict(HOME=str(Path.home()), PATH=os.defpath)
    sky_env = clean.copy()
    if options and os.getenv("ACTTEMPO_FOREGROUND") == "1":
        sky_env["ACTTEMPO_FOREGROUND"] = "1"
    live = python + ["-m", "acttempo.interruption", audio, output]
    raise SystemExit(
        supervise(
            [
                [(python + [scripts / "prepare-interruptions.py", audio, *options], None)],
                [
                    (
                        live + [product, "--worker", worker, *options],
                        sky_env
                        if product == "skydive"
                        else dict(clean, OPENAI_API_KEY=os.environ["OPENAI_API_KEY"]),
                    )
                    for product in ("skydive", "freefall")
                ],
                [
                    (
                        python
                        + [
                            "-m",
                            "acttempo.action_report",
                            output,
                            Path(output) / "paired.json",
                            *options,
                        ],
                        clean,
                    )
                ],
            ]
        )
    )
