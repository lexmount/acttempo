"""Rebuild the bilingual reports and totals from the five published cohorts."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from acttempo import acoustic_pair, action_report, cohort, desktop_overview, paired

# The same cohort can be rebuilt across site commits that only change the UI.
EVIDENCE = {
    "standalone": "256ee439b13f4f302172397fcce932dc955a5eb4373964b626fa4dc51fe93c03",
    "mac-desktop": "67a6dc2670bf1fbc04f0c0cca0d1e5dcc003d5101f5b5d368af5b74401572f99",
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


def reproduce(site, output):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = {}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        for name, expected in EVIDENCE.items():
            source = site / "results" / (name + ".json")
            raw = source.read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError(f"Different study at {source}. Check the acttempo-site revision.")
            summary[name] = dict(sha256=expected, **totals(name, json.loads(raw)))
            print(name, summary[name], flush=True)
        for name in summary:
            paired.build(site / "results" / (name + ".json"), stage / name)
            for lang in ("en", "zh"):
                copy = stage / name / lang / "paired.json"
                if hashlib.sha256(copy.read_bytes()).hexdigest() != EVIDENCE[name]:
                    raise ValueError(f"Changed report input for {name}/{lang}")
        (stage / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reproduce(args.site, args.output)
