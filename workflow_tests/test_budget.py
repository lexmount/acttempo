import hashlib
import json
import unittest
from unittest.mock import patch

from livestage import budget


def pin(data):
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return patch.dict(budget.BASELINES, {data["edition"]: digest})


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.mac = {
            "edition": "macosworld-1",
            "runs": {
                "freefall": {
                    "cutoff": {"status": "output_limit", "score": 0},
                    "already_done": {"status": "output_limit", "score": 100},
                    "denied": {"status": "denied", "score": 0},
                },
                "skydive": {"control": {"score": 0}},
            },
        }
        self.failure = {
            "profile": {"code": {"remote.py": budget.DESKTOP}},
            "status": "timeout",
            "score": 0,
        }

    def test_keeps_a_second_failure_and_restores_complete_original(self):
        with pin(self.mac):
            after = budget.combine(self.mac, {"cutoff": self.failure})
            self.assertEqual(after["runs"]["freefall"]["cutoff"]["status"], "timeout")
            self.assertEqual(budget.baseline(after), self.mac)
            after["runs"]["skydive"]["control"]["score"] = 100
            with self.assertRaises(ValueError):
                budget.baseline(after)

    def test_cannot_skip_misses_or_reselect_passes_and_denials(self):
        with pin(self.mac):
            for keys in ([], ["cutoff", "already_done"], ["cutoff", "denied"]):
                with self.subTest(keys=keys), self.assertRaises(ValueError):
                    budget.combine(self.mac, dict.fromkeys(keys, self.failure))

    def test_cannot_relabel_the_original_attempt(self):
        with pin(self.mac), self.assertRaises(ValueError):
            budget.combine(
                self.mac, {"cutoff": dict(self.failure, profile={"code": {"remote.py": "old"}})}
            )

    def test_audio_retries_do_not_replace_typed_results_or_change_the_transcript(self):
        first = {
            "result": {"status": "output_limit", "task": "click", "raw": None},
            "revision": "v1",
        }
        browser = {
            "edition": "standalone-1",
            "revisions": {"free": ["v1"]},
            "runs": {"free": {"audio": {"key": first}, "typed": {"key": {"result": {"raw": 1}}}}},
        }
        retry = {
            "result": {"status": "graded", "task": "click", "raw": 1},
            "revision": budget.BROWSER,
        }
        with pin(browser):
            updated = budget.combine(browser, {"key": retry})
            self.assertEqual(budget.baseline(updated), browser)
            retry["result"]["task"] = "another command"
            with self.assertRaises(ValueError):
                budget.combine(browser, {"key": retry})
