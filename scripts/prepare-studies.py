"""Fetch and verify the public task and audio inputs used by the five studies."""

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from livestage import interruption, playback

HERE = Path(__file__).resolve().parent
HF = "https://huggingface.co/datasets/zhaochenyang20/full-duplex-bench/resolve/800e9b2d5493880fdd9e3396e9586344ed707ea8"
WOB = "https://api.github.com/repos/lexmount/livestage/releases/assets/900007955"


def checkout(path, repo, commit):
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            dest = Path(tmp) / "source"
            subprocess.run(["git", "init", "-q", dest], check=True)
            subprocess.run(
                ["git", "-C", dest, "fetch", "--depth=1", f"https://github.com/{repo}.git", commit],
                check=True,
            )
            subprocess.run(["git", "-C", dest, "checkout", "-q", "--detach", commit], check=True)
            dest.rename(path)
    git = ["git", "-C", path]
    if subprocess.check_output(
        [*git, "rev-parse", "HEAD"], text=True
    ).strip() != commit or subprocess.check_output([*git, "status", "--porcelain"]):
        raise ValueError(f"Expected a clean checkout of {commit} at {path}")


def unpack(archive, root, files):
    with ZipFile(archive) as z:
        for name, digest in files.items():
            path = root / name
            if path.exists():
                if interruption.sha(path) != digest:
                    raise ValueError(f"Changed input: {path}")
                continue
            with z.open(name) as f:
                data = f.read(16 * 1024 * 1024 + 1)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Wrong archive member: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                ready = Path(tmp) / "verified"
                ready.write_bytes(data)
                ready.replace(path)


def download(url, root, files):
    missing = False
    for name, digest in files.items():
        path = root / name
        if not path.exists():
            missing = True
        elif interruption.sha(path) != digest:
            raise ValueError(f"Changed input: {path}")
    if missing:
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            archive = Path(tmp) / "source.zip"
            subprocess.run(
                [
                    "curl",
                    "-q",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "-fsSL",
                    "-H", "Accept: application/octet-stream",
                    "--retry",
                    "4",
                    "--max-time",
                    "7200",
                    "-o",
                    archive,
                    url,
                ],
                check=True,
            )
            unpack(archive, root, files)


def prepare(root):
    root.mkdir(parents=True, exist_ok=True)
    mini = root / "miniwob-plusplus"
    mac = root / "macosworld"
    checkout(mini, "Farama-Foundation/miniwob-plusplus", "63ef788082fc5f51bd8f134ff8135831f6621457")
    checkout(mac, "showlab/macosworld", "e2ca8334b3765537e5c1c428ce57990248a1bb5f")
    tasks = {}
    for table in (HERE / "desktop").glob("*.tsv"):
        for line in table.read_text().splitlines():
            name, digest = line.split("\t")
            tasks[mac / name] = digest
    desktop_count = len(tasks)
    if desktop_count != 217:
        raise ValueError("Incomplete macOSWorld subset")
    for line in (interruption.HERE / "miniwob.tsv").read_text().splitlines():
        key, digest = line.split("\t")
        tasks[mini / "miniwob/html/miniwob" / (key + ".html")] = digest
    if len(tasks) - desktop_count != 130:
        raise ValueError("Incomplete MiniWoB++ inventory")
    for path, digest in tasks.items():
        if interruption.sha(path) != digest:
            raise ValueError(f"Wrong task: {path}")

    wav = dict(
        line.split("\t") for line in (interruption.HERE / "wob.tsv").read_text().splitlines()
    )
    if set(wav) != {p.stem for p in tasks if p.suffix == ".html"}:
        raise ValueError("Browser tasks and recordings differ")
    wav["scope"] = "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
    download(WOB, root, {f"wob/{k}.wav": h for k, h in wav.items()})
    command = [sys.executable, "-I", HERE / "prepare-interruptions.py"]
    subprocess.run([*command, root / "cekura"], check=True)
    audio = root / "fdb"
    audio.mkdir(exist_ok=True)
    files = {name: digest for _, _, name, digest in interruption.events().values()}
    for key, (digest, _) in playback.inventory().items():
        if key.split("/")[0] in ("user_interruption", "synthetic_user_interruption"):
            files[key + "/input.wav"] = digest
    if len(files) != 898:
        raise ValueError("Incomplete Full-Duplex-Bench inventory")
    for group in sorted({name.split("/")[0] for name in files}):
        version = "v1.0" if group == "synthetic_user_interruption" else "v1.5"
        download(
            f"{HF}/{version}/{group}.zip",
            audio,
            {k: v for k, v in files.items() if k.startswith(group + "/")},
        )
    subprocess.run([*command, audio, "--suite", "fdb"], check=True)
    print(
        f"Verified 130 browser tasks, {desktop_count} desktop tasks, 84 Cekura events, 498 action clips and 400 speech inputs."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    prepare(parser.parse_args().root.resolve())
