import csv
import hashlib
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1] / "scripts" / "desktop"


class DesktopInputs(unittest.TestCase):
    def test_fixture_integrity(self):
        verify = runpy.run_path(str(DESKTOP / "inputs.py"))["verify_files"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = {"sample": hashlib.sha256(b"sample").hexdigest()}
            with self.assertRaises(FileNotFoundError):
                verify(root, expected)
            (root / "sample").write_bytes(b"sample")
            verify(root, expected)
            (root / "sample").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify(root, expected)

    def test_scheduled_trials_match_public_index(self):
        with (DESKTOP / "tasks.csv").open() as stream:
            tasks = list(csv.DictReader(stream))
        expected = {r["task_id"]: r["template"] for r in tasks}
        self.assertEqual(len(tasks), 217)
        self.assertEqual(Counter(expected.values()), {"base": 168, "workspace": 49})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts/desktop"
            scripts.mkdir(parents=True)
            for path in DESKTOP.glob("*.tsv"):
                shutil.copy(path, scripts)
            shutil.copy(DESKTOP / "run.sh", scripts)
            # Record the actual guest scheduler requests without starting Tart or a product.
            controller = root / ".venv/controller/bin/python"
            controller.parent.mkdir(parents=True)
            controller.write_text(
                '#!/bin/sh\ncase "$2" in */fresh.py) echo "$LIVESTAGE_CASE $LIVESTAGE_BASE";; esac\n'
            )
            controller.chmod(0o755)
            worker = root / ".venv/worker/bin/python"
            worker.parent.mkdir(parents=True)
            worker.symlink_to(controller)
            env = dict(PATH=os.defpath, LIVESTAGE_BASE="base", LIVESTAGE_WORKSPACE_BASE="workspace",
                       TART_HOME=tmp, LIVESTAGE_TART="tart", HOME=tmp)
            result = subprocess.check_output(
                ["sh", scripts / "run.sh", "checkout", root / "results", "ssh", "all", "both"],
                text=True, env=env,
            )
            self.assertCountEqual(result.splitlines(), [f"{k} {v}" for k, v in expected.items()] * 2)
