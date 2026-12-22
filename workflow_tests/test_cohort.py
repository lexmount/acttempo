import unittest
from pathlib import Path

from harness.record_io import canonical_json_sha256 as digest

import livearena
from livearena.browser_live import PIN
from livearena.cohort import pair, recordings


def example():
    html = dict(
        line.split("\t")
        for line in Path(livearena.__file__).with_name("miniwob.tsv").read_text().splitlines()
    )
    profiles = {}
    runs = {}
    versions = {"sky": "1" * 64, "free": "2" * 64}
    for participant in versions:
        profiles[participant] = {}
        runs[participant] = {}
        native = participant == "sky"
        for arm, inventory in [("typed", html), ("audio", recordings())]:
            config = dict(
                seed=1,
                suite=PIN,
                zoom=2,
                arm=arm,
                provider="skydive" if native else "freefall-responses",
                model=None if native else "test",
            )
            if native:
                config["build"] = "1002552"
                if arm == "audio":
                    config["scope"] = (
                        "37243b44acf1f0c4bccdebe04b98a3613d4804baaa93503bdb0c2d32214b21d2"
                    )
            profiles[participant][arm] = config
            group = {}
            for key, sha in inventory.items():
                r = dict(
                    done=native,
                    raw=-1 if native else None,
                    elapsed_ms=65000,
                    id=key,
                    arm=arm,
                    task=key,
                    reference=key,
                    model=config["model"],
                    approvals=[],
                    actions=[],
                    status="timeout",
                )
                rev = versions[participant]
                row = dict(revision=rev, result=r, binding=digest([rev, config, key, sha]))
                row["digest"] = digest(row)
                group[key] = row
            runs[participant][arm] = group
    return dict(
        edition="standalone-1",
        runs=runs,
        html=html,
        revisions={k: [v] for k, v in versions.items()},
        profiles=profiles,
    )


class CohortTests(unittest.TestCase):
    def test_all_failures_are_retained(self):
        rows = pair(example())
        self.assertEqual(len(rows), 260)
        self.assertTrue(all(r["sky"] == -1 and not r["done"] and r["free"] is None for r in rows))

    def test_no_selective_omission(self):
        d = example()
        del d["runs"]["free"]["typed"]["click-button"]
        with self.assertRaises(ValueError):
            pair(d)

    def test_valid_hash_but_mismatched_input(self):
        d = example()
        group = d["runs"]["sky"]["audio"]
        group["click-link"] = group["click-button"]
        with self.assertRaises(ValueError):
            pair(d)

    def test_edited_grade(self):
        d = example()
        d["runs"]["sky"]["typed"]["click-link"]["result"]["raw"] = 1
        with self.assertRaises(ValueError):
            pair(d)
