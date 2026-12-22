"""Inject an early native stop on a dedicated Mac and verify a cached failed grade."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout", type=Path)
parser.add_argument("worker", type=Path)
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    result = root / "results"
    env = dict(PATH=os.defpath, HOME=str(Path.home()), TMPDIR=tmp)
    cmd = [
        sys.executable,
        "-I",
        "-m",
        "livestage.browser_live",
        str(args.checkout),
        str(result),
        "--task",
        "click-checkboxes-large",
        "--skydive",
        "--worker",
    ]
    with subprocess.Popen(
        cmd + [str(args.worker)], env=env, stdout=subprocess.PIPE, text=True
    ) as proc:
        for _ in range(450):
            markers = list(root.glob("*/skydive.active"))
            if markers or proc.poll() is not None:
                break
            time.sleep(0.1)
        if len(markers) != 1:
            raise RuntimeError("Native activation not observed")
        (launcher,) = root.glob("*/launcher")
        time.sleep(0.75)
        subprocess.run([launcher, "stop"], env=env, check=True, timeout=10)
        line = proc.communicate(timeout=100)[0]
        if proc.returncode or markers[0].exists():
            raise RuntimeError("Native trial failed to clean up")
    path = result / "skydive/typed/click-checkboxes-large.json"
    evidence = path.read_bytes()
    grade = json.loads(evidence)["result"]
    if not grade["done"] or not grade["raw"] <= 0:
        raise RuntimeError("Expected a terminal failed grade")
    replay = subprocess.check_output(cmd + [str(root / "absent")], env=env, text=True, timeout=25)
    if replay != line or path.read_bytes() != evidence:
        raise RuntimeError("Failed grade was not reused")
    print(json.dumps(grade))
