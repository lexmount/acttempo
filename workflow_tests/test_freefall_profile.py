import unittest
from types import SimpleNamespace

from livestage.freefall_mac import command
from livestage.freefall_profile import DUPLEX, LIVE
from livestage.interruption import versions
from livestage.playback import acoustic_stop


class FreefallTrial(unittest.TestCase):
    def test_only_sustained_silence_after_overlap_counts(self):
        def latency(active, end=180):
            return acoustic_stop([(i / 100, float(active(i)), "") for i in range(end)], 1)

        self.assertIsNone(latency(lambda i: i < 99))
        self.assertIsNone(latency(lambda i: 101 <= i < 130))
        self.assertIsNone(latency(lambda i: i < 130, 150))
        self.assertEqual(latency(lambda i: i < 101 or 120 <= i < 130), 300)

    def test_provider_and_suite_separate_cached_results(self):
        profiles = [
            versions("freefall", suite, route=route)[0]
            for route in (LIVE, DUPLEX)
            for suite in ("fdb", "cekura")
        ]
        self.assertEqual(len({(p["live"], p["dataset"]) for p in profiles}), 4)
        for product, route in [("freefall", "bad"), ("skydive", LIVE)]:
            with self.assertRaises(ValueError):
                versions(product, route=route)

    def test_gesture_and_unsupported_system_shortcut(self):
        def convert(verb, **args):
            return command(SimpleNamespace(verb=verb, args=args))

        self.assertEqual(convert("drag", x1=50, y1=10, x2=130, y2=85), "drag 50 10 130 85")
        self.assertEqual(convert("click", button="right", count=1, x=42, y=8), "right 42 8")
        self.assertIsNone(convert("press", keys=["cmd", "q"]))

    def test_interrupted_transport_never_becomes_a_task_score(self):
        from livestage.freefall_profile import terminal_outcome

        for error in ["HTTP 429", "timeout", "invalid API key", "network failure"]:
            with self.assertRaises(RuntimeError):
                terminal_outcome(error)
        self.assertEqual(terminal_outcome("the planner returned no text"), "empty_response")
        self.assertEqual(terminal_outcome("response.incomplete: max_output_tokens"), "output_limit")
