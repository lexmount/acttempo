"""Own both evaluation process groups for the lifetime of the paired command."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def supervise(jobs):
    cancelled = 0
    children = []

    def stop(signum, _frame):
        nonlocal cancelled
        cancelled = signum

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    try:
        for stage in jobs:
            for cmd, env in stage:
                if cancelled:
                    return 128 + cancelled
                children.append(subprocess.Popen(cmd, env=env, start_new_session=True))
            while any(child.poll() is None for child in children):
                if cancelled:
                    return 128 + cancelled
                time.sleep(0.1)
            for child in children:
                if child.returncode:
                    return child.returncode
            children.clear()
        return 0
    finally:
        for child in children:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for child in children:
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    audio, output = sys.argv[1:]
    scripts = Path(__file__).resolve().parent
    worker = scripts.parent / ".venv/worker/bin/python"
    python = [sys.executable, "-I"]
    clean = dict(HOME=str(Path.home()), PATH=os.defpath)
    live = python + ["-m", "ostone.interruption", audio, output]
    raise SystemExit(
        supervise(
            [
                [(python + [scripts / "prepare-interruptions.py", audio], None)],
                [
                    (
                        live + [product, "--worker", worker],
                        clean
                        if product == "skydive"
                        else dict(clean, OPENAI_API_KEY=os.environ["OPENAI_API_KEY"]),
                    )
                    for product in ("skydive", "freefall")
                ],
                [
                    (
                        python
                        + ["-m", "ostone.action_report", output, Path(output) / "paired.json"],
                        clean,
                    )
                ],
            ]
        )
    )
