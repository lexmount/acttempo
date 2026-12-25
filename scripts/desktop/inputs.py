"""Verify the published macOSWorld selection and local inputs before a live run."""
import argparse
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from livestage.desktop_overview import collect, rows

HERE = Path(__file__).resolve().parent
INDEX = HERE / "tasks.csv"


def inventory(checkout):
    with tempfile.TemporaryDirectory() as empty:
        data = collect(checkout, Path(empty), HERE)
    selected = [r for r in rows(data) if r["edition"]]
    if len(selected) != 217:
        raise ValueError("Expected 217 selected tasks")
    yield "template,suite,task_id,family,source,sha256"
    for r in sorted(selected, key=lambda row: (row["edition"], row["id"])):
        suite = r["edition"].removesuffix("-1")
        template = "workspace" if suite == "workspace" else "base"
        yield ",".join((template, suite, r["id"], r["arm"], r["url"], r["digest"]))


def verify_files(root, expected):
    for name, digest in expected.items():
        path = root / name
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Different fixture: {path}")


def verify(checkout):
    if list(inventory(checkout)) != INDEX.read_text().splitlines():
        raise ValueError("Task selection differs from tasks.csv")
    fixtures = json.loads((HERE / "fixtures.json").read_bytes())
    verify_files(checkout.parent / "benchmark_files", fixtures)
    project = checkout.parent / "BenchmarkApp"
    git = ["git", "-C", str(project)]
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    if head != "a68605b0c266b06ab1bbb43a1a772a0f46a7c5ae" or subprocess.check_output(
        [*git, "status", "--porcelain", "--untracked-files=all"]
    ):
        raise ValueError("Expected a clean BenchmarkApp checkout at a68605b")
    subprocess.run([*git, "fsck", "--full", "--no-dangling"], check=True)
    print(f"Verified 217 tasks, {len(fixtures)} files and BenchmarkApp at {head[:7]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    verify(args.checkout)
