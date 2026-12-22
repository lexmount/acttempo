# /// script
# requires-python = ">=3.13"
# dependencies = ["dissect.apfs==1.1", "dissect.hypervisor==3.21", "httpx==0.28.1"]
# ///
"""Read the public macOSWorld English fixture files without booting VMware."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
from dissect.apfs import APFS
from dissect.hypervisor.disk.vmdk import SparseDisk
from dissect.util.stream import RangeStream

REVISION = "bd2e1b626b10c9c6aa22b5dc346e4633fc343282"
BASE = "https://huggingface.co/datasets/yangpei-comp/macosworld_vmware/resolve/" + REVISION + "/"
# Base disk through snapshot_used_en, in parent order.
LAYERS = (
    ("macOSWorld.vmdk", 33726398464),
    ("macOSWorld-000002.vmdk", 31303532544),
    ("macOSWorld-000013.vmdk", 203096064),
    ("macOSWorld-000010.vmdk", 1456144384),
)
SOURCE = "/Users/ec2-user/Benchmark_Backup/benchmark_files/"


class RemoteDisk(io.RawIOBase):
    def __init__(self, client, cache, name, size):
        self.client, self.cache, self.name, self.size = client, cache, name, size
        self.pos = 0

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + offset
        if not 0 <= self.pos <= self.size:
            raise ValueError("Disk offset out of bounds")
        return self.pos

    def block(self, start, end):
        dest = self.cache / f"{self.name}-{start}-{end}"
        if dest.is_file() and dest.stat().st_size == end - start:
            return dest.read_bytes()
        for attempt in range(4):
            try:
                with self.client.stream(
                    "GET", BASE + self.name, headers={"Range": f"bytes={start}-{end - 1}"}
                ) as r:
                    expected = f"bytes {start}-{end - 1}/{self.size}"
                    if r.status_code != 206 or r.headers.get("content-range") != expected:
                        raise OSError(f"Expected {expected}, received HTTP {r.status_code}")
                    data = r.read()
                    if len(data) != end - start:
                        raise OSError("Incomplete disk block")
                    dest.write_bytes(data)
                    return data
            except (httpx.HTTPError, OSError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)

    def read(self, n=-1):
        if n < 0 or self.pos + n > self.size:
            raise ValueError("Refusing unbounded disk read")
        end = self.pos + n
        chunks = []
        while self.pos < end:
            size = 1 << 20 if self.pos < 16 << 20 else 1 << 17
            start = self.pos // size * size
            limit = min(start + size, self.size)
            chunks.append(self.block(start, limit)[self.pos - start : end - start])
            self.pos = min(end, limit)
        return b"".join(chunks)


class Partition(io.RawIOBase):
    def __init__(self, disk):
        self.disk = disk
        self.pos = 0

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.disk.size)[whence] + offset
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        if n < 0 or not 0 <= self.pos <= self.disk.size - n:
            raise ValueError("Invalid partition read")
        sector, skip = divmod(self.pos, 512)
        data = self.disk.read_sectors(sector, (skip + n + 511) // 512)
        self.pos += n
        return data[skip : skip + n]


def extract(client, cache, out, *, project=False):
    source = SOURCE
    layers = LAYERS
    if project:
        source = "/Users/ec2-user/Benchmark_Backup/BenchmarkApp/.git/objects/"
        layers = LAYERS[:-1] + (
            ("macOSWorld-000004.vmdk", 118947840),
            ("macOSWorld-000006.vmdk", 291766272),
        )
    files = json.loads(
        Path(__file__).with_name("project.json" if project else "fixtures.json").read_bytes()
    )
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    disk = None
    for name, size in layers:
        layer = SparseDisk(RemoteDisk(client, cache, name, size), parent=disk)
        if disk and layer.descriptor.attr["parentCID"] != disk.descriptor.attr["CID"]:
            raise ValueError("Unexpected snapshot chain")
        disk = layer
    # APFS partition LBAs in the pinned English GPT.
    fs = APFS(RangeStream(Partition(disk), 409640 * 512, (209715160 - 409640) * 512))
    (volume,) = [v for v in fs.volumes if v.name == "macOSWorld - Data"]
    for name, digest in files.items():
        dest = out / name
        if not dest.resolve().is_relative_to(out.resolve()):
            raise ValueError("Invalid fixture destination")
        if dest.exists():
            data = dest.read_bytes()
        else:
            node = volume.get(source + name)
            if not node.is_file() or node.size > 64 * 1024 * 1024:
                raise ValueError("Invalid fixture")
            data = node.open().read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Different file: {name}")
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent) as staging:
                ready = Path(staging) / "verified"
                ready.write_bytes(data)
                os.link(ready, dest)
    print(f"Verified {len(files)} files")


def project_fixture(client, cache, out):
    # Only retrieve the objects reachable from the two task revisions, never hooks or config.
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        repo = Path(tmp) / "BenchmarkApp"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        extract(client, cache, repo / ".git/objects", project=True)
        git = ["git", "-C", str(repo)]
        head = "a68605b0c266b06ab1bbb43a1a772a0f46a7c5ae"
        subprocess.run([*git, "checkout", "--detach", head], check=True)
        subprocess.run([*git, "fsck", "--full"], check=True)
        if (
            subprocess.check_output([*git, "rev-parse", "HEAD^"], text=True).strip()
            != "5ba51e89b0f13415468413f62e241a40ec887969"
        ):
            raise ValueError("Unexpected initial project")
        if out.exists():
            raise FileExistsError(out)
        repo.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--project", action="store_true", help="Extract the Xcode sample into a new directory"
    )
    args = parser.parse_args()
    with httpx.Client(timeout=50, follow_redirects=True) as client:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        (project_fixture if args.project else extract)(
            client, args.output.parent / (".ranges-" + REVISION), args.output
        )
