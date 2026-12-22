import unittest

from livestage.fixture import CASES, MODES, evaluate


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "id": f"{key}-0",
                "case": key,
                "reference": text,
                "mode": mode,
                "started": True,
                "clicks": clicks,
                "note": "hello" if key == "draft" else "",
            }
            for key, (text, clicks) in CASES.items()
            for mode in MODES
        ]

    def test_ignore_claimed_success_after_a_wrong_click(self):
        row = next(r for r in self.rows if r["case"] == "correction" and r["mode"] == "ptt")
        row.update(status="done", clicks=["Blue", "Green"])
        self.assertEqual(evaluate(self.rows, 1)["ptt"]["failed"], ["correction-0"])

    def test_fail_closed_for_missing_or_repeated_observations(self):
        for rows in (self.rows[1:], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                evaluate(rows, 1)

    def test_ignored_request_counts_as_a_miss(self):
        self.rows[0].update(started=False, clicks=[])
        self.assertEqual(evaluate(self.rows, 1)["typed"]["passed"], 6)
