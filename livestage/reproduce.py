"""Rebuild the bilingual reports and totals from the published studies."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from statistics import fmean

from . import budget, paired
from .studies import Study

# The same cohort can be rebuilt across site commits that only change the UI.
EVIDENCE = {
    "standalone": "2e59dd14880e330f53747449f84be24f1ef3afdc5f823e8549702dedc6abb874",
    "mac-desktop": "0c6ed53177b46d28f85edc0906c4ff05eb1af69dd6e884572e5897be856a1d6a",
    "actions": "10b6241efa4c665f9982e81ffa83fa0310749305fd8172b3e4f7632589872de1",
    "fdb-action": "d961c83a792d5d85c57099d672d058d9600de81bf9895a62a1268e556a88a6d2",
    "fdb-acoustic": "403d659cd223095f9f5a625fae4557c6f75553537d04e375b9eba31215038eed",
}


def totals(study):
    rows = list(study.samples())
    if study.kind == "games":
        points = study.snapshot()["points"]
        return dict(trials=len(rows), metric="passes",
                    **{p: sum(r[p] for r in rows) for p in points}, points=points)
    if study.kind == "ubuntu":
        return dict(trials=len(rows),metric="mean score",
                    skydive=fmean(r["skydive"] for r in rows),freefall=fmean(r["freefall"] for r in rows))
    if study.kind == "playback":
        return dict(
            trials=len(rows),
            metric="verified stops",
            skydive=None,
            freefall=sum(r["status"] == "matched" for r in study.rows),
            detected={p: sum(r[p] for r in rows) for p in ("skydive", "freefall")},
        )
    products = ("skydive", "freefall") + (("glide",) if "glide" in rows[0] else ())
    return dict(trials=len(rows), metric="passes", **{p: sum(r[p] for r in rows) for p in products})


def reproduce(site, output, *, baseline=False):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    inputs = EVIDENCE.copy()
    # Earlier site revisions predate the Game Bench publication.
    metadata = site / "reports/metadata.json"
    if not baseline and (
        (site / "results/game-bench.json").exists()
        or (metadata.exists() and "game-bench" in json.loads(metadata.read_bytes())["reports"])
    ):
        original = "075eacea652b77806d89a0c884672a7437e7dd2dbb16073d88101f3e2e5ba7b2"
        revised = "06ddfd5d4dc4b9473b0fc42f2d33d43a043b1973df362f7d93ff0e7ee0d74317"
        study = site / "results/game-bench.json"
        inputs["game-bench"] = original if hashlib.sha256(study.read_bytes()).hexdigest() == original else revised
    if not baseline and (
        (site / "results/osworld-v21.json").exists()
        or (metadata.exists() and "osworld-v21" in json.loads(metadata.read_bytes())["reports"])
    ):
        original = "2627b369cdb10a58987b4f0e5830432679c6411d039f6cd0f320162142dac1ff"
        revised = "95556ed0c60202915095c173b4f556065e84e7bf8576e4f9e35e4e9a34ca68a0"
        study = site / "results/osworld-v21.json"
        inputs["osworld-v21"] = original if hashlib.sha256(study.read_bytes()).hexdigest() == original else revised
    if baseline:
        inputs["mac-desktop"] = budget.BASELINES["macosworld-1"]
        inputs["standalone"] = budget.BASELINES["standalone-1"]
    summary = {}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        for name, expected in inputs.items():
            source = site / "results" / (name + ".json")
            raw = source.read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"Different study at {source}. Check the livestage-site revision.")
            summary[name] = dict(sha256=expected, **totals(Study(raw)))
            print(name, summary[name], flush=True)
        for name in summary:
            paired.build(site / "results" / (name + ".json"), stage / name)
            for lang in ("en", "zh"):
                copy = stage / name / lang / "paired.json"
                if hashlib.sha256(copy.read_bytes()).hexdigest() != inputs[name]:
                    raise ValueError(f"Changed report input for {name}/{lang}")
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--baseline", action="store_true", help="Verify the original 600-token cohorts"
    )
    args = parser.parse_args()
    reproduce(args.site, args.output, baseline=args.baseline)


if __name__ == "__main__":
    main()
