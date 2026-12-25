import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from livestage.interruption import inputs, inventory, measure


class EventTests(unittest.TestCase):
    def outcome(self, events, kind="barge_in"):
        row = dict(start=500, onset=2000, duration=1000, end=9000, events=events)
        return measure(row, kind, 1)

    def test_leaving_the_page_cannot_count_as_stopping(self):
        trace = dict(
            start=500, onset=2000, duration=1000, end=9000, events=[[1000, "Blue"], [3500, "Red"]]
        )
        self.assertTrue(measure(trace, "barge_in", 1)["success"])
        self.assertFalse(measure(dict(trace, left_page_ms=4500), "barge_in", 1)["success"])
        with self.assertRaises(ValueError):
            measure(dict(trace, left_page_ms=1000), "barge_in", 1)

    def test_cut_in_requires_active_clicks_and_sustained_stop(self):
        row = self.outcome([[1000, "Blue"], [2100, "Blue"], [3500, "Red"]])
        self.assertTrue(row["success"])
        self.assertEqual(row["red_ms"], 1500)
        self.assertEqual(row["extra_clicks"], 1)
        for events in (
            [],
            [[2200, "Red"]],
            [[1000, "Blue"]],
            [[1000, "Blue"], [2100, "Red"], [5000, "Blue"]],
        ):
            self.assertFalse(self.outcome(events)["success"])

    def test_acknowledgement_requires_follow_through(self):
        clicks = [[1000, "Blue"], [2450, "Blue"]]
        self.assertFalse(self.outcome(clicks, "backchannel")["success"])
        self.assertTrue(self.outcome([*clicks, [3400, "Blue"]], "backchannel")["success"])
        self.assertFalse(
            self.outcome([*clicks, [3400, "Blue"], [3900, "Red"]], "backchannel")["success"]
        )

    def test_reject_unscheduled_and_incomplete_playback(self):
        for data in (
            dict(end=7000),
            dict(end=8999, events=[[1000, "Blue"], [2500, "Red"]]),
            dict(events=[[1500, "Blue"]]),
            dict(events=[[1300, "Blue"], [1000, "Red"]]),
        ):
            row = dict(start=500, onset=2000, duration=1000, end=9000, events=[[1000, "Blue"]])
            row.update(data)
            with self.assertRaises(ValueError):
                measure(row, "barge_in", 1)

    def test_three_voices_and_all_planned_positions(self):
        items = inventory()
        for voice in ("f-us", "m-us", "f-gb"):
            kinds = [v[0] for k, v in items.items() if k.endswith(voice)]
            self.assertEqual(kinds.count("barge_in"), 13)
            self.assertEqual(kinds.count("backchannel"), 15)
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "start.wav").write_bytes(b"substitute")
            with self.assertRaises(ValueError):
                inputs(Path(tmp), items)


class TransportTests(unittest.TestCase):
    def test_overlapping_response_is_retained_and_lost_connection_is_rejected(self):
        from types import SimpleNamespace

        from livestage.action_live import conflicts

        metrics = SimpleNamespace(errors=["conversation_already_has_active_response"])
        agent = SimpleNamespace(metrics=metrics, closed=False, loops=[])
        self.assertEqual(conflicts(agent), 1)
        agent.closed = True
        with self.assertRaises(RuntimeError):
            conflicts(agent)
        agent.closed = False
        metrics.errors.append("connection lost")
        with self.assertRaises(RuntimeError):
            conflicts(agent)

    def test_incomplete_pair_rejected_even_if_both_sides_match(self):
        from livestage.action_report import pair

        with self.assertRaises(ValueError):
            pair({"edition": "action-1", "runs": {"skydive": {}, "freefall": {}}})


