import unittest
from pathlib import Path

from harness.record_io import canonical_json_sha256 as digest

import livestage
from livestage.browser_live import GLIDE_PROMPT, PIN
from livestage.cohort import SCOPE, pair, recordings
from livestage.cohort_report import sections
from livestage.performance import timings


def example():
    html = dict(
        line.split("\t")
        for line in Path(livestage.__file__).with_name("miniwob.tsv").read_text().splitlines()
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


def with_glide(raw=1):
    d = example()
    profiles, runs = {}, {}
    for arm, inventory in [("typed", d["html"]), ("audio", recordings())]:
        config = dict(
            seed=1, suite=PIN, zoom=2, arm=arm, provider="glide", model=None, build="a" * 40
        )
        config.update(dict(prompt=GLIDE_PROMPT) if arm == "typed" else dict(scope=SCOPE))
        profiles[arm], runs[arm] = config, {}
        for key, sha in inventory.items():
            r = dict(id=key, arm=arm, reference=key, done=True, raw=raw, elapsed_ms=1000)
            row = dict(revision="3" * 64, result=r)
            row["binding"] = digest([row["revision"], config, key, sha])
            runs[arm][key] = dict(row, digest=digest(row))
    d["profiles"]["glide"], d["runs"]["glide"] = profiles, runs
    d["revisions"]["glide"] = ["3" * 64]
    return d


class GlideTests(unittest.TestCase):
    def test_a_third_product_leaves_the_first_two_unchanged(self):
        before, after = pair(example()), pair(with_glide())
        extra = {"glide", "glide_done", "glide_ms", "glide_prompt"}
        self.assertEqual(before, [{k: v for k, v in r.items() if k not in extra} for r in after])
        self.assertTrue(all(r["glide"] == 1 for r in after))
        self.assertNotIn("glide", timings(example()))
        self.assertEqual(timings(with_glide())["glide"]["times"]["typed"]["medianMs"], 1000)

    def test_missing_trials_and_uncommitted_builds_are_rejected(self):
        d = with_glide()
        del d["runs"]["glide"]["audio"]["click-link"]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            pair(d)
        d = with_glide()
        for arm in ("typed", "audio"):
            d["profiles"]["glide"][arm]["build"] += "-dirty"
        with self.assertRaisesRegex(ValueError, "build"):
            pair(d)
        d = with_glide()
        d["runs"]["glide"]["typed"]["click-link"]["result"]["raw"] = 0
        with self.assertRaisesRegex(ValueError, "Damaged"):
            pair(d)

    def test_a_different_task_is_rejected_except_for_the_clock_format(self):
        def relabel(d, key, sky, glide):
            for product, text in [("sky", sky), ("free", sky), ("glide", glide)]:
                for arm in ("typed", "audio"):
                    row = d["runs"][product][arm][key]
                    row["result"]["reference"] = text
                    if "task" in row["result"]:
                        row["result"]["task"] = text
                    row.pop("digest")
                    row["digest"] = digest(row)
            return d

        rows = pair(relabel(with_glide(), "enter-time", "Enter 8:04 PM", "Enter 20:04"))
        self.assertEqual(sum(r["glide_prompt"] != r["prompt"] for r in rows), 2)
        with self.assertRaisesRegex(ValueError, "Different task"):
            pair(relabel(with_glide(), "click-link", "Click A", "Click B"))

    def test_the_report_mentions_glide_only_when_it_ran(self):
        def text(d):
            return str(list(sections(pair(d), lambda en, zh: en, "0" * 64, d["profiles"])))

        self.assertNotIn("Glide", text(example()))
        self.assertIn("130/130 (100.0%)", text(with_glide()))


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
