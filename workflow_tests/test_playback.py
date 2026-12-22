import unittest

from livearena.playback import inventory, measure, summary


def sample():
    return dict(
        seconds=2,
        maxLag=0.01,
        frames=[[n / 100, 0.2 if n < 125 else 0, ""] for n in range(500)],
        responses=[[1.23, "interrupted"]],
    )


class PlaybackTests(unittest.TestCase):
    def test_measure_output_not_signal(self):
        self.assertEqual(measure(sample(), 1), dict(status="matched", stop_ms=250, signal_ms=230))

    def test_silence_without_signal_and_signal_without_overlap(self):
        row = sample()
        row["responses"] = []
        self.assertEqual(measure(row, 1)["status"], "no interrupt signal")
        self.assertEqual(measure(sample(), 1.6)["status"], "no verified overlap")
        row["responses"] = [[1.6, "interrupted"]]
        self.assertEqual(measure(row, 1)["status"], "unmatched signal")

    def test_dropouts_and_truncation(self):
        for field, value in [
            ("maxLag", 3),
            ("frames", sample()["frames"][:240]),
            ("frames", sample()["frames"][50:]),
        ]:
            with self.assertRaises(ValueError):
                measure({**sample(), field: value}, 1)
        row = sample()
        row["frames"][70][2] = "overflow"
        with self.assertRaises(ValueError):
            measure(row, 1)

    def test_no_duplicate_trials_or_zero_imputation(self):
        rows = [dict(id="a", status="matched", stop_ms=450), dict(id="b", status="control")]
        self.assertEqual(summary(rows)["median_ms"], 450)
        with self.assertRaises(ValueError):
            summary(rows + rows)
        self.assertEqual(sum(start is not None for _, start in inventory().values()), 400)

    def test_reversed_device_clock_is_not_a_valid_stop(self):
        row = sample()
        row["frames"][125][0] = 1.238
        with self.assertRaises(ValueError):
            measure(row, 1)

    def test_missing_blocks_cannot_advance_stop(self):
        for missing in (1, 3):
            row = sample()
            del row["frames"][125 - missing : 125]
            with self.assertRaises(ValueError):
                measure(row, 1)

    def test_exact_quiet_tail_counts_the_last_captured_block(self):
        row = sample()
        row["frames"] = [[n / 100, 0.1 if n < 475 else 0, ""] for n in range(500)]
        row["responses"] = [[4.75, "interrupted"]]
        self.assertEqual(measure(row, 1.9)["status"], "matched")
        row["frames"].pop()
        self.assertEqual(measure(row, 1.9)["status"], "unmatched signal")
