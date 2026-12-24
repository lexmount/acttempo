import hashlib
import tempfile
import unittest
from pathlib import Path

from livestage.osworld import check_files, missing_apps


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "task_001.py"
        source = b"raise RuntimeError()"
        self.files = {
            self.path.name: dict(size=len(source), sha256=hashlib.sha256(source).hexdigest())
        }
        self.path.write_bytes(source)

    def test_validate_without_executing_task_code(self):
        check_files(self.root, self.files, ["001"])

    def test_reject_incomplete_or_mixed_release(self):
        self.path.write_bytes(b"x" * self.path.stat().st_size)
        with self.assertRaisesRegex(ValueError, "Wrong task version"):
            check_files(self.root, self.files, ["001"])
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            check_files(self.root, self.files, ["001"])

    def test_reject_duplicate_or_substituted_id(self):
        for ids in (["001", "001"], ["002"]):
            with self.assertRaises(ValueError):
                check_files(None, self.files, ids)

    def test_missing_and_mismatched_apps_are_not_ready(self):
        status = " abc chat (heads/main)\n-def calendar\n+123 mail (heads/main)\nU456 files"
        self.assertEqual(missing_apps(status), ["calendar", "mail", "files"])


class ResumeTests(unittest.TestCase):
    def test_score_keeps_safety_separate(self):
        from livestage.osworld import numeric_score

        self.assertEqual(numeric_score({"score": 0.75, "safety": {"total_penalty": 1}}), 0.75)
        self.assertEqual(numeric_score(0), 0)
        for bad in (
            None,
            {},
            float("nan"),
            False,
            {"score": 0, "evaluation_status": "evaluation_error"},
        ):
            with self.assertRaises(ValueError):
                numeric_score(bad)

    def test_resume_requires_matching_evidence(self):
        import json

        from livestage.osworld import RELEASE, pending

        trial = dict(id="001", product="freefall", sha256="a" * 64)
        plan = dict(tasks_verified=True, release=RELEASE, trials=[trial])
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            folder = root / "freefall/001"
            folder.mkdir(parents=True)
            self.assertEqual(pending(plan, root, "freefall", ["001"]), ["001"])
            result = dict(trial, release=RELEASE, score=0, trace="private", actions=0)
            file = folder / "result.json"
            file.write_text(json.dumps(result))
            with self.assertRaises(ValueError):
                pending(plan, root, "freefall", ["001"])
            evidence = folder / "private"
            evidence.mkdir()
            (evidence / "steps.json").write_text("[]")
            (evidence / "initial.jpg").write_bytes(b"image")
            (evidence / "result.json").write_bytes(file.read_bytes())
            self.assertEqual(pending(plan, root, "freefall", ["001"]), [])
            grade = evidence / "evaluation.json"
            for bad in ({"score": 0.9}, {"score": 0, "evaluation_status": "evaluation_error"}):
                grade.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    pending(plan, root, "freefall", ["001"])
            grade.write_text(json.dumps({"score": 0, "safety": {}}))
            self.assertEqual(pending(plan, root, "freefall", ["001"]), [])
            file.write_text(json.dumps(dict(result, status="finish")))
            with self.assertRaises(ValueError):
                pending(plan, root, "freefall", ["001"])
            file.write_text(json.dumps(dict(result, product="skydive")))
            with self.assertRaises(ValueError):
                pending(plan, root, "freefall", ["001"])

    def test_new_consent_retries_only_earlier_gate_stops_and_checks_evidence(self):
        import json

        from livestage.osworld import RELEASE, pending

        trial = dict(id="001", product="freefall", sha256="a" * 64)
        plan = dict(tasks_verified=True, release=RELEASE, trials=[trial])
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            trace = root / "freefall/001/first"
            trace.mkdir(parents=True)
            (trace / "steps.json").write_text("[]")
            (trace / "initial.jpg").write_bytes(b"frame")

            def put(status, **kw):
                result = dict(
                    trial, release=RELEASE, score=0, trace="first", actions=0, status=status, **kw
                )
                for folder in (trace, trace.parent):
                    (folder / "result.json").write_text(json.dumps(result))

            def retry():
                return pending(plan, root, "freefall", ["001"], confirm_guest=True)

            for status in ("unconfirmed", "unknown_focus", "denied"):
                put(status)
                self.assertEqual(retry(), ["001"])
                self.assertEqual(pending(plan, root, "freefall", ["001"]), [])
            for status in ("finish", "asked", "done", "timeout"):
                put(status)
                self.assertEqual(retry(), [])
            put("denied", guest_confirmations=1)
            (trace / "confirmations.json").write_text("[]")
            with self.assertRaises(ValueError):
                retry()
            (trace / "confirmations.json").write_text('[[0,"click",true]]')
            self.assertEqual(retry(), [])

    def test_stale_setup_requires_repair_but_a_long_running_ui_can_stay_open(self):
        from livestage.osworld import broken_fixture

        for log in [
            "Failed to grant notification permission after retries",
            "Failed to launch application. Status code: pip install x timed out after 120 seconds",
            "Failed to launch application. Status code: SLICER_BIN=/opt/Slicer timed out after 180 seconds",
            "Failed to launch application. Status code: flatpak install -y org.darktable.Darktable timed out after 120 seconds",
        ]:
            self.assertTrue(broken_fixture(log))
        self.assertFalse(
            broken_fixture(
                "Failed to launch application. Status code: libreoffice --calc timed out after 120 seconds"
            )
        )
        self.assertFalse(broken_fixture("pip install ok"))


