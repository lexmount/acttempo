"""Add a finished Glide run to a published MiniWoB++ study."""

import argparse
import json
from pathlib import Path

from livestage.cohort import add_glide

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("runs", type=Path, help="Folder with typed/ and audio/ records")
    p.add_argument("output", type=Path)
    p.add_argument("--build", required=True, help="Full Glide revision")
    a = p.parse_args()
    if a.output.exists():
        raise FileExistsError(f"Choose a new output file: {a.output}")
    study = add_glide(json.loads(a.study.read_bytes()), a.runs, a.build)
    a.output.write_text(json.dumps(study, sort_keys=True, allow_nan=False))
