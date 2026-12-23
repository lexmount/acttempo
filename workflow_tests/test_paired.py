import unittest

from livestage.paired import counts, validate


def example():
    return [
        dict(
            id="button-delay" if i == 129 else f"task-{i}",
            arm=arm,
            prompt="Select A",
            sky_prompt="Select A",
            heard="Select A",
            sky=1,
            free=0.9,
            done=True,
            status="graded",
            confirmations=0,
            clicks=[],
            actions=[],
            loads=1,
            audio="a" * 64 if arm == "audio" else None,
            sky_ms=200,
            free_ms=100,
            previous=False,
            retry="none",
        )
        for arm in ("typed", "audio")
        for i in range(130)
    ]


class PairedTests(unittest.TestCase):
    def test_partial_credit_and_unfinished_trials(self):
        rows = example()
        rows[0].update(free=1, retry="confirmation")
        rows[1].update(sky=-1, free=1, previous=True)
        rows[2].update(sky=0, free=0, done=False, status="max_turns")
        validate(rows)
        self.assertEqual(counts(rows[:130]), [1, 127, 1, 1])

    def test_invalid_pairs_block_publication(self):
        for change in [
            dict(arm="typed"),
            dict(id="task-1"),
            dict(status="error"),
            dict(free=float("nan")),
            dict(sky=True),
            dict(done=False, free=1),
            dict(sky_prompt="Select B"),
            dict(prompt="Other", sky_prompt="Other"),
            dict(audio=None),
            dict(id="../index"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                rows = example()
                rows[130].update(change)
                validate(rows)

    def test_report_can_be_browsed_offline_in_both_languages(self):
        import json
        import tempfile
        from pathlib import Path

        from bs4 import BeautifulSoup

        from livestage.paired import build

        rows = example()
        rows[0].update(free=0.99999, actions=[[1, "<untrusted>"]])
        rows[130].update(free=1, retry="confirmation")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "pairs.json"
            source.write_text(json.dumps(rows))
            out = Path(tmp) / "report"
            build(source, out)
            for lang in ("en", "zh"):
                d = out / lang
                tasks = BeautifulSoup((d / "tasks.html").read_text(), "html.parser")
                self.assertTrue(tasks.select_one("head title"))
                self.assertTrue(tasks.select_one("meta[name=viewport]"))
                for tag in tasks.select("link[rel=stylesheet],script[src]"):
                    self.assertTrue((d / tag.get("href", tag.get("src"))).is_file())
                self.assertTrue(tasks.select_one("script[src]"))
                self.assertTrue(tasks.select_one("link[rel=stylesheet]"))
                self.assertEqual(len(tasks.select("[data-explorer-row]")), 260)
                self.assertIn("0.99999", tasks.get_text())
                home = tasks.select_one('footer a[href="https://livestage.lexmount.io/"]')
                self.assertIsNotNone(home)
                self.assertIn("LiveStage", home.text)
                for tag in tasks.select("a[href]"):
                    if tag is home:
                        continue
                    self.assertTrue((d / tag["href"]).is_file(), tag)
                self.assertIn("&lt;untrusted&gt;", (d / "typed-task-0.html").read_text())
                self.assertEqual((d / "paired.json").read_bytes(), source.read_bytes())


class BreakdownTest(unittest.TestCase):
    def test_comparable_latency_and_full_inventory(self):
        from bs4 import BeautifulSoup

        from livestage.paired import breakdown, timing

        rows = example()[:3]
        rows[0].update(free=1, free_ms=4500)
        rows[1].update(free_ms=98000)
        t = lambda en, zh: en
        html = BeautifulSoup(timing(rows, t) + breakdown(rows, t), "html.parser")
        self.assertEqual([a.text for a in html.select("details a")], [r["id"] for r in rows])
        self.assertEqual(
            [c.text for c in html.select("table")[0].select("tr")[-1].select("td")][-3:],
            ["4.50"] * 3,
        )