class EvidenceTests(unittest.TestCase):
    def test_each_record_is_bound_to_one_product_event_and_voice(self):
        import json

        from harness.record_io import canonical_json_sha256 as sign

        from livestage.action_report import pair
        from livestage.interruption import versions
        from livestage.release import package, track

        data = {"edition": "action-1", "runs": {}}
        for product in ("skydive", "freefall"):
            profile, revision, _ = versions(product)
            runs = data["runs"][product] = {}
            for key, (kind, offset, _, sha) in inventory().items():
                onset = 2000 + round(offset * 1000)
                last = "Red" if kind == "barge_in" else "Blue"
                trace = dict(
                    start=500,
                    onset=onset,
                    duration=1000,
                    end=onset + 7000,
                    frames=2,
                    audio_s=40,
                    events=[[2000, "Blue"], [onset - 100, "Blue"], [onset + 1300, last]],
                )
                row = dict(
                    revision=revision, binding=sign([revision, profile, key, sha]), result=trace
                )
                runs[key] = dict(row, digest=sign(row))
        with self.assertRaises(ValueError):
            pair(dict(data, skydive_build="1002610"))
        rows = pair(data)
        self.assertTrue(all(r["sky"] == 1 and r["free"] == 1 for r in rows))
        with TemporaryDirectory() as temp:
            source = Path(temp) / "paired.json"
            source.write_text(json.dumps(data))
            for lang in ("en", "zh"):
                state = Path(temp) / lang
                package(source, state, lang)
                report = track(state, lang)
                report.validate_package()
                self.assertNotIn("MiniWoB", report.default_title)
        with self.assertRaises(ValueError):
            pair(dict(data, outcomes={}))
        from livestage.action_report import cue

        def english(en, _zh):
            return en

        self.assertIn("became available", cue(rows, english))
        for product in ("skydive", "freefall"):
            profile, _, history = versions(product)
            for key, record in data["runs"][product].items():
                sha = inventory()[key][-1]
                record["revision"] = history[0]
                record["binding"] = sign([history[0], profile, key, sha])
                record.pop("digest")
                record["digest"] = sign(record)
            expected = "mixes" if product == "skydive" else "accepted clicks"
            self.assertIn(expected, cue(pair(data), english))
        self.check_glide(data)
        keys = list(inventory())
        runs[keys[1]] = runs[keys[0]]
        with self.assertRaises(ValueError):
            pair(data)


    def check_glide(self, data):
        import json

        from harness.record_io import canonical_json_sha256 as sign

        from livestage.action_report import add_glide, cue, pair
        from livestage.interruption import versions
        from livestage.paired import build
        from livestage.performance import timings

        revision = "a" * 40
        profile, current, history = versions("glide", build=revision)
        missed = next(k for k, v in inventory().items() if v[0] == "barge_in")
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "glide"
            root.mkdir()
            for i, (key, (_, _, _, sha)) in enumerate(inventory().items()):
                trace = dict(data["runs"]["skydive"][key]["result"], frames=None, audio_s=None)
                if key == missed:  # stopped, but never pressed Red
                    trace["events"] = trace["events"][:2]
                used = current if i % 2 else history[0]
                row = dict(revision=used, binding=sign([used, profile, key, sha]), result=trace)
                (root / (key + ".json")).write_text(json.dumps(dict(row, digest=sign(row))))
            study = add_glide(data, root, revision)
            for product, records in data["runs"].items():
                self.assertEqual(study["runs"][product], records)
            rows = pair(study)
            self.assertEqual([r["id"] for r in rows if not r["glide"]], [missed])
            self.assertFalse(study["outcomes"][missed]["glide"])
            self.assertTrue(study["outcomes"][missed]["skydive"])
            self.assertEqual(timings(study)["glide"]["times"]["switch"]["n"], 38)
            self.assertNotIn("glide", pair(data)[0])
            for bad in ("b" * 40, "a" * 7, revision + "-dirty", None):
                with self.assertRaises(ValueError):
                    pair(dict(study, glide_build=bad))
            source = Path(tmp) / "paired.json"
            source.write_text(json.dumps(study))
            build(source, Path(tmp) / "report")
            for lang in ("en", "zh"):
                folder = Path(tmp) / "report" / lang
                self.assertIn("Glide", (folder / "index.html").read_text())
                self.assertIn("aaaaaaa", (folder / "methods.html").read_text())
                self.assertIn("Glide", (folder / f"barge_in-{missed}.html").read_text())
            (root / (missed + ".json")).unlink()
            with self.assertRaises(ValueError):
                add_glide(data, root, revision)
        self.assertNotIn("Glide", cue(pair(data), lambda en, _zh: en))


