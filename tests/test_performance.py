import unittest

from livearena.performance import distribution, timings


class Performance(unittest.TestCase):
    def test_empty_and_zero_are_distinct(self):
        self.assertIsNone(distribution([])["medianMs"])
        self.assertEqual(distribution([0])["medianMs"], 0)
        self.assertEqual(distribution([40, 10, 20, 30])["medianMs"], 25)
        self.assertEqual(distribution(range(1, 21))["p95Ms"], 19)
        for bad in [-1, float("inf"), float("nan"), True]:
            with self.assertRaises(ValueError):
                distribution([bad])

    def test_silence_requires_verified_stop_not_just_output(self):
        clips = [
            dict(sky_overlap=False, status=s, stop_ms=t)
            for s, t in [
                ("no verified overlap", None),
                ("matched", 1000),
                ("matched", 1200),
                ("no interrupt signal", None),
            ]
        ]
        pair = timings(dict(edition="fdb-acoustic-1", rows=clips))
        self.assertIsNone(pair["skydive"]["within1s"])
        self.assertEqual(pair["freefall"]["within1s"], 1)
        self.assertEqual(pair["freefall"]["overlap"], 3)
        self.assertEqual(pair["freefall"]["times"]["silence"]["medianMs"], 1100)

    def test_backchannels_and_failed_trials_do_not_count_as_fast_switches(self):
        outcomes = {
            k: dict(kind=kind, skydive=ok, freefall=ok)
            for k, kind, ok in [
                ("a", "barge_in", True),
                ("b", "backchannel", True),
                ("c", "barge_in", False),
            ]
        }
        rows = {
            k: dict(result=dict(onset=100, events=[[t, "Red"]], audio_s=1, frames=3, tools=2))
            for k, t in zip(outcomes, [470, 120, 110], strict=True)
        }
        results = timings(
            dict(edition="action-1", runs=dict(skydive=rows, freefall=rows), outcomes=outcomes)
        )
        self.assertEqual(results["freefall"]["usage"]["frames"], 9)
        self.assertEqual(results["skydive"]["times"]["switch"]["medianMs"], 370)
        self.assertIsNone(results["freefall"]["costUsd"])
        self.assertEqual(results["freefall"]["inputAudioReferenceUsd"], 0.001)
        self.assertNotIn("inputAudioReferenceUsd", results["skydive"])
        del rows["b"]["result"]["audio_s"]
        incomplete = timings(
            dict(edition="action-1", runs=dict(skydive=rows, freefall=rows), outcomes=outcomes)
        )
        self.assertNotIn("inputAudioReferenceUsd", incomplete["freefall"])

    def test_screenshot_only_is_excluded(self):
        rows = {
            "a": {"actions": [[0.1, "screen", ""]]},
            "b": {"actions": [[0.2, "screen", ""], [2, "click", ""]]},
        }
        stats = timings(dict(edition="macosworld-1", runs=dict(skydive=rows, freefall=rows)))
        self.assertEqual(stats["skydive"]["times"]["first"], distribution([2000]))

    def test_spoken_and_typed_samples_are_not_pooled(self):
        arms = {
            arm: {"task": {"result": {"elapsed_ms": ms}}}
            for arm, ms in [("audio", 800), ("typed", 200)]
        }
        values = timings(dict(edition="standalone-1", runs=dict(sky=arms, free=arms)))
        self.assertEqual(values["skydive"]["times"]["typed"]["medianMs"], 200)
        self.assertEqual(values["freefall"]["times"]["audio"]["medianMs"], 800)
