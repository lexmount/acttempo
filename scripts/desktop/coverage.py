"""Audit standalone desktop runs against the full English macOSWorld task set."""

import argparse
import csv
import json
from pathlib import Path

from livestage.desktop_overview import collect, flat, require_paired, rows


def coverage(checkout, root):
    return [flat(r) for r in rows(collect(checkout, root, Path(__file__).parent))]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    completeness = parser.add_mutually_exclusive_group()
    completeness.add_argument("--paired-subset", action="store_true", help="Check the published 217 tasks")
    completeness.add_argument(
        "--require-paired", action="store_true", help="Fail if any upstream task lacks either score"
    )
    parser.add_argument("--report", type=Path, help="Build the bilingual report in a new directory")
    args = parser.parse_args()
    data = collect(args.checkout, args.results, Path(__file__).parent)
    records = [flat(r) for r in rows(data)]
    with args.output.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    if args.paired_subset:
        from livestage.release import check_subset

        check_subset(records)
    if args.require_paired:
        try:
            require_paired(records)
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")

    if args.report:
        from tempfile import TemporaryDirectory

        from livestage.paired import build

        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "paired.json"
            source.write_text(json.dumps(data, sort_keys=True, allow_nan=False))
            build(source, args.report)