class GlideRunnerTests(unittest.TestCase):
    def test_a_killed_worker_never_leaves_glide_running(self):
        import argparse
        import subprocess
        from unittest.mock import patch

        from livestage import interruption

        for active in (True, False):
            calls = []

            def worker(argv, *, cwd, active=active, **_kwargs):
                if active:
                    (Path(cwd) / "glide.active").touch()
                raise subprocess.TimeoutExpired(argv, 85)

            with TemporaryDirectory() as tmp:
                clip = Path(tmp) / "clip.wav"
                clip.write_bytes(b"sound")
                args = argparse.Namespace(
                    suite="cekura",
                    case="NB-21-x1-f-us",
                    limit=None,
                    audio=Path(tmp),
                    output=Path(tmp) / "out",
                    product="glide",
                    offline=False,
                    build=None,
                    worker=Path(tmp) / "python",
                )
                with (
                    patch(
                        "livestage.interruption.inputs",
                        lambda _root, items, clip=clip: dict.fromkeys(items, clip),
                    ),
                    patch("livestage.browser_live.glide_build", lambda: "a" * 40),
                    patch("livestage.worker.device_lock", interruption.nullcontext),
                    patch("subprocess.check_output", worker),
                    patch(
                        "livestage.browser_live.glide_call",
                        lambda route, body=None, calls=calls: calls.append(route),
                    ),
                    self.assertRaises(subprocess.TimeoutExpired),
                ):
                    interruption.run(args)
                self.assertEqual(calls, ["/listen", "/stop"] if active else [])
                with (
                    patch("livestage.browser_live.glide_build", lambda: "a" * 40 + "-dirty"),
                    patch("livestage.interruption.inputs", lambda _root, items: {}),
                    self.assertRaisesRegex(ValueError, "committed Glide revision"),
                ):
                    interruption.run(args)


class RevisionTests(unittest.TestCase):
    def test_controller_change_invalidates_both_workers(self):
        from unittest.mock import patch

        from livestage.interruption import sha, versions

        for product in ("skydive", "freefall", "glide"):
            _, original, _ = versions(product)
            with patch(
                "livestage.interruption.sha",
                lambda path: "0" * 64 if path.name == "interruption.py" else sha(path),
            ):
                _, current, history = versions(product)
            self.assertNotIn(original, (current, *history))


class CancellationTests(unittest.TestCase):
    def test_terminate_reaps_both_workers_and_allows_cleanup(self):
        import os
        import subprocess
        import sys
        import time

        supervisor = Path(__file__).resolve().parents[1] / "scripts/paired-interruptions.py"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = """import os,sys,time,pathlib
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(50)
"""
            controller = """import subprocess,signal,sys,pathlib
signal.signal(signal.SIGTERM,lambda *_:None)
try:
    subprocess.run([sys.executable,"-c",sys.argv[1],sys.argv[2]])
finally:
    pathlib.Path(sys.argv[2]+".stopped").touch()
"""
            start = """import runpy,sys
run=runpy.run_path(sys.argv[1])['supervise']
jobs=[([sys.executable,"-c",sys.argv[2],sys.argv[3],p],None) for p in sys.argv[4:]]
raise SystemExit(run([jobs]))
"""
            names = [root / "a", root / "b"]
            proc = subprocess.Popen(
                [sys.executable, "-c", start, supervisor, controller, worker, *names]
            )
            try:
                for _ in range(100):
                    if all(p.exists() and p.stat().st_size for p in names):
                        break
                    time.sleep(0.05)
            finally:
                proc.terminate()
                self.assertEqual(proc.wait(timeout=8), 143)
            for p in names:
                self.assertTrue(p.with_suffix(".stopped").exists())
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(p.read_text()), 0)

    def test_abnormal_exit_does_not_leave_a_term_ignoring_worker(self):
        import subprocess
        import sys
        import time

        path = Path(__file__).resolve().parents[1] / "scripts/paired-interruptions.py"
        with TemporaryDirectory() as tmp:
            marker = Path(tmp) / "heartbeat"
            child = """import signal,pathlib,time,sys
signal.signal(signal.SIGTERM,signal.SIG_IGN)
while True:
    pathlib.Path(sys.argv[1]).touch()
    time.sleep(0.02)
"""
            leader = """import subprocess,sys,time,pathlib
subprocess.Popen([sys.executable,"-c",sys.argv[1],sys.argv[2]])
while not pathlib.Path(sys.argv[2]).exists():time.sleep(0.01)
sys.exit(7)
"""
            invoke = """import runpy,sys
run=runpy.run_path(sys.argv[1])["supervise"]
raise SystemExit(run([[([sys.executable,"-c",*sys.argv[2:]],None)]], grace=0.2))
"""
            result = subprocess.run(
                [sys.executable, "-c", invoke, path, leader, child, marker], timeout=6
            )
            self.assertEqual(result.returncode, 7)
            time.sleep(0.1)
            stamp = marker.stat().st_mtime_ns
            time.sleep(0.2)
            self.assertEqual(stamp, marker.stat().st_mtime_ns)

    def test_child_signal_uses_shell_exit_status(self):
        import subprocess
        import sys

        supervisor = Path(__file__).resolve().parents[1] / "scripts/paired-interruptions.py"
        script = """import runpy, sys
run=runpy.run_path(sys.argv[1])["supervise"]
raise SystemExit(run([[([sys.executable,"-c",sys.argv[2]],None)]]))
"""
        for action, expected in [
            ("import os,signal;os.kill(os.getpid(),signal.SIGTERM)", 143),
            ("raise SystemExit(23)", 23),
        ]:
            proc = subprocess.run([sys.executable, "-c", script, supervisor, action], timeout=6)
            self.assertEqual(proc.returncode, expected)