class AssetTests(unittest.TestCase):
    def test_download_replaces_corruption_and_resumes_only_incomplete_files(self):
        import runpy
        from unittest.mock import patch

        fetch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-fetch.py"))["fetch"]
        data = b"test asset"
        entry = {"size": len(data), "lfs": {"sha256": hashlib.sha256(data).hexdigest()}}
        files = {"cached": entry, "broken": entry, "partial": entry}
        calls = []

        def download(url, part):
            calls.append((part.name, part.read_bytes() if part.exists() else b""))
            part.write_bytes(data)

        with tempfile.TemporaryDirectory() as name, patch.dict(fetch.__globals__, request=download):
            folder = Path(name)
            (folder / "cached").write_bytes(data)
            (folder / "broken").write_bytes(b"x" * len(data))
            (folder / "partial.part").write_bytes(data[:4])
            spec = dict(repository="example/repo", commit="test")
            fetch(folder, spec, files)
            self.assertCountEqual(calls, [("partial.part", data[:4]), ("broken.part", b"")])
            for filename in files:
                self.assertEqual((folder / filename).read_bytes(), data)
            with self.assertRaises(ValueError):
                fetch(folder, spec, {"../outside": entry})


class PhaseTests(unittest.TestCase):
    def test_per_phase_setup_and_partial_credit(self):
        import io
        import runpy
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        interact = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "interact"
        ]
        setup = Mock()
        task = SimpleNamespace(
            id="001",
            instruction="one",
            get_phases=lambda: [
                dict(instruction="one", evaluate=lambda env: 0.25),
                dict(instruction="two", setup=setup, evaluate=lambda env: 0.1, gate_min_score=0.2),
                dict(instruction="three"),
            ],
        )
        env = SimpleNamespace(action_history=[], setup_controller=object())
        replies = []
        with (
            patch("sys.stdin", io.StringIO('"click 1 2"\n"grade"\n"grade"\n')),
            patch("time.sleep"),
            patch.dict(interact.__globals__, reply=replies.append),
        ):
            interact(task, env, lambda: "image", Mock())
        setup.assert_called_once_with(env.setup_controller, use_proxy=False)
        self.assertEqual([r["instruction"] for r in replies if "instruction" in r], ["one", "two"])
        self.assertFalse(any(r.get("final_phase") for r in replies))
        self.assertEqual(replies[-1]["actions"], 1)
        self.assertAlmostEqual(replies[-1]["score"]["score"], 0.35)
        self.assertEqual(env.action_history, [])


