import unittest

from livearena.scores import align, compare, score


class EvidenceTests(unittest.TestCase):
    def test_case_punctuation_and_repeated_words(self):
        self.assertEqual(align("Open, OPEN mail!", "open mail"), (3, 1))
        self.assertEqual(align("Open Mail", "open mail."), (2, 0))
        self.assertEqual(align("save draft", ""), (2, 2))
        self.assertEqual(align("send", "do not send"), (1, 2))

    def test_undo_does_not_erase_an_unwanted_action(self):
        self.assertFalse(
            score(
                {"clicks": ["Green"], "note": ""},
                {"clicks": ["Blue", "Green"], "note": ""},
            )
        )
        self.assertTrue(score({"clicks": [], "note": "hello"}, {"clicks": [], "note": "hello"}))
        self.assertFalse(score({"clicks": [], "note": "hello"}, {"clicks": [], "note": "Hello"}))

    def test_missing_measurement_is_not_a_failure(self):
        with self.assertRaises(ValueError):
            compare(["x", "y"], {"A": {"x": True}, "B": {"x": False}})
        with self.assertRaises(ValueError):
            compare(["x"], {"A": {"x": 1}})
        with self.assertRaises(ValueError):
            compare(["x", "x"], {"A": {"x": True}})

    def test_paired_outcomes(self):
        rows = compare(
            ["a", "b"],
            {"voice": {"a": False, "b": True}, "text": {"a": True, "b": True}},
        )
        self.assertEqual(rows["voice"], {"passed": 1, "total": 2, "failed": ["a"]})
