"""Build a paired OSWorld 2.1 inventory without importing gated task code."""

import argparse
import hashlib
import json
import math
import subprocess
from pathlib import Path

REVISION = "3d778a3c9a34a079316f70df023b166700445792"
RELEASE = "osworld-v2.1"


def check_checkout(root, revision):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args]).decode().strip()

    if git("rev-parse", "HEAD") != revision or git("status", "--porcelain", "-uno"):
        raise ValueError(f"Expected clean tracked files at {revision} in {root}")


def missing_apps(status):
    return [line.split()[1] for line in status.splitlines() if line.startswith(("-", "+", "U"))]


def check_files(folder, files, ids):
    expected = {f"task_{uid}.py" for uid in ids}
    if len(ids) != len(expected) or set(files) != expected:
        raise ValueError("Task IDs and hash inventory disagree")
    if folder is None:
        return
    actual = {p.name for p in folder.glob("task_*.py")}
    if actual != expected:
        raise ValueError(f"Missing or unexpected task files: {sorted(actual ^ expected)}")
    for name, entry in files.items():
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Not a regular file: {name}")
        data = path.read_bytes()
        if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Wrong task version: {name}")


def plan(root, web, tasks=None):
    check_checkout(root, REVISION)
    releases = root / "benchmark_releases"
    spec = json.loads((releases / f"{RELEASE}.json").read_bytes())
    check_checkout(web, spec["website_code"]["commit"])
    missing = missing_apps(
        subprocess.check_output(["git", "-C", web, "submodule", "status"], text=True)
    )
    if tasks is not None and missing:
        raise ValueError(f"Missing or mismatched website apps: {missing}")
    manifest = spec["task_hash_manifest"]
    raw = (root / manifest["path"]).read_bytes()
    if "sha256:" + hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Wrong task manifest")
    index = json.loads(raw)
    ids = json.loads((root / "evaluation_examples/test_v2.json").read_bytes())["tasks"]
    if index["source_revision"] != spec["tasks"]["commit"] or len(ids) != manifest["task_count"]:
        raise ValueError("Task revision or count differs from benchmark release")
    check_files(tasks, index["files"], ids)
    return {
        "release": RELEASE,
        "revision": REVISION,
        "website": spec["website_code"]["commit"],
        "tasks": spec["tasks"]["commit"],
        "assets": spec["assets"]["commit"],
        "missing_website_apps": missing,
        "tasks_verified": tasks is not None,
        "trials": [
            {"id": uid, "product": product, "sha256": index["files"][f"task_{uid}.py"]["sha256"]}
            for uid in ids
            for product in ("skydive", "freefall")
        ],
    }


def numeric_score(value):
    if isinstance(value, dict) and value.get("evaluation_status") == "evaluation_error":
        raise ValueError("Official evaluator failed")
    score = value.get("score") if isinstance(value, dict) else value
    if type(score) not in (int, float) or not math.isfinite(score):
        raise ValueError("Missing or invalid official score")
    return float(score)


def broken_fixture(log):
    """An installer must finish. Long-lived GUI processes can outlive setup."""
    return any(
        "Failed to grant notification permission after retries" in line
        or (
            "Failed to launch application." in line
            and "timed out" in line
            and any(
                marker in line for marker in ("pip install ", "flatpak install ", "SLICER_BIN=")
            )
        )
        for line in log.splitlines()
    )


def pending(plan, root, product, ids, *, confirm_guest=False):
    """Resume only intact trials from the selected release and product."""
    if plan["release"] != RELEASE or not plan["tasks_verified"]:
        raise ValueError("Unverified task inventory")
    trials = {t["id"]: t for t in plan["trials"] if t["product"] == product}
    if len(ids) != len(set(ids)) or not set(ids).issubset(trials):
        raise ValueError("Unknown or duplicate task")
    todo = []
    for uid in ids:
        folder = root / product / uid
        file = folder / "result.json"
        if not file.exists():
            todo.append(uid)
            continue
        result = json.loads(file.read_bytes())
        if any(result.get(k) != v for k, v in dict(trials[uid], release=RELEASE).items()):
            raise ValueError(f"Result mismatch for {product} {uid}")
        numeric_score(result["score"])
        trace = (folder / result["trace"]).resolve()
        if (
            trace.parent != folder.resolve()
            or not (trace / "result.json").is_file()
            or not (trace / "initial.jpg").is_file()
            or not (trace / "steps.json").is_file()
        ):
            raise ValueError(f"Missing evidence for {product} {uid}")
        if json.loads((trace / "result.json").read_bytes()) != result:
            raise ValueError(f"Result differs from trial record for {product} {uid}")
        if root.name == "live-runs" or "recordings" in result:
            from .osworld_live import verify_recordings

            verify_recordings(trace, result)
        if "guest_confirmations" in result:
            entries = json.loads((trace / "confirmations.json").read_bytes())
            if (
                product != "freefall"
                or type(result["guest_confirmations"]) is not int
                or not isinstance(entries, list)
                or any(
                    type(step) is not int
                    or step < 0
                    or not isinstance(verb, str)
                    or type(ok) is not bool
                    for step, verb, ok in entries
                )
                or sum(ok for _, _, ok in entries) != result["guest_confirmations"]
            ):
                raise ValueError("Mismatched confirmation history")
        elif (
            confirm_guest
            and product == "freefall"
            and result.get("status") in {"unknown_focus", "unconfirmed", "denied"}
        ):
            # Older adapters could lose a confirmation reason behind a skipped command.
            todo.append(uid)
        env_log = trace / "env.log"
        if (
            uid not in todo
            and env_log.exists()
            and broken_fixture(env_log.read_text(errors="replace"))
        ):
            todo.append(uid)
        grade = trace / "evaluation.json"
        if grade.exists() and numeric_score(json.loads(grade.read_bytes())) != result["score"]:
            raise ValueError(f"Official score mismatch for {product} {uid}")
        steps = json.loads((trace / "steps.json").read_bytes())
        if (
            sum(cmd != "screen" and not cmd.startswith("ask ") for _, cmd, _ in steps)
            != result["actions"]
        ):
            raise ValueError(f"Action count mismatch for {product} {uid}")
        for i, (_, _, digest) in enumerate(steps):
            if hashlib.sha256((trace / f"{i:03}.jpg").read_bytes()).hexdigest() != digest:
                raise ValueError(f"Frame mismatch for {product} {uid}")
    return todo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("website", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--tasks", type=Path, help="Directory containing task_001.py through task_108.py"
    )
    mode.add_argument("--inventory-only", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(plan(args.checkout, args.website, args.tasks), indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