class InteractionTests(unittest.TestCase):
    def test_simulator_question_is_not_a_desktop_action(self):
        import io
        import runpy
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        interact = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "interact"
        ]
        simulator = Mock()
        simulator.respond.return_value = "Tuesday"
        task = SimpleNamespace(id="007", instruction="Book a meeting")
        env = SimpleNamespace(action_history=[], user_simulator=simulator, evaluate=lambda: 0.5)
        execute = Mock()
        replies = []
        with (
            patch("sys.stdin", io.StringIO('"ask Which day?"\n"grade"\n')),
            patch("time.sleep"),
            patch.dict(interact.__globals__, reply=replies.append),
        ):
            interact(task, env, lambda: "image", execute)
        self.assertTrue(replies[0]["interactive"])
        self.assertTrue(replies[0]["final_phase"])
        self.assertEqual(replies[1]["answer"], "Tuesday")
        simulator.respond.assert_called_once_with("Which day?")
        execute.assert_not_called()
        self.assertEqual(replies[-1], {"score": 0.5, "actions": 0})

    def test_judge_accepts_image_bytes_not_local_paths_or_endpoint_overrides(self):
        import base64
        import runpy
        from types import SimpleNamespace

        evaluate = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-judge.py"))[
            "evaluate"
        ]

        def backend(prompt, image_paths, **kw):
            self.assertEqual(Path(image_paths[0]).read_bytes(), b"sample")
            return "YES"

        request = dict(
            kind="text", prompt="Check", images=[(".png", base64.b64encode(b"sample").decode())]
        )
        stub = SimpleNamespace(generate_text=backend)
        self.assertEqual(evaluate(request, stub), "YES")
        from unittest.mock import Mock

        backend = Mock()
        evaluate(dict(request, options={"retry_attempts": 2}, default_model="gpt-4.1"), backend)
        self.assertEqual(backend.generate_text.call_args.kwargs["options"], {"retry_attempts": 2})
        for options in (
            {"base_url": "https://example.org"},
            {"api_key_env": "TOKEN"},
            {"model": "other"},
            {"retry_attempts": True},
            {"retry_attempts": 999},
            {"retry_attempts": 0},
        ):
            with self.assertRaises(ValueError):
                evaluate(dict(request, options=options), stub)


class BatchTests(unittest.TestCase):
    def test_can_prepare_next_desktop_while_both_products_are_live(self):
        import runpy
        import threading

        schedule = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-batch.py"))[
            "schedule"
        ]
        started = threading.Event()
        prepared = threading.Event()

        def invoke(product, uid):
            self.assertEqual((product, uid), ("freefall", "068"))
            started.set()
            return prepared.wait(2)

        def pipeline(product, ids):
            self.assertTrue(started.wait(2))
            self.assertEqual((product, ids), ("skydive", ["047", "061"]))
            prepared.set()
            return []

        self.assertEqual(
            schedule({"skydive": ["047", "061"], "freefall": ["068"]}, invoke, pipeline),
            {"skydive": [], "freefall": []},
        )

    def test_retry_only_interrupted_trials_and_serialize_same_fixture(self):
        import runpy
        import threading
        import time
        from collections import Counter

        schedule = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-batch.py"))[
            "schedule"
        ]
        calls = Counter()
        active = set()
        guard = threading.Lock()
        parallel = threading.Barrier(2, timeout=3)

        def invoke(product, uid):
            with guard:
                self.assertNotIn(uid, active)
                active.add(uid)
                calls[product, uid] += 1
            if uid in ("001", "002") and calls[product, uid] == 1:
                parallel.wait()
            time.sleep(0.005)
            with guard:
                active.remove(uid)
            if uid == "003":
                return product == "freefall" and calls[product, uid] == 2
            return True

        missing = schedule({"skydive": ["001", "003"], "freefall": ["002", "003"]}, invoke)
        self.assertEqual(missing, dict(skydive=["003"], freefall=[]))
        self.assertEqual(
            calls,
            {
                ("skydive", "001"): 1,
                ("freefall", "002"): 1,
                ("skydive", "003"): 2,
                ("freefall", "003"): 2,
            },
        )


class PlannerTests(unittest.IsolatedAsyncioTestCase):
    async def test_grade_message_limit_but_propagate_transport_failure(self):
        import runpy
        from unittest.mock import AsyncMock

        invoke = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "run_freefall"
        ]
        limited = AsyncMock(
            side_effect=RuntimeError(
                "Planner error: OpenAI Responses: response.incomplete: {'reason': 'max_messages'}"
            )
        )
        self.assertEqual(await invoke(limited, None, "example"), "message_limit")
        for cause in ["timeout", "Planner error: connection lost", "max_messages"]:
            with self.assertRaises(RuntimeError):
                await invoke(AsyncMock(side_effect=RuntimeError(cause)), None, "example")


