"""Audit standalone desktop runs against the full English macOSWorld task set."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from ostone.desktop_report import PRODUCTS, SOURCE, suite_info, verified_record

TASKS_SHA = "88e71cfc475df96bd6a5a934a0202f0e0c81b1dfb465dfee580080864c0d1f08"


def coverage(checkout, root):
    tasks = {}
    h = hashlib.sha256()
    for path in sorted((checkout / "tasks").glob("*/*.json")):
        raw = path.read_bytes()
        d = json.loads(raw)
        key = d["id"]
        if key != path.stem or key in tasks:
            raise ValueError("Invalid task ID")
        sha = hashlib.sha256(raw).hexdigest()
        relative = str(path.relative_to(checkout))
        h.update(f"{relative} {sha}\n".encode())
        tasks[key] = dict(
            task_id=key,
            family=path.parent.name,
            snapshot=d["snapshot"]["en"],
            force_ec2=bool(d.get("force_ec2")),
            study="",
            skydive="",
            skydive_score="",
            freefall="",
            freefall_score="",
            skydive_dialog="",
            freefall_dialog="",
            freefall_files_panel="",
            skydive_upstream_score="",
            freefall_upstream_score="",
            skydive_files_panel="",
            coverage="unmeasured",
            source=SOURCE + relative,
            task_sha256=sha,
        )
    if h.hexdigest() != TASKS_SHA:
        raise ValueError("Expected the complete e2ca833 macOSWorld checkout")
    for inventory in sorted(Path(__file__).parent.glob("*.tsv")):
        suite = inventory.stem
        edition = suite + "-1"
        _, profiles, expected = suite_info(edition)
        raw = inventory.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Different desktop inventory")
        for line in raw.decode().splitlines():
            source, digest = line.split()
            key = Path(source).stem
            row = tasks[key]
            if row["study"] or row["task_sha256"] != digest or row["source"] != SOURCE + source:
                raise ValueError("Conflicting inventory")
            row["study"] = suite
            for product in PRODUCTS:
                evidence = root / suite / product / (key + ".json")
                if evidence.exists():
                    result = verified_record(
                        json.loads(evidence.read_bytes()), product, key, digest, profiles, edition
                    )
                    row[product] = result["status"]
                    if "dialog" in result:
                        row[product + "_dialog"] = result["dialog"]
                    if "files_panel" in result:
                        row[product + "_files_panel"] = result["files_panel"]
                    if "upstream_score" in result:
                        row[product + "_upstream_score"] = result["upstream_score"]
                    row[product + "_score"] = result["score"]
                    row["coverage"] = (
                        "paired" if row["coverage"] != "unmeasured" else "only " + product
                    )
    return list(tasks.values())


def require_paired(rows):
    paired = sum(all(r[p + "_score"] != "" for p in PRODUCTS) for r in rows)
    if not rows or paired != len(rows):
        raise ValueError(f"Only {paired}/{len(rows)} tasks have verified scores for both products")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--require-paired", action="store_true", help="Fail if any upstream task lacks either score"
    )
    args = parser.parse_args()
    rows = coverage(args.checkout, args.results)
    with args.output.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if args.require_paired:
        try:
            require_paired(rows)
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")
