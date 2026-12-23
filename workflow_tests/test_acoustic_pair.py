import unittest

from livestage.acoustic_pair import app_levels, inventory, rows, sections


class AcousticPairTests(unittest.TestCase):
    def test_silence_is_not_instant_interruption(self):
        record = dict(
            begin=10,
            end=12,
            duration=2,
            onset=1,
            blocks=[[i / 100, 0.01, 0] for i in range(-30, 490)],
            output_active=False,
            overlap=False,
        )
        self.assertEqual(app_levels(record, 2, 1), (False, False))
        record["blocks"][129][2] = 0.05
        record["output_active"] = True
        self.assertEqual(app_levels(record, 2, 1), (True, False))
        record["blocks"][130][2] = 0.05
        with self.assertRaises(ValueError):
            app_levels(record, 2, 1)
        record["overlap"] = True
        self.assertEqual(app_levels(record, 2, 1), (True, True))
        record["blocks"].pop(128)
        with self.assertRaises(ValueError):
            app_levels(record, 2, 1)

    def test_distinct_complete_inputs_and_conditional_timing(self):
        manifest = inventory()
        items = []
        for suite in ("user_interruption", "synthetic_user_interruption"):
            for i in range(1, 201):
                sha, onset = manifest[f"{suite}/{i}"]
                items.append(
                    dict(
                        arm=suite,
                        id=str(i),
                        sha=sha,
                        onset=onset,
                        sky_active=False,
                        sky_overlap=False,
                        free_active=True,
                        sky_trace="a" * 64,
                        free_trace="b" * 64,
                        status="no verified overlap",
                        stop_ms=None,
                        signal_ms=None,
                    )
                )
        self.assertEqual(len(rows(dict(rows=items))), 400)
        for item in items[:2]:
            item.update(status="matched", stop_ms=725, signal_ms=725)
        for language, expected in enumerate(["2 stops", "2 次停声符合判定条件"]):
            overview = next(sections(items, lambda *words: words[language], "new cohort"))
            self.assertIn(expected, overview["lead"])
            self.assertIn("725", overview["lead"])
            self.assertNotIn("lighthouse", overview["findings"])
        for bad in (
            items[:-1],
            items + [items[0]],
            [dict(items[0], stop_ms=0), *items[1:]],
            [dict(items[0], sha=items[1]["sha"]), *items[1:]],
        ):
            with self.assertRaises(ValueError):
                rows(dict(rows=bad))