class ProgressTests(unittest.TestCase):
    def test_only_matched_tasks_contribute_including_zero_and_partial_credit(self):
        import runpy

        describe = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-progress.py"))[
            "compare"
        ]
        scores = {
            "skydive": {"001": 0, "002": 0.5, "003": 1},
            "freefall": {"002": 1, "001": 0, "004": 0},
        }
        result = describe(scores, ["001", "002", "003", "004"])
        self.assertEqual(result["paired"], ["001", "002"])
        self.assertEqual(result["mean"], {"skydive": 0.25, "freefall": 0.5})
        self.assertEqual(result["missing"]["skydive"], ["004"])
        scores["freefall"] = {}
        self.assertIsNone(describe(scores, ["001", "002", "003", "004"])["mean"])


class PublicScoreTests(unittest.TestCase):
    def test_public_rows_keep_partial_scores_and_exclude_private_material(self):
        from livestage.osworld_results import public_trial

        result = dict(
            product="skydive",
            id="001",
            score=0.125,
            actions=1,
            seconds=13.25,
            model="1002633",
            status="finish",
            trace="private",
            instruction="private",
        )
        record = public_trial(
            result, [[1.2, "screen", "private"], [2.75, "text private", "private"]]
        )
        self.assertEqual(record["score"], 0.125)
        self.assertEqual(record["first_ms"], 2750)
        updated = public_trial(dict(result, model="1003000"), [[1, "click 1 1", "hash"]])
        self.assertEqual(updated["model"], "1003000")
        with self.assertRaises(ValueError):
            public_trial(dict(result, model="local/path"), [[1, "click 1 1", "hash"]])
        self.assertNotIn("private", str(record))
        for score in (False, 1.2, -1, float("nan")):
            with self.assertRaises(ValueError):
                public_trial(dict(result, score=score), [])

    def test_require_all_products_and_tasks_and_reject_unexpected_data(self):
        from livestage.osworld_results import RELEASE, validate

        a = dict(
            score=0.3, actions=1, first_ms=29, elapsed_ms=342, status="timeout", model="1002633"
        )
        b = dict(a, score=0, model="gpt-6-luna", max_tokens=16384)
        rows = [dict(id=f"{i:03}", skydive=a, freefall=b) for i in range(1, 109)]
        data = dict(edition=RELEASE, rows=rows)
        self.assertEqual(len(validate(data)), 108)
        for bad in (
            rows[:-1],
            rows[:-1] + [rows[0]],
            [dict(rows[0], freefall=None), *rows[1:]],
            [dict(rows[0], skydive=dict(a, trace="private")), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                validate(dict(data, rows=bad))


class ConnectionTests(unittest.TestCase):
    def test_only_idle_timeout_with_network_evidence_is_retried(self):
        import runpy
        from unittest.mock import Mock

        check = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "check_connection"
        ]
        logs = Mock(return_value={"-1001": 3, "-1005": 4})
        check("finish", [], 23, 90, logs)
        check("timeout", [[12, "click 30 50", "hash"]], 23, 90, logs)
        logs.assert_not_called()
        with self.assertRaisesRegex(ConnectionError, "Skydive"):
            check("timeout", [], 23, 90, logs)
        logs.assert_called_once_with(23, 90)
        check("timeout", [], 23, 90, lambda *_: {})


class SessionEndTests(unittest.TestCase):
    def test_fractional_zoom_never_sends_an_offscreen_pointer(self):
        import runpy

        normalize = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "guest_pixels"
        ]
        for op in ("click", "double", "hover", "scrollup", "scrolldown"):
            self.assertEqual(normalize(op + " 1920 1080"), op + " 1919 1079")
        self.assertEqual(normalize("drag -1 10 1920 74"), "drag 0 10 1919 74")
        self.assertEqual(normalize("text click 1920 1080"), "text click 1920 1080")

    def test_silence_or_ambiguous_controls_cannot_end_a_trial(self):
        import runpy

        watch = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "SessionEnd"
        ]()
        for now, state, last in [
            (0, "idle", None),
            (30, "idle", 1),
            (60, "active", 1),
            (440, "active", 1),
            (450, "idle", 445),
            (460, "unknown", 445),
            (470, "idle", 445),
            (485, "idle", 483),
            (495, "idle", 483),
        ]:
            self.assertFalse(watch.observe(state, now, last))
        self.assertTrue(watch.observe("idle", 500, 483))


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_standby_guest_never_operates_before_predecessor_exits(self):
        import asyncio
        import runpy

        pipeline = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "pipeline"
        ]
        events = []
        warm = asyncio.Event()

        async def trial(uid, gate, prepare, released):
            events.append("boot" + uid)
            if uid == "002":
                warm.set()
            await gate.wait()
            events.append("run" + uid)
            if uid == "001":
                prepare.set()
                await asyncio.wait_for(warm.wait(), 2)
                raise RuntimeError("incomplete trial")
            events.append("done" + uid)

        failed = await asyncio.wait_for(pipeline(["001", "002", "003"], trial), 4)
        self.assertEqual(failed, ["001"])
        self.assertEqual(
            events,
            ["boot001", "run001", "boot002", "run002", "done002", "boot003", "run003", "done003"],
        )

    async def test_next_desktop_can_start_during_final_grading(self):
        import asyncio
        import runpy

        pipeline = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "pipeline"
        ]
        next_active = asyncio.Event()

        async def trial(uid, gate, prepare, released):
            await gate.wait()
            if uid == "001":
                prepare.set()
                released.set()
                await asyncio.wait_for(next_active.wait(), 2)
            else:
                next_active.set()

        self.assertEqual(await pipeline(["001", "002"], trial), [])

    async def test_unreachable_host_delays_next_trial_and_fails_closed_on_bad_configuration(self):
        import runpy
        from subprocess import CompletedProcess
        from unittest.mock import patch

        client = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))
        with (
            patch(
                "subprocess.run", side_effect=[CompletedProcess([], 255), CompletedProcess([], 0)]
            ) as run,
            patch("asyncio.sleep") as pause,
        ):
            await client["wait_host"]("test-host")
            self.assertEqual(run.call_count, 2)
            pause.assert_awaited_once()
        with (
            patch("subprocess.run", return_value=CompletedProcess([], 1)),
            self.assertRaises(RuntimeError),
        ):
            await client["wait_host"]("test-host")

    async def test_confirmation_only_for_the_active_guest_and_never_for_a_deny(self):
        import runpy
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        check = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "confirm_guest"
        ]
        page = SimpleNamespace(
            url="about:blank", context=SimpleNamespace(), evaluate=AsyncMock(return_value=True)
        )
        page.context.pages = [page]
        self.assertFalse(await check(page, "deny"))
        self.assertTrue(await check(page, "confirm"))
        page.evaluate.return_value = False
        self.assertFalse(await check(page, "confirm"))
        page.evaluate.return_value = True
        page.context.pages.append(object())
        self.assertFalse(await check(page, "confirm"))
        page.context.pages = [page]
        page.url = "https://external.invalid"
        self.assertFalse(await check(page, "confirm"))


