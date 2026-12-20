"""Audit complete FDB and Cekura inputs. Stream delivery and app audio are distinct observations."""

import argparse
import csv
import json
from pathlib import Path

from harness.record_io import canonical_json_sha256 as digest

from .acoustic_pair import REVISIONS, app_levels
from .callers import callers
from .playback import inventory, score

# The original FDB backend capture predates per-record bindings. Verify it as one archive.
ARCHIVE = "a1f38f9c55b148edf344c457ea5c4d8c563f4e98b6420db370f835f2aeb71814"
CALLERS = "Cekura public f629c591"
BACKENDS = {
    "d8cbc159111e3e5f009d9a090b181b7a2e8fda1b6b3020419933d848fac4d99c",
    "decb1e9beb4cbd81b64d7b3450ec1342d116545c72464d444a460114dce4c5e6",
}


def bound(path, profile, sha, revisions):
    row = json.loads(path.read_bytes())
    signature = row.pop("digest")
    rev = row["revision"]
    if (
        rev not in revisions
        or digest(row, allow_nan=False) != signature
        or row["binding"] != digest([rev, profile, path.stem, sha])
    ):
        raise ValueError(f"Invalid evidence for {path.stem}")
    if (
        rev in REVISIONS
        and not rev.startswith(("333a6e4b", "5227e2da"))
        and type(row["result"].get("left_page")) is not bool
    ):
        raise ValueError("Missing page status")
    return row["result"]


def delivery(row, key, sha):
    if (
        row["id"] != key
        or row["sha"] != sha
        or not 0 <= row["maxLag"] <= 1
        or not 0 < row["seconds"] < 160
    ):
        raise ValueError(f"Invalid timeline for {key}")
    last = 0
    for time, samples in row["stream"]:
        if not last <= time <= row["seconds"] + 3.1 or type(samples) is not int or samples <= 0:
            raise ValueError(f"Invalid audio packet for {key}")
        last = time
    return bool(row["stream"])


def collect(fdb, sky, calls, sky_calls, *, archive=False):
    manifest = inventory()
    data = {}
    for key in manifest:
        path = fdb / (key.replace("/", "-") + ".json" if archive else key + ".json")
        data[key] = json.loads(path.read_bytes())
        if not archive:
            score(key, data[key], manifest)
    if archive and digest(data, allow_nan=False) != ARCHIVE:
        raise ValueError("Incomplete or altered FDB archive")
    profile = dict(
        benchmark=CALLERS, route="Freefall 9f629e4 gpt-realtime-2.1", chunk_ms=40, tail_ms=3000
    )
    for key, sha in callers().items():
        data[key] = bound(calls / (key + ".json"), profile, sha, BACKENDS)
        manifest[key] = sha, None
    rows = []
    for key, (sha, onset) in manifest.items():
        sent = delivery(data[key], key, sha)
        caller = "/" not in key
        suite = CALLERS if caller else "Full-Duplex-Bench"
        path = (sky_calls if caller else sky) / (key.replace("/", "-") + ".json")
        capture = bound(path, dict(build="1002610", suite=suite), sha, REVISIONS)
        active, _ = app_levels(capture, data[key]["seconds"], onset)
        rows.append(
            dict(
                dataset=suite,
                recording=key,
                sha256=sha,
                seconds=data[key]["seconds"],
                skydive_app_audio=int(active),
                freefall_audio_packets=int(sent),
                skydive_left_page=int(capture["left_page"]) if "left_page" in capture else "",
            )
        )
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("freefall_fdb", "skydive_fdb", "freefall_cekura", "skydive_cekura", "csv"):
        p.add_argument(name, type=Path)
    p.add_argument("--archive", action="store_true", help="Verify the original 890 backend streams")
    args = p.parse_args()
    rows = collect(
        args.freefall_fdb,
        args.skydive_fdb,
        args.freefall_cekura,
        args.skydive_cekura,
        archive=args.archive,
    )
    with args.csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
