import unittest

from livearena.miniwob import same_page, simulation_confirm


class Navigation(unittest.TestCase):
    def test_same_document_links(self):
        path = "file:///fixtures/search.html"
        for suffix in ["", "#", "#result"]:
            self.assertTrue(same_page(path, path + suffix))
            self.assertTrue(simulation_confirm("confirm", path, path + suffix, 1, False))
        for suffix in ["?action=other", "/next.html", "x#", "?page=1#search"]:
            self.assertFalse(same_page(path, path + suffix))
        self.assertFalse(simulation_confirm("confirm", path, path + "#", 2, False))
        self.assertFalse(simulation_confirm("confirm", path, path + "#", 1, True))

    def test_token_limit_retains_failed_attempt_but_disconnect_retries(self):
        from livearena.miniwob import trial_status

        cap = (
            "provider error: OpenAI Responses: response.incomplete: {'reason': 'max_output_tokens'}"
        )
        self.assertEqual(trial_status([cap], False, "done"), "output_limit")
        self.assertEqual(trial_status([cap], True, "done"), "graded")
        with self.assertRaises(RuntimeError):
            trial_status([cap, "provider error: stream disconnected"], False, "timeout")