class SiteIsolationTests(unittest.TestCase):
    def test_offline_resolution_is_scoped_to_registered_loopback_sites(self):
        import runpy
        import socket
        from unittest.mock import patch

        mapping = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "loopback_sites"
        ]
        host = "slidepuzzle.127.0.0.1.nip.io"
        with patch.object(socket, "getaddrinfo") as normal:
            with mapping([host]):
                socket.getaddrinfo(host, 32768)
                normal.assert_called_with("127.0.0.1", 32768)
                socket.getaddrinfo("other.example", 443)
                normal.assert_called_with("other.example", 443)
            self.assertIs(socket.getaddrinfo, normal)
            with self.assertRaises(ValueError), mapping(["other.example"]):
                pass

    def test_preparation_rejects_live_websites_and_unknown_tasks(self):
        import runpy

        safe = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "prepare_offline"
        ]
        sites = ["teamchat.127.0.0.1.nip.io"]
        self.assertTrue(safe("061", "flatpak install", sites))
        self.assertFalse(safe("061", "TeamChat", sites))
        self.assertFalse(safe("999", "flatpak install", sites))
        self.assertFalse(safe("035", "open browser", sites))

    def test_shared_backends_wait_until_grading_but_independent_sites_continue(self):
        import runpy
        import threading
        from concurrent.futures import ThreadPoolExecutor

        lock = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "reserve_sites"
        ]
        sites = [
            name + ".127.0.0.1.nip.io"
            for name in ("studio.example", "example", "other", "teamchat")
        ]
        waiting = threading.Event()

        def enter(path):
            waiting.set()
            with lock(path, "TEAMCHAT and studio.example", sites):
                return "ready"

        with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor() as pool:
            path = Path(directory)
            with lock(path, "app='example'", sites):
                peer = pool.submit(enter, path)
                self.assertTrue(waiting.wait(1))
                with self.assertRaises(TimeoutError):
                    peer.result(timeout=0.2)
                with lock(path, "app='other'", sites):
                    self.assertFalse(peer.done())
            self.assertEqual(peer.result(timeout=2), "ready")

    def test_disconnect_during_setup_unwinds_guest_before_timeout(self):
        import subprocess
        import sys

        guest = Path(__file__).parents[1] / "scripts/osworld-guest.py"
        check = """
import runpy,time,sys
watch = runpy.run_path(sys.argv[1])['watch_controller']
try:
    with watch():
        print('started',flush=True)
        time.sleep(10)
except KeyboardInterrupt:
    print('cleaned',flush=True)
"""
        with subprocess.Popen(
            [sys.executable, "-c", check, str(guest)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as p:
            try:
                self.assertEqual(p.stdout.readline().strip(), "started")
                p.stdin.write("not disconnected yet\\n")
                p.stdin.flush()
                with self.assertRaises(subprocess.TimeoutExpired):
                    p.wait(timeout=0.25)
                p.stdin.close()
                self.assertEqual(p.wait(timeout=3), 0)
                self.assertEqual(p.stdout.read().strip(), "cleaned")
            finally:
                if p.poll() is None:
                    p.kill()


class ReviewTests(unittest.TestCase):
    def test_two_phases_share_a_guest_but_never_overlap_sessions(self):
        import runpy
        import tempfile

        stop = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "stop_phase"
        ]
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            active = work / "skydive.active"
            events = []

            def launch(cmd):
                events.append(cmd)
                if cmd == "remote":
                    active.touch(exist_ok=False)
                elif cmd == "stop":
                    self.assertTrue(active.exists())

            for _ in range(2):
                launch("remote")
                stop(work, launch)
            stop(work, launch)
            self.assertEqual(events, ["remote", "stop"] * 2)
            launch("remote")
            with self.assertRaises(RuntimeError):
                stop(work, self.fail_stop)
            self.assertTrue(active.exists())

    def fail_stop(self, cmd):
        raise RuntimeError(cmd)

    def test_graded_guest_exits_normally_but_interrupted_setup_gets_eof(self):
        import asyncio
        import runpy
        import subprocess
        import sys

        close = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-client.py"))[
            "close_guest"
        ]

        async def scenario(graded):
            code = (
                "import sys,select; sys.exit(int(bool(select.select([sys.stdin], [], [], 0.1)[0])))"
                if graded
                else "import sys; sys.stdin.read()"
            )
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-c", code, stdin=subprocess.PIPE
            )
            await asyncio.wait_for(close(proc, graded=graded), 3)
            self.assertEqual(proc.returncode, 0)

        for graded in (False, True):
            asyncio.run(scenario(graded))

    def test_setup_warning_and_long_pause_flag_for_review_without_rescoring(self):
        import json
        import runpy

        review = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-progress.py"))[
            "review"
        ]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "skydive" / "001"
            trace = directory / "a"
            trace.mkdir(parents=True)
            result = dict(status="timeout", seconds=605, score=0.75, trace="a", actions=1)
            file = directory / "result.json"
            file.write_text(json.dumps(result))
            (trace / "env.log").write_text("Failed to launch application. private details")
            (trace / "steps.json").write_text(json.dumps([[3, "text private content", "abc"]]))
            row = review(directory)
            self.assertEqual(row["score"], 0.75)
            self.assertEqual(row["idle_seconds"], 602)
            self.assertIn("setup_warning", row["flags"])
            self.assertNotIn("private", json.dumps(row))
            self.assertEqual(json.loads(file.read_bytes()), result)

    def test_missing_peer_is_the_only_pending_run_and_tampered_frame_is_rejected(self):
        import json

        from livestage.osworld import RELEASE, pending

        tasks = [dict(id="052", product=p, sha256="a" * 64) for p in ("skydive", "freefall")]
        plan = dict(release=RELEASE, tasks_verified=True, trials=tasks)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "skydive/052/t"
            trace.mkdir(parents=True)
            (trace / "initial.jpg").write_bytes(b"start")
            frame = trace / "000.jpg"
            frame.write_bytes(b"first")
            (trace / "steps.json").write_text(
                json.dumps([[1, "click 1 2", hashlib.sha256(b"first").hexdigest()]])
            )
            r = dict(tasks[0], trace="t", score=0, actions=1, release=RELEASE)
            for d in (trace, trace.parent):
                (d / "result.json").write_text(json.dumps(r))
            self.assertEqual(pending(plan, root, "skydive", ["052"]), [])
            self.assertEqual(pending(plan, root, "freefall", ["052"]), ["052"])
            frame.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Frame mismatch"):
                pending(plan, root, "skydive", ["052"])


