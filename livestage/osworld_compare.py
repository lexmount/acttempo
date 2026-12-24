"""Verify live trials and write a private synchronized player next to the clips."""

import argparse
import json
import os
from pathlib import Path
from statistics import fmean

from livestage.osworld import pending
from livestage.osworld_results import PRODUCTS, public_trial, validate


def compare(root, ids, baseline=None):
    plan = json.loads((root / "plan.json").read_bytes())
    runs = root / "live-runs"
    for product in PRODUCTS:
        missing = pending(plan, runs, product, ids)
        if missing:
            raise ValueError(f"Missing {product} trials: {missing}")
    previous = {}
    if baseline:
        data = json.loads(baseline.read_bytes())
        validate(data)
        previous = {row["id"]: row for row in data["rows"]}
    rows = []
    pairs = []
    for uid in ids:
        row = {"id": uid}
        clips = []
        for product in PRODUCTS:
            folder = runs / product / uid
            record = json.loads((folder / "result.json").read_bytes())
            trace = folder / record["trace"]
            trial = public_trial(record, json.loads((trace / "steps.json").read_bytes()))
            if product == "freefall":
                for field in ("grabs", "kept"):
                    trial[field] = sum(item[field] for item in record["observations"])
            row[product] = trial
            if previous:
                trial["previous"] = previous[uid][product]
            clips.append(
                [
                    dict(
                        src=(trace / clip["file"]).relative_to(root).as_posix(),
                        offset=clip["offset"],
                        seconds=clip["seconds"],
                    )
                    for clip in record["recordings"]
                ]
            )
            trial["frames"] = sum(clip["frames"] for clip in record["recordings"])
        for phase in range(max(map(len, clips))):
            pairs.append(
                dict(
                    id=uid,
                    phase=phase + 1,
                    clips=[c[phase] if len(c) > phase else None for c in clips],
                )
            )
        rows.append(row)
    report = dict(rows=rows, mean={p: fmean(row[p]["score"] for row in rows) for p in PRODUCTS})
    if previous:
        report["previous_mean"] = {
            p: fmean(row[p]["previous"]["score"] for row in rows) for p in PRODUCTS
        }
    return report, pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--baseline", type=Path, help="Published osworld-v21.json")
    args = parser.parse_args()
    os.umask(0o077)
    report, pairs = compare(args.root, args.ids, args.baseline)
    template = Path(__file__).with_suffix(".html").read_text()
    payload = json.dumps(dict(report=report, pairs=pairs), allow_nan=False).replace("<", r"\u003c")
    (args.root / "comparison.html").write_text(template.replace("__TRIALS__", payload))
    (args.root / "comparison.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(args.root / "comparison.html", report["mean"])


if __name__ == "__main__":
    main()