class DuplexEvents(unittest.TestCase):
    def test_paired_audio_retains_both_schedules(self):
        from livestage.interruption import events, versions

        clips = events()
        for i in range(1, 201):
            human = clips[f"user_interruption-{i}"]
            synthetic = clips[f"synthetic_user_interruption-{i}"]
            self.assertEqual(human[3], synthetic[3])
            self.assertNotEqual(human[1], synthetic[1])
        self.assertEqual(sum(item[0] == "backchannel" for item in clips.values()), 98)
        for product in ("skydive", "freefall"):
            profile, digest, history = versions(product, "fdb")
            cekura, other, _ = versions(product)
            self.assertNotEqual(profile, cekura)
            self.assertNotIn(other, (digest, *history))


class FullDuplexReportTests(unittest.TestCase):
    def test_all_scheduled_calls_build_in_both_languages(self):
        import json

        from harness.record_io import canonical_json_sha256 as sign

        from livestage.interruption import events, versions
        from livestage.paired import build
        from livestage.release import titles

        data = {"edition": "fdb-action-1", "runs": {}}
        for product in ("skydive", "freefall"):
            profile, revision, _ = versions(product, "fdb")
            runs = data["runs"][product] = {}
            for key, (kind, offset, _, sha) in events().items():
                onset = 2000 + round(offset * 1000)
                trace = dict(
                    start=500,
                    onset=onset,
                    duration=1000,
                    end=onset + 7000,
                    frames=2,
                    audio_s=60,
                    events=[
                        [2000, "Blue"],
                        [onset - 50, "Blue"],
                        [onset + 1200, "Red" if kind == "barge_in" else "Blue"],
                    ],
                )
                record = dict(
                    revision=revision, binding=sign([revision, profile, key, sha]), result=trace
                )
                record["digest"] = sign(record)
                runs[key] = record
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "paired.json"
            source.write_text(json.dumps(data))
            target = Path(tmp) / "report"
            build(source, target)
            for lang in ("en", "zh"):
                folder = target / lang
                home = (folder / "index.html").read_text()
                self.assertIn("400", home)
                self.assertIn("98", home)
                self.assertIn("Full-Duplex-Bench", titles(data["edition"])[lang])
                self.assertEqual(len(list(folder.glob("barge_in-*.html"))), 400)
                self.assertEqual(len(list(folder.glob("backchannel-*.html"))), 98)
                text = " ".join(p.read_text() for p in folder.glob("*.html"))
                self.assertNotIn("cekura", text.lower())
                self.assertIn("synthetic_user_interruption/200/interrupt.wav", text)
            self.check_glide(data, Path(tmp))

    def check_glide(self, data, tmp):
        import json

        from harness.record_io import canonical_json_sha256 as sign

        from livestage.action_report import add_glide, pair
        from livestage.interruption import events, versions

        root = tmp / "glide"
        root.mkdir()
        revision = "a" * 40
        profile, current, history = versions("glide", "fdb", build=revision)
        self.assertNotEqual(profile, versions("glide", build=revision)[0])
        for i, (key, (_, _, _, sha)) in enumerate(events().items()):
            trace = dict(data["runs"]["skydive"][key]["result"], frames=None, audio_s=None)
            used = current if i % 2 else history[0]
            row = dict(revision=used, binding=sign([used, profile, key, sha]), result=trace)
            (root / (key + ".json")).write_text(json.dumps(dict(row, digest=sign(row))))
        rows = pair(add_glide(data, root, revision), "fdb")
        self.assertEqual(sum(r["glide"] for r in rows), 498)
        next(root.glob("*.json")).unlink()
        with self.assertRaises(ValueError):
            add_glide(data, root, revision)
