"""Add a finished Glide run to a published MiniWoB++ or interruption study."""

import argparse
import json
from pathlib import Path

from livestage import action_report, cohort

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("runs", type=Path, help="Glide records, in typed/ and audio/ for MiniWoB++")
    p.add_argument("output", type=Path)
    p.add_argument("--build", required=True, help="Full Glide revision")
    a = p.parse_args()
    if a.output.exists():
        raise FileExistsError(f"Choose a new output file: {a.output}")
    study = json.loads(a.study.read_bytes())
    add = cohort.add_glide if study["edition"] == "standalone-1" else action_report.add_glide
    study = add(study, a.runs, a.build)
    a.output.write_text(json.dumps(study, sort_keys=True, allow_nan=False))
