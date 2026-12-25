import json
import unittest
from collections import Counter
from copy import deepcopy

from livestage.games import GAMES, PAIRED, RESULTS, SOURCE
from livestage.studies import Study


class GameBenchTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(
            edition="game-bench-1",
            source=SOURCE,
            revision="ver_2f916896b8624ed7812dce2fba9616f0",
            product="Skydive (ChatGPT desktop app)",
            date="2026-12-23",
            language="zh",
            seed=1,
            rows=[
                dict(id=i, name=name, result="Gave up, 0% done")
                for i, (name, _) in enumerate(GAMES, 1)
            ],
        )

    def test_partial_progress_does_not_clear_a_game(self):
        rows = self.run["rows"]
        rows[27]["result"] = "3:59, 31 steps"
        rows[28]["result"] = "Gave up, 90% done"
        rows[-1]["result"] = "6:11, 324 steps"
        study = Study(json.dumps(self.run).encode())
        snapshot = study.snapshot()
        self.assertEqual(snapshot["points"], {"skydive": 4.9})
        samples = snapshot["samples"]
        self.assertEqual(sum(r["skydive"] for r in samples), 2)
        self.assertEqual(
            Counter(r["group"] for r in samples),
            dict(reflexes=10, control=10, multitasking=8, planning=12, aim=10),
        )
        self.assertEqual(samples[27], dict(group="multitasking", skydive=True))
        self.assertEqual(samples[28], dict(group="planning", skydive=False))
        home = next(study.pages(lambda en, zh: en))
        self.assertIn("2/50 (4.0%)", home["lead"])
        self.assertIn("4.9/100", home["lead"])

    def test_wrong_run_missing_duplicate_or_ungraded_games_are_rejected(self):
        for change in (
            lambda d: d.update(seed=True),
            lambda d: d.update(revision="old"),
            lambda d: d["rows"].pop(),
            lambda d: d["rows"].__setitem__(1, d["rows"][0]),
            lambda d: d["rows"][0].update(result="3:01, 2 steps"),
            lambda d: d["rows"][0].update(result="Gave up, 101% done"),
            lambda d: d["rows"][0].update(result="interrupted"),
        ):
            data = deepcopy(self.run)
            change(data)
            with self.assertRaises(ValueError):
                Study(json.dumps(data).encode())


class ProductComparisonTests(unittest.TestCase):
    def setUp(self):
        def run(result):
            return dict(rows=[dict(id=i, name=n, result=result) for i, (n, _) in enumerate(GAMES, 1)])

        self.data = dict(
            edition=PAIRED,
            source=SOURCE,
            results=RESULTS,
            seed=1,
            runs=dict(
                skydive=run("Gave up, 0% done"),
                freefall=run("Time up, 0% done"),
                glide=run("Time up, 10% done"),
            ),
        )
        self.data["runs"]["skydive"]["rows"][0]["result"] = "14.7 s, 15 steps"
        self.data["runs"]["glide"]["rows"][0]["result"] = "1:07, 20 steps"
        self.data["runs"]["glide"]["rows"][1]["result"] = "Gave up, 20% done"

    def test_each_product_keeps_its_own_clears_and_points(self):
        study = Study(json.dumps(self.data).encode())
        snapshot = study.snapshot()
        self.assertEqual(snapshot["points"], dict(skydive=2, freefall=0, glide=7))
        self.assertEqual(
            snapshot["samples"][0],
            dict(group="reflexes", skydive=True, freefall=False, glide=True),
        )
        for language in (lambda a, b: a, lambda a, b: b):
            home, tasks, *_ = study.pages(language)
            for text in ("1/50 (2.0%)", "0/50 (0.0%)", "7.0/100"):
                self.assertIn(text, home["lead"])
            self.assertIn("Lexmount", home["summary"])
            for name in ("Skydive", "Freefall", "Glide"):
                self.assertIn(name, tasks["inventory"])

    def test_missing_products_other_sources_and_incomplete_runs_are_rejected(self):
        for change in (
            lambda d: d["runs"].pop("glide"),
            lambda d: d["runs"].update(other=d["runs"]["glide"]),
            lambda d: d.update(seed=2),
            lambda d: d.update(results="https://example.com"),
            lambda d: d["runs"]["glide"]["rows"].pop(),
            lambda d: d["runs"]["freefall"]["rows"][3].update(result="Not played"),
            lambda d: d["runs"]["freefall"]["rows"][3].update(result="3:01, 2 steps"),
        ):
            data = deepcopy(self.data)
            change(data)
            with self.assertRaises(ValueError):
                Study(json.dumps(data).encode())


class LiveSessionTests(unittest.TestCase):
    def setUp(self):
        from livestage import games
        from livestage.game_live import runner_id

        self.data = dict(
            edition=games.LIVE,
            mode="test",
            product="Skydive",
            build="1002633",
            source=SOURCE,
            language="en",
            revision=games.REVISION,
            rules=games.RULES,
            runner=runner_id(),
            seed=1,
            video="a" * 64,
            rows=[
                dict(id=i, name=name, result=f"{i} / 50\n{name}\nEnd test\nTime up\n0% done")
                for i, (name, _) in enumerate(GAMES, 1)
            ],
        )
        self.data["rows"][0]["result"] = (
            "1 / 50\nMole Patrol\nEnd test\nPassed\nTime 31.4 s · Steps 15 · Misses 15"
        )
        self.data["rows"][1]["result"] = "2 / 50\nFruit Slicer\nEnd test\nGave up\n60% done"

    def test_live_outputs_distinguish_clears_progress_and_timeout(self):
        study = Study(json.dumps(self.data).encode())
        self.assertEqual(study.snapshot()["points"], {"skydive": 2.6})
        self.assertEqual(sum(r["skydive"] for r in study.samples()), 1)
        home, tasks, *_ = study.pages(lambda a, b: a)
        self.assertIn("1/50 (2.0%)", home["lead"])
        self.assertIn("English page", home["summary"])
        self.assertIn("Time up", tasks["inventory"])
        self.assertIn("Gave up", tasks["inventory"])

    def test_practice_wrong_game_missing_and_late_banners_cannot_score(self):
        for field, replacement in [
            ("End test", "Exit practice"),
            ("1 / 50", "2 / 50"),
            ("31.4 s", "3:01"),
            ("Passed", ""),
            ("Mole Patrol", "Snake"),
        ]:
            run = deepcopy(self.data)
            run["rows"][0]["result"] = run["rows"][0]["result"].replace(field, replacement)
            with self.assertRaises(ValueError):
                Study(json.dumps(run).encode())

    def test_completed_failures_replay_offline_and_corruption_stops_resume(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from livestage.game_live import digest, main

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "session.webm"
            video.write_bytes(b"recording")
            self.data["video"] = digest(video)
            for row in self.data["rows"]:
                (root / f"{row['id']:02}.txt").write_text(row["result"])
            (root / "games.json").write_text(json.dumps(self.data))
            (root / "session.sha256").write_text(digest(root/"games.json"))
            with (
                patch("sys.argv", ["games", tmp, "--skydive", "--worker", "missing"]),
                patch("builtins.print") as log,
            ):
                main()
                self.assertEqual(json.loads(log.call_args.args[0])["passed"], 1)
                video.write_bytes(b"wrong")
                with self.assertRaisesRegex(ValueError, "recording"):
                    main()
                video.write_bytes(b"recording")
                (root / "02.txt").write_text("Passed")
                with self.assertRaisesRegex(ValueError, "evidence"):
                    main()
