"""Fetch pinned OSWorld task code and assets to a private local directory."""

import argparse
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from livestage.osworld import RELEASE, REVISION, check_checkout, check_files


def valid(path, entry):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != entry["size"]:
        return False
    digest = entry.get("lfs", entry).get("sha256")
    if digest:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == digest
    blob = f"blob {entry['size']}\0".encode() + path.read_bytes()
    return hashlib.sha1(blob).hexdigest() == entry["blobId"]


def request(url, path):
    token = os.environ["HF_TOKEN"]
    if not token.startswith("hf_") or not token[3:].isalnum():
        raise ValueError("Expected a Hugging Face access token")
    # Pass authorization via stdin, never as a command-line argument.
    result = subprocess.run(
        [
            "curl",
            "--disable",
            "--config",
            "-",
            "--proto",
            "=https",
            "--max-time",
            "900",
            "--silent",
            "--fail",
            "--location",
            "--continue-at",
            "-",
            "--output",
            path,
            "--write-out",
            "%{http_code}",
            url,
        ],
        input=f'header = "Authorization: Bearer {token}"\n',
        text=True,
        capture_output=True,
        env={k: v for k, v in os.environ.items() if k != "HF_TOKEN"},
    )
    if result.stdout in {"401", "403"}:
        raise PermissionError(f"Check account access to {url.split('/resolve/')[0]}")
    if result.returncode == 33:
        path.unlink(missing_ok=True)
    return result.returncode == 0


def fetch(folder, spec, files):
    base = f"https://huggingface.co/datasets/{spec['repository']}/resolve/{spec['commit']}/"

    def download(name):
        path = folder / name
        part = path.with_name(path.name + ".part")
        if folder.resolve() not in path.resolve().parents or path.is_symlink() or part.is_symlink():
            raise ValueError("Unsafe asset path")
        entry = files[name]
        if valid(path, entry):
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(12):
            if valid(part, entry):
                break
            if part.exists() and part.stat().st_size >= entry["size"]:
                part.unlink()
            request(base + quote(name), part)
        if not valid(part, entry):
            raise ValueError(f"Incomplete or corrupt file {name}")
        part.replace(path)

    with ThreadPoolExecutor(6) as pool:
        for i, _ in enumerate(pool.map(download, files), 1):
            if i % 50 == 0 or i == len(files):
                print(folder.name, i, len(files), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tasks-only", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    check_checkout(args.checkout, REVISION)
    spec = json.loads((args.checkout / f"benchmark_releases/{RELEASE}.json").read_bytes())
    metadata = spec["task_hash_manifest"]
    manifest = (args.checkout / metadata["path"]).read_bytes()
    if metadata["sha256"] != "sha256:" + hashlib.sha256(manifest).hexdigest():
        raise ValueError("Wrong task manifest")
    tasks = json.loads(manifest)["files"]
    fetch(args.output / "tasks", spec["tasks"], tasks)
    ids = json.loads((args.checkout / "evaluation_examples/test_v2.json").read_bytes())["tasks"]
    check_files(args.output / "tasks", tasks, ids)
    if args.tasks_only:
        return
    assets = spec["assets"]
    index = args.output / "asset-hashes.json"
    url = f"https://huggingface.co/api/datasets/{assets['repository']}/revision/{assets['commit']}?blobs=true"
    if not index.exists():
        tmp = index.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        if not request(url, tmp):
            raise RuntimeError("Could not read asset index")
        json.loads(tmp.read_bytes())
        tmp.replace(index)
    info = json.loads(index.read_bytes())
    if info["sha"] != assets["commit"] or info["id"] != assets["repository"]:
        raise ValueError("Wrong asset index")
    fetch(args.output / "assets", assets, {r["rfilename"]: r for r in info["siblings"]})


if __name__ == "__main__":
    main()
