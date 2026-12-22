import unittest

from livearena.tracks import paired_tasks, pause_split, task_rate


class TrackTests(unittest.TestCase):
    def test_speech_activity_cannot_stand_in_for_an_endpoint(self):
        events = [("start", 0.1), ("end", 2.3)]
        self.assertFalse(pause_split(events, [(0, 1)]))
        self.assertTrue(pause_split(events, [(1, 1.1), (2, 2.5)]))
        for invalid in ([], [("start", 0.5)], [("end", 1)], [("start", 2), ("end", 1)]):
            with self.assertRaises(ValueError):
                pause_split(invalid, [(0, 1)])

    def test_terminal_reward_overrides_agent_claim(self):
        a = dict(id="a", reference="Click X", arm="typed", done=True, reward=1, status="stopped")
        b = dict(a, arm="audio", done=False, reward=0, status="done")
        self.assertEqual(paired_tasks(["a"], [a, b])["audio"]["passed"], 0)
        self.assertEqual(paired_tasks(["a"], [a, b])["typed"]["passed"], 1)
        for rows in (
            [a],
            [a, a, b],
            [a, dict(b, reference="Click Y")],
            [a, dict(b, reward=1)],
            [a, dict(b, reward=float("nan"))],
        ):
            with self.assertRaises(ValueError):
                paired_tasks(["a"], rows)

    def test_each_task_gets_one_vote(self):
        self.assertEqual(task_rate([("a", 1, True), ("a", 2, True), ("b", 1, False)]), 0.5)
        for rows in ([], [("a", 1, False), ("a", 1, True)], [("a", 1, None)]):
            with self.assertRaises(ValueError):
                task_rate(rows)