class ClipboardTests(unittest.TestCase):
    def test_long_multilingual_text_is_one_exact_paste(self):
        import runpy
        import subprocess
        from unittest.mock import Mock, patch

        send = runpy.run_path(str(Path(__file__).parents[1] / "scripts/osworld-guest.py"))[
            "send_action"
        ]
        for n in [8193, 140000]:
            value = "<!doctype html>\n" + ("你好 ' \\ " * n)
            gui = Mock()
            sizes = []

            def execute(source, sizes=sizes, gui=gui):
                sizes.append(len(source.encode()))
                exec(source, {"g": gui})

            with (
                patch.object(subprocess, "run") as clip,
                patch.dict(__import__("sys").modules, {"pyautogui": gui}),
            ):
                send("text " + value, execute)
            clip.assert_called_once()
            self.assertEqual(clip.call_args.kwargs["input"], value.encode())
            gui.hotkey.assert_called_once_with("ctrl", "v")
            self.assertLess(max(sizes), 131072)


class ExportProtocolTests(unittest.TestCase):
    def test_guest_budget_stop_is_not_a_policy_refusal(self):
        from livestage.osworld_results import public_trial

        result = dict(product="freefall", actions=200, seconds=410, score=0,
                      status="stopped", model="gpt-6-luna", keyboard="guest-v1")
        steps = [[i, "click 10 20", "hash"] for i in range(1, 201)]
        self.assertEqual(public_trial(result, steps)["status"], "step_limit")
        self.assertEqual(public_trial(dict(result, actions=199), steps[:-1])["status"], "stopped")
        self.assertEqual(public_trial(dict(result, status="policy_refusal"), steps)["status"], "policy_refusal")


    def test_distinguish_original_video_pilot_from_repaired_input(self):
        from livestage.osworld_results import public_trial

        result = dict(
            product="freefall", actions=0, seconds=10, score=0.0, status="done",
            recordings=[{"file": "private.mp4"}], model="gpt-6-luna", max_tokens=16384,
        )
        self.assertNotIn("input_mode", public_trial(result, []))
        result.update(keyboard="guest-v1", decider="openai:gpt-6-luna")
        trial = public_trial(result, [])
        self.assertEqual(trial["input_mode"], "live-guest-v1")
        self.assertNotIn("private.mp4", str(trial))
        self.assertNotIn("decision_errors", trial)
        for counts, errors in [({"step_done": 3, "CancelledError": 2}, 0), ({"errors": 2}, 2)]:
            sample = public_trial(dict(result, decisions=counts), [])
            self.assertEqual(sample["decision_errors"], errors)
        with self.assertRaises(ValueError):
            public_trial(dict(result, decisions={"errors": -1}), [])
