"""Schedule independent product workers, retaining failed attempts for diagnosis."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from livestage.osworld import pending


def schedule(jobs, invoke, pipeline=None, *, attempts=2):
    # Both clients share web fixtures. Never reset one while its peer is using it.
    locks = {uid: threading.Lock() for ids in jobs.values() for uid in ids}
    gitlab = threading.Lock()

    def worker(product, ids):
        todo = list(ids)
        for _ in range(attempts):
            if not todo:
                break
            if pipeline and product == "skydive":
                # osworld-host.sh holds task and backend locks across clients.
                todo = pipeline(product, todo)
                continue
            failed = []
            for uid in todo:
                with gitlab if uid in ("026", "041") else locks[uid]:
                    if not invoke(product, uid):
                        failed.append(uid)
            todo = failed
        return todo

    with ThreadPoolExecutor(max_workers=2) as pool:
        workers = {p: pool.submit(worker, p, ids) for p, ids in jobs.items()}
        return {p: w.result() for p, w in workers.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("host")
    parser.add_argument("ids", nargs="+")
    args = parser.parse_args()
    os.umask(0o077)
    out = args.output.resolve()
    plan = json.loads((out / "plan.json").read_bytes())
    root = out / ("live-runs" if args.live else "runs")
    grant = os.getenv("OSWORLD_CONFIRM_GUEST") == "1"
    jobs = {
        p: pending(plan, root, p, args.ids, confirm_guest=grant) for p in ("skydive", "freefall")
    }
    # Stagger the starting task, then always prefer a missing counterpart.
    if len(jobs["freefall"]) > 1 and jobs["skydive"][:1] == jobs["freefall"][:1]:
        jobs["freefall"][:2] = reversed(jobs["freefall"][:2])
    logs = out / "logs"
    logs.mkdir(exist_ok=True)
    client = Path(__file__).with_name("osworld-client.py")

    def invoke_many(product, ids):
        ids = pending(plan, root, product, ids, confirm_guest=grant)
        if not ids:
            return []
        uid = ids[0]
        cmd = [
            sys.executable,
            "-I",
            client,
            args.host,
            out / "plan.json",
            root,
            *ids,
            product,
            "--checkout",
            args.checkout,
            "--judge-python",
            out / "judge/bin/python",
            "--launcher",
            out / "build/launcher",
        ]
        if args.live:
            cmd.extend(["--live", args.live.resolve(strict=True)])
        if product == "freefall" and grant:
            cmd.append("--confirm-guest")
        with tempfile.NamedTemporaryFile(
            dir=logs, prefix=f"{product}-{uid}-", suffix=".log", delete=False
        ) as log:
            print(product, uid, log.name, flush=True)
            result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            print(product, uid, "interrupted", flush=True)
        return pending(plan, root, product, ids, confirm_guest=grant)

    missing = schedule(
        jobs,
        lambda product, uid: not invoke_many(product, [uid]),
        invoke_many,
        attempts=1 if args.live else 2,
    )
    if any(missing.values()):
        raise SystemExit(f"Unscored trials: {missing}")


if __name__ == "__main__":
    main()
