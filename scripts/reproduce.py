"""Rebuild the bilingual reports and totals from the five published cohorts."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from livearena import acoustic_pair, action_report, budget, cohort, desktop_overview, paired

# The same cohort can be rebuilt across site commits that only change the UI.
EVIDENCE = {
    "standalone": "481638fd336f2f302b9eced21476a40c6bc6e6bef1c2c967e90f4e95db1959e6",
    "mac-desktop": "0c6ed53177b46d28f85edc0906c4ff05eb1af69dd6e884572e5897be856a1d6a",
    "actions": "fae07405dff5a330765bf34671718489b925b617c7f92f1649d4f50b137fe4c0",
    "fdb-action": "61bba536fdd34ea34c4bf7f8976bf9c59dcfc005abad42097c816f0593488212",
    "fdb-acoustic": "403d659cd223095f9f5a625fae4557c6f75553537d04e375b9eba31215038eed",
}


def totals(name, data):
    if name == "fdb-acoustic":
        rows = acoustic_pair.rows(data)
        if any(row["sky_active"] for row in rows):
            raise ValueError("Expected a silent Skydive cohort")
        return dict(
            trials=len(rows),
            metric="verified stops",
            skydive=None,
            freefall=sum(row["status"] == "matched" for row in rows),
            detected={
                p: sum(r[key] for r in rows)
                for p, key in (("skydive", "sky_active"), ("freefall", "free_active"))
            },
        )
    if name == "standalone":
        rows = cohort.pair(data)
    elif name == "mac-desktop":
        rows = [r for r in desktop_overview.rows(data) if r["done"]]
    else:
        rows = action_report.pair(data, "fdb" if name == "fdb-action" else "cekura")
    return dict(
        trials=len(rows),
        metric="passes",
        skydive=sum(r["sky"] == 1 for r in rows),
        freefall=sum(r["free"] == 1 for r in rows),
    )


def reproduce(site, output, *, baseline=False):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    inputs = EVIDENCE.copy()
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
                raise ValueError(f"Different study at {source}. Check the livearena-site revision.")
            summary[name] = dict(sha256=expected, **totals(name, json.loads(raw)))
            print(name, summary[name], flush=True)
        for name in summary:
            paired.build(site / "results" / (name + ".json"), stage / name)
            for lang in ("en", "zh"):
                copy = stage / name / lang / "paired.json"
                if hashlib.sha256(copy.read_bytes()).hexdigest() != inputs[name]:
                    raise ValueError(f"Changed report input for {name}/{lang}")
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", action="store_true", help="Verify the original 600-token cohorts")
    args = parser.parse_args()
    reproduce(args.site, args.output, baseline=args.baseline)
