"""Run only the uncredited Freefall cutoffs from the published desktop or browser study."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from livestage import budget, cohort, desktop_overview

ROOT = Path(__file__).resolve().parents[1]


def run(args):
    desktop = args.study == "mac-desktop"
    data = budget.baseline(
        json.loads((args.site / "results" / (args.study + ".json")).read_bytes())
    )
    keys = budget.selected(data)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    records = {}
    if desktop:
        # Seed only the untouched records. run.sh skips them and verifies the entire suite.
        for suite, inventory in sorted(
            data["inventories"].items(), key=lambda item: item[0] != "workspace"
        ):
            folder = out / "desktop" / suite
            ids = [Path(line.split()[0]).stem for line in inventory.splitlines()]
            if not keys.keys() & set(ids):
                continue
            for key in ids:
                path = folder / "freefall" / (key + ".json")
                if key in keys:
                    records[key] = path
                elif not args.collect and not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(budget.trials(data)[key]))
            if not args.collect:
                subprocess.run(
                    [
                        "sh",
                        ROOT / "scripts/desktop/run.sh",
                        args.checkout,
                        folder,
                        args.ssh.resolve(),
                        suite,
                        "freefall",
                    ],
                    env={**os.environ, "LIVESTAGE_FRESH": "1", "LIVESTAGE_CASE": ""},
                    check=True,
                )
    else:
        for key in keys:
            records[key] = out / "mini/audio" / (key + ".json")
            if not args.collect:
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-m",
                        "livestage.browser_live",
                        args.checkout,
                        out / "mini",
                        "--worker",
                        ROOT / ".venv/worker/bin/python",
                        "--model",
                        data["profiles"]["free"]["audio"]["model"],
                        "--audio",
                        args.audio,
                        "--task",
                        key,
                    ],
                    check=True,
                )
    result = budget.combine(data, {key: json.loads(p.read_bytes()) for key, p in records.items()})
    (desktop_overview.rows if desktop else cohort.pair)(result)
    (out / (args.study + ".json")).write_text(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=["mac-desktop", "standalone"])
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--ssh", type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument(
        "--collect", action="store_true", help="Only verify and assemble saved retries"
    )
    args = parser.parse_args()
    if not args.collect and not (
        args.checkout and (args.ssh if args.study == "mac-desktop" else args.audio)
    ):
        parser.error("Live runs require --checkout and either --ssh (Mac) or --audio (browser)")
    run(args)
