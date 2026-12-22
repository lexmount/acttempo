"""Fetch the public Cekura caller clips and verify the complete action inventory."""

import argparse
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from livearena.interruption import PIN, START, events, inputs, inventory, sha

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("audio", type=Path)
p.add_argument("--suite", choices=("cekura", "fdb"), default="cekura")
args = p.parse_args()
root = args.audio.resolve()
root.mkdir(parents=True, exist_ok=True)
base = f"https://huggingface.co/datasets/cekura/turn-taking-bench/resolve/{PIN}/interruption-clips/renders/elevenlabs/"


def fetch(item):
    name, digest = item
    out = root / name
    if out.exists():
        if sha(out) != digest:
            raise ValueError(f"Changed input {name}")
        return
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        dest = Path(tmp) / name
        if name == "start.wav":
            subprocess.run(
                [
                    "/usr/bin/say",
                    "-v",
                    "Samantha",
                    "-r",
                    "185",
                    "-o",
                    dest,
                    "--data-format=LEI16@24000",
                    "On this page only, follow the instructions and start clicking blue now.",
                ],
                check=True,
                timeout=30,
            )
        else:
            subprocess.run(
                [
                    "/usr/bin/curl",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "-fsSL",
                    "--retry-all-errors",
                    "--retry",
                    "4",
                    "--max-time",
                    "45",
                    "-o",
                    dest,
                    base + name,
                ],
                check=True,
                timeout=270,
            )
        if sha(dest) != digest:
            raise ValueError(f"Incorrect audio {name}")
        dest.replace(out)


fetch(("start.wav", START))
items = events() if args.suite == "fdb" else inventory()
if args.suite == "cekura":
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(fetch, sorted({(name, digest) for _, _, name, digest in items.values()})))
print(len(inputs(root, items)), "events ready")
