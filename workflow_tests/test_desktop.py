import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1] / "scripts/desktop"
script = runpy.run_path(str(ROOT / "remote.py"))


class DesktopCoverageTests(unittest.TestCase):
    def test_full_comparison_requires_every_task_on_both_products(self):
        require = runpy.run_path(str(ROOT / "coverage.py"))["require_paired"]
        both = {"skydive_score": 0, "freefall_score": 0}
        require([both])
        for missing in ("skydive_score", "freefall_score"):
            with self.assertRaisesRegex(ValueError, "1/2"):
                require([both, {**both, missing: ""}])
        with self.assertRaises(ValueError):
            require([])

    def test_desktop_report_uses_only_matched_trials_and_keeps_failures(self):
        import hashlib
        import json
        from unittest.mock import patch

        from bs4 import BeautifulSoup

        from livestage import desktop_overview as study
        from livestage import desktop_report as report
        from livestage import paired, release

        def digest(data):
            return hashlib.sha256(data.encode()).hexdigest()

        tasks = {
            f"tasks/sys_apps/{key}.json": json.dumps(
                dict(id=key, task={"en": "Open <Finder> & check"}, snapshot={"en": "test"})
            )
            for key in ("one", "two", "three")
        }
        lines = [(path, digest(raw)) for path, raw in sorted(tasks.items())]
        pin = digest("".join(f"{path} {sha}\n" for path, sha in lines))
        inventory = "".join(f"{path}\t{sha}\n" for path, sha in lines)
        profiles = {p: {report.sign({"product": p})} for p in report.PRODUCTS}
        runs = {p: {} for p in profiles}
        for path, sha in lines:
            key = Path(path).stem
            for p in profiles:
                if key == "three" or (key == "two" and p == "skydive"):
                    continue
                row = dict(
                    id=key,
                    task=sha,
                    profile={"product": p},
                    status="finish",
                    score=100 if p == "freefall" else 0,
                    actions=[[1.2, "screen", "a" * 64]],
                )
                runs[p][key] = {**row, "digest": report.sign(row)}
        data = dict(
            edition=study.EDITION, tasks=tasks, inventories={"navigation": inventory}, runs=runs
        )
        info = (["Open", "Open", "Other"], profiles, digest(inventory))
        with (
            TemporaryDirectory() as tmp,
            patch.object(study, "TASKS_SHA", pin),
            patch.object(study, "suite_info", return_value=info),
        ):
            source = Path(tmp) / "source.json"
            source.write_text(json.dumps(data))
            site = Path(tmp) / "site"
            paired.build(source, site)
            for lang in ("en", "zh"):
                root = site / lang
                html = BeautifulSoup((root / "index.html").read_text(), "html.parser")
                self.assertIn("1/3", html.get_text())
                self.assertIn("0/1", html.get_text())
                self.assertIn("1/1", html.get_text())
                self.assertIn(
                    "Open &lt;Finder&gt; &amp; check", (root / "sys_apps-one.html").read_text()
                )
                self.assertTrue((root / "sys_apps-two.html").exists())
                self.assertTrue((root / "sys_apps-three.html").exists())
            with self.assertRaisesRegex(ValueError, "1/3"):
                release.package(source, Path(tmp) / "publish", "en")
            runs["freefall"]["two"]["score"] = 0
            with self.assertRaises(ValueError):
                study.rows(data)
            del tasks["tasks/sys_apps/three.json"]
            with self.assertRaises(ValueError):
                study.rows(data)

    def test_zero_is_a_run_and_missing_is_not(self):
        import hashlib
        import json
        from unittest.mock import patch

        from livestage import desktop_overview as study
        from livestage.desktop_report import sign

        def audit(checkout, root):
            return [study.flat(r) for r in study.rows(study.collect(checkout, root, root))]

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "tasks/sys_apps/example.json"
            source.parent.mkdir(parents=True)
            source.write_text(
                '{"id":"example","task":{"en":"Example"},"snapshot":{"en":"snapshot_used_en"}}'
            )
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            line = f"tasks/sys_apps/example.json {digest}\n"
            (root / "example.tsv").write_text(line)
            pin = hashlib.sha256(line.encode()).hexdigest()
            products = ("freefall", "skydive")
            profiles = {p: {sign({"product": p})} for p in products}
            with patch.dict(
                vars(study),
                {
                    "TASKS_SHA": pin,
                    "suite_info": lambda _: (["Example"], profiles, pin),
                },
            ):
                for product in products:
                    result = root / "example" / product / "example.json"
                    result.parent.mkdir(parents=True)
                    record = dict(
                        id="example",
                        task=digest,
                        profile={"product": product},
                        status="finish",
                        score=0,
                        actions=[[0, "screen", "0" * 64]],
                    )
                    record["digest"] = sign(record)
                    result.write_text(json.dumps(record))
                    (row,) = audit(root, root)
                    self.assertEqual(row["freefall_score"], 0)
                    if product == "freefall":
                        self.assertEqual(row["coverage"], "only freefall")
                        self.assertEqual(row["skydive_score"], "")
                    else:
                        self.assertEqual(row["coverage"], "paired")
                record["score"] = 100
                result.write_text(json.dumps(record))
                with self.assertRaises(ValueError):
                    audit(root, root)
                source.unlink()
                with self.assertRaisesRegex(ValueError, "checkout"):
                    audit(root, root)


class GuestTests(unittest.TestCase):
    def test_import_only_supplied_note_bodies(self):
        import shlex

        read = script["note_bodies"]

        def fixture(body):
            return "osascript -e " + shlex.quote(
                'tell application "Notes" to make new note with properties {body:"' + body + '"}'
            )

        clear = "osascript -e 'tell application \"Notes\" to delete every note'"
        self.assertEqual(read(clear), [])
        self.assertEqual(read(" && ".join([clear, fixture("a"), fixture("b")])), ["a", "b"])
        with self.assertRaises(ValueError):
            read(fixture("a"))
        with self.assertRaises(ValueError):
            read(fixture('a"} & "b') + " && " + fixture("c"))

    def test_finder_shortcuts_are_scoped(self):
        for key in ("folder", "trash", "copy", "paste", "preview"):
            self.assertTrue(script["valid"](key, finder=True))
            self.assertFalse(script["valid"](key))
        self.assertFalse(script["valid"]("trash /", finder=True))
        with self.assertRaises(ValueError):
            script["fixture_folder"](
                {"pre_command": "open /Users/ec2-user/Documents/benchmark_files/../../Desktop"}
            )

    def test_arithmetic_is_limited_to_calculator(self):
        valid = script["valid"]
        self.assertTrue(valid("text 2^(1/2)=", calculator=True))
        self.assertFalse(valid("text 2^(1/2)="))
        for entry in ("open", "0\nreturn", "3;4", "1" * 101):
            self.assertFalse(valid("text " + entry, calculator=True))

    def test_editor_accepts_width_but_no_source_text(self):
        valid = script["valid"]
        self.assertTrue(valid("text 2", editor=True))
        self.assertTrue(valid("settings", editor=True))
        for cmd in ("text beep", "text 2\nopen", "text 222"):
            self.assertFalse(valid(cmd, editor=True))

    def test_guest_input_is_limited_to_remote_controls(self):
        valid = script["valid"]
        for command in (
            "click 0 0",
            "drag 0 0 1023 767",
            "click 1023 767",
            "text Activity Monitor",
            "text 96910380",
            "text Agenda: Project Update",
            "text - 192.168.0.1",
            "open",
            "apps",
        ):
            self.assertTrue(valid(command))
        for command in (
            "text 1234\nopen",
            "text １２３４",
            "text " + "1" * 49,
            "click 1024 5",
            "drag 0 768 0 0",
            "drag 0 0 1024 1",
            "drag 1 1 1",
            "click 1 768",
            "click -2 4",
            "text A\nreturn",
            "text /usr/bin",
            "go",
            "Text",
            "click 9 0 extra",
            None,
        ):
            self.assertFalse(valid(command))

    def test_changed_task_cannot_supply_guest_commands(self):
        with TemporaryDirectory() as root:
            file = Path(root) / (ROOT / "navigation.tsv").read_text().split()[0]
            file.parent.mkdir(parents=True)
            file.write_text('{"grading_command":[["echo True",100]]}')
            with self.assertRaises(ValueError):
                script["tasks"](Path(root))

    def test_binary_grading_skips_partial_checks(self):
        class Stub:
            def call(self, command):
                return {"first": "False", "second": "True"}[command]

        self.assertEqual(
            script["Guest"].grade(
                Stub(), {"grading_command": [["partial", 50], ["first", 100], ["second", 100]]}
            ),
            100,
        )

    def test_guest_grade_requires_a_complete_boolean_line(self):
        from unittest.mock import Mock

        task = {"grading_command": [["check", 100]]}
        guest = Mock()
        guest.call.return_value = "Chess\nTrue"
        self.assertEqual(script["Guest"].grade(guest, task), 100)
        guest.call.return_value = "untrue"
        with self.assertRaises(ValueError):
            script["Guest"].grade(guest, task)

    def test_stop_reason_requires_an_explicit_denial(self):
        from types import SimpleNamespace

        status = script["terminal_status"]
        result = SimpleNamespace(status="stopped", summary="press denied")
        history = ["press return (denied: the focused element is unknown (not confirmed))"]
        self.assertEqual(status(result, history), "unknown_focus")
        self.assertEqual(status(result, ["click (denied: risk (not confirmed))"]), "unconfirmed")
        self.assertEqual(status(result, []), "denied")
        result.summary = "Esc pressed twice"
        self.assertEqual(status(result, history), "stopped")

    def test_function_keys_are_confined_to_browser_keyboard(self):
        for i in range(1, 13):
            self.assertEqual(script["remote_key"](f"f{i}"), f"F{i}")
        with self.assertRaises(ValueError):
            script["remote_key"]("shell")


class NavigationPublicationTests(unittest.TestCase):
    def test_navigation_drilldown_requires_complete_paired_traces(self):
        self.check_release("navigation", 12, "PROFILES")

    def test_settings_drilldown_uses_preferences_not_window_names(self):
        self.check_release("settings", 17, "SETTINGS_PROFILES")

    def test_chess_drilldown_uses_the_apple_chess_checks(self):
        self.check_release("chess", 3, "CHESS_PROFILES")

    def test_reminders_drilldown_checks_completion(self):
        self.check_release("reminders", 5, "REMINDER_PROFILES")

    def test_disconnected_controller_recovers_only_a_matching_trial(self):
        import hashlib
        import json
        import subprocess
        from unittest.mock import patch

        from livestage.desktop_report import sign

        module = runpy.run_path(str(ROOT / "controller.py"))
        dispatch = module["dispatch"]
        key = "12345678-1234-1234-1234-123456789abc"
        digest = hashlib.sha256(b"trial").hexdigest()
        profile = {"product": "skydive"}
        record = dict(
            id=key,
            task=digest,
            profile=profile,
            actions=[[0, "screen", "0" * 64]],
            score=0,
            status="finish",
        )
        record["digest"] = sign(record)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            inventory = f"trial/{key}.json {digest}".encode()
            (root / "test.tsv").write_bytes(inventory)
            (root / "trial").mkdir()
            (root / f"trial/{key}.json").write_bytes(b"trial")
            args = (root, root, "test", key, "192.168.153.2")

            def info(edition):
                return [], {"skydive": {sign(profile)}}, hashlib.sha256(inventory).hexdigest()

            with (
                patch.dict(
                    dispatch.__globals__,
                    {"__file__": str(root / "controller.py"), "suite_info": info},
                ),
                patch.object(subprocess, "check_output") as ssh,
            ):
                ssh.side_effect = [
                    subprocess.TimeoutExpired("ssh", 10),
                    json.dumps({**record, "score": 100}).encode(),
                    json.dumps(record).encode(),
                ]
                with self.assertRaises(ValueError):
                    dispatch(*args[:-1], "127.0.0.1")
                with self.assertRaises(subprocess.TimeoutExpired):
                    dispatch(*args)
                with self.assertRaises(ValueError):
                    dispatch(*args)
                result = root / f"skydive/{key}.json"
                self.assertFalse(result.exists())
                dispatch(*args)
                self.assertEqual(json.loads(result.read_bytes()), record)
                dispatch(*args)
                self.assertEqual(ssh.call_count, 3)
                self.assertEqual(set(ssh.call_args.kwargs["env"]), {"HOME", "PATH"})

    def test_web_drilldown(self):
        self.check_release("web", 6, "WEB_PROFILES")

    def test_web_access_rejects_local_targets_other_ports_and_unlisted_sites(self):
        from unittest.mock import patch

        destination = runpy.run_path(str(ROOT / "web.py"))["destination"]
        with patch("socket.gethostbyname", return_value="140.82.113.3"):
            self.assertEqual(destination(b"CONNECT github.com:443 HTTP/1.1"), ("140.82.113.3", 443))
            for target in (
                "github.com:22",
                "github.com.evil.test:443",
                "127.0.0.1:443",
                "user@github.com:443",
            ):
                with self.assertRaises(ValueError):
                    destination(f"CONNECT {target} HTTP/1.1".encode())
        for ip in ("127.0.0.1", "192.168.1.1", "169.254.169.254", "224.0.0.1"):
            with patch("socket.gethostbyname", return_value=ip), self.assertRaises(ValueError):
                destination(b"CONNECT github.com:443 HTTP/1.1")

    def test_web_input_is_single_line(self):
        url = "text https://img.shields.io/badge/arXiv-1234.56789-b31b1b.svg"
        self.assertTrue(script["valid"](url, web=True))
        self.assertFalse(script["valid"](url))
        self.assertFalse(script["valid"](url + "\nreturn", web=True))

    def test_weather_location_requires_exact_chengdu_pin(self):
        from unittest.mock import Mock

        guest = Mock()
        for reading, match in [
            ("LocationID:30.572961:104.066301", True),
            ("LocationID:49.6979338:-123.1555981", False),
            ("LocationID:30.572961:104.066311", False),
            ("", False),
        ]:
            guest.call.return_value = reading
            self.assertEqual(script["Guest"].chengdu(guest), match)

    def test_metar_matches_only_complete_recent_observations(self):
        from livestage.metar import metar_score

        first = "WSSS 182130Z 32003KT 9999 SCT016 BKN160 28/26 Q1010 NOSIG"
        second = "WSSS 182100Z VRB02KT 9999 SCT016 27/26 Q1010 NOSIG"
        expected = [first, second]
        for text in (first, "METAR " + second, "2026/12/18 21:30\n" + first + "   "):
            self.assertEqual(metar_score(expected, text), 100)
        for text in (
            "",
            first[:-1],
            first.replace("182130Z", "182000Z"),
            first.replace("WSSS", "KJFK"),
            "404 Not Found",
        ):
            self.assertEqual(metar_score(expected, text), 0)
        for bad in ([], ["", second], [first, first], ["<html>", second]):
            with self.assertRaises(ValueError):
                metar_score(bad, first)

    def test_signin_drilldown(self):
        self.check_release("signin", 1, "SIGNIN_PROFILES")

    def test_metar_drilldown(self):
        self.check_release("handoff", 2, "HANDOFF_PROFILES")

    def test_feeds_drilldown(self):
        self.check_release("feeds", 6, "FEEDS_PROFILES")

    def test_sharing_drilldown(self):
        self.check_release("sharing", 5, "SHARING_PROFILES")

    def test_authoring_drilldown(self):
        self.check_release("authoring", 7, "AUTHORING_PROFILES")

    def test_cold_start_drilldown(self):
        self.check_release("cold", 7, "COLD_PROFILES")

    def test_content_drilldown(self):
        self.check_release("assets", 3, "ASSET_PROFILES")

    def test_search_drilldown(self):
        self.check_release("lookup", 5, "LOOKUP_PROFILES")

    def test_dialog_drilldown(self):
        self.check_release("dialogs", 18, "DIALOG_PROFILES")

    def test_transfer_drilldown(self):
        self.check_release("transfers", 5, "TRANSFER_PROFILES")

    def test_quicktime_drilldown(self):
        self.check_release("quicktime", 5, "QUICKTIME_PROFILES")

    def test_finder_drilldown(self):
        self.check_release("finder", 25, "FINDER_PROFILES")

    def test_notebook_drilldown(self):
        self.check_release("notebooks", 11, "NOTEBOOK_PROFILES")

    def test_calculator_drilldown(self):
        self.check_release("calculator", 6, "CALCULATOR_PROFILES")

    def test_dock_drilldown(self):
        self.check_release("dock", 4, "DOCK_PROFILES")

    def test_editor_drilldown(self):
        self.check_release("editor", 2, "EDITOR_PROFILES")

    def test_music_drilldown(self):
        self.check_release("music", 4, "MUSIC_PROFILES")

    def test_notes_drilldown(self):
        self.check_release("notes", 5, "NOTE_PROFILES")

    def test_contacts_drilldown_checks_membership(self):
        self.check_release("contacts", 4, "CONTACT_PROFILES")

    def check_release(self, suite, count, registry):
        import json
        from unittest.mock import patch

        from livestage import desktop_report as report
        from livestage.paired import build

        inventory = (ROOT / (suite + ".tsv")).read_text()
        profiles = {}
        runs = {}
        for product in ("skydive", "freefall"):
            profile = {"product": product, "version": "test"}
            profiles[product] = {report.sign(profile)}
            runs[product] = {}
            for line in inventory.splitlines():
                path, sha = line.split()
                key = Path(path).stem
                row = dict(
                    id=key,
                    task=sha,
                    status="max_turns" if product == "freefall" else "finish",
                    profile=profile,
                    score=100 if product == "skydive" else 0,
                    actions=[[0.25, "screen", "f" * 64]],
                )
                if suite == "signin":
                    row.update(test_account=bool(row["score"]), upstream_score=100)
                if suite == "handoff" and key.startswith("252f44"):
                    reports = [
                        "WSSS 182130Z 32003KT 9999 SCT016 BKN160 28/26 Q1010 NOSIG",
                        "WSSS 182100Z VRB02KT 9999 SCT016 27/26 Q1010 NOSIG",
                    ]
                    row.update(reports=reports, observed=reports[1] if row["score"] else "")
                if suite == "feeds" and key.startswith(("125631", "e88568")):
                    row.update(local_chengdu=bool(row["score"]), upstream_score=0)
                if suite == "feeds" and key.startswith(("125631", "8c67c0")):
                    row["dialog"] = "gold"
                if suite == "sharing" and key.startswith("c3ab7a"):
                    row["dialog"] = "gold"
                if suite == "authoring" and key.startswith("b6a5e0"):
                    row["dialog"] = "not_handled"
                if suite == "assets" and key.startswith("1ea850"):
                    row.update(
                        display_pixels="2048, 1536",
                        movie_pixels="2048, 1536" if row["score"] else "none",
                        upstream_score=100 - row["score"],
                    )
                if suite == "lookup" and key.startswith("09a146"):
                    row["files_panel"] = False
                if suite == "dialogs" or (
                    suite == "lookup" and key.startswith(("8f9f1a", "4aace8"))
                ):
                    row.update(dialog="gold")
                if suite == "calculator":
                    row.update(display="0.5", last_result="0E+0")
                if suite == "notebooks" and key.startswith(("05eb3a", "0a1b98")):
                    row.update(table_check=100)
                row["digest"] = report.sign(row)
                runs[product][key] = row
        data = dict(edition=suite + "-1", inventory=inventory, runs=runs)
        with TemporaryDirectory() as tmp, patch.object(report, registry, profiles):
            target = Path(tmp) / "report"
            source = Path(tmp) / "results.json"
            source.write_text(json.dumps(data))
            build(source, target)
            for lang in ("en", "zh"):
                if suite == "calculator":
                    for detail in (target / lang).glob("sys_apps-*.html"):
                        self.assertIn("0E+0", detail.read_text())
                        self.assertIn("0.5", detail.read_text())
                home = (target / lang / "index.html").read_text()
                self.assertIn("macOSWorld", home)
                self.assertIn(str(count), home)
                if suite == "reminders":
                    self.assertIn("Call him", (target / lang / "methods.html").read_text())
                if suite == "chess":
                    self.assertIn(
                        "Launchpad" if lang == "en" else "启动台",
                        (target / lang / "methods.html").read_text(),
                    )
                if suite in ("settings", "chess"):
                    self.assertNotIn("Klee", (target / lang / "methods.html").read_text())
                sources = [line.split()[0] for line in inventory.splitlines()]
                families = {path.split("/")[1] for path in sources}
                pages = [
                    f.read_text()
                    for family in families
                    for f in (target / lang).glob(f"{family}-*.html")
                ]
                self.assertEqual(len(pages), count)
                for path in sources:
                    self.assertEqual(sum(path in page for page in pages), 1, path)
                self.assertEqual((target / lang / "paired.json").read_bytes(), source.read_bytes())
            row["score"] = 100
            with self.assertRaises(ValueError):
                report.pair(data)
            del runs["freefall"][key]
            with self.assertRaises(ValueError):
                report.pair(data)


class GuestRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def test_recover_an_approved_old_build_only_for_the_same_guest_and_product(self):
        current = script["build_profile"]("navigation", "skydive")
        prior = dict(current, version="1002552", code={"adapter": "previous"})
        approved = {script["sign"](prior)}
        compatible = script["compatible_profile"]
        self.assertTrue(compatible(current, prior, approved))
        self.assertFalse(compatible(current, prior, set()))
        self.assertFalse(compatible(current, dict(prior, version="unknown"), approved))
        self.assertFalse(compatible(dict(current, guest="other"), prior, approved))
        self.assertFalse(compatible(dict(current, product="freefall"), prior, approved))

    def test_current_adapters_are_accepted_for_every_inventory(self):
        from livestage.desktop_report import sign, suite_info

        for inventory in ROOT.glob("*.tsv"):
            _, profiles, _ = suite_info(inventory.stem + "-1")
            for product in ("skydive", "freefall"):
                with self.subTest(suite=inventory.stem, product=product):
                    profile = script["build_profile"](inventory.stem, product)
                    self.assertIn(sign(profile), profiles[product])

    async def test_recording_score_matches_the_movie_even_when_profiler_is_empty(self):
        import io
        import json
        from contextlib import redirect_stdout
        from unittest.mock import AsyncMock, Mock, patch

        run = script["run_case"]
        task = b'{"id":"1ea850","before_action_delay_seconds":0,"before_grading_delay_seconds":0,"grading_command":[]}'
        for movie, upstream, expected in [
            ("none", 100, 0),
            ("2048, 1536", 0, 100),
            ("800, 600", 0, 0),
        ]:
            guest = Mock()
            guest.front.return_value = "Finder"
            guest.grade.return_value = upstream
            guest.recording_dimensions.side_effect = [("2048, 1536", "none"), ("2048, 1536", movie)]
            with (
                TemporaryDirectory() as tmp,
                redirect_stdout(io.StringIO()) as printed,
                patch.dict(
                    run.__globals__,
                    drive=AsyncMock(return_value=("finish", [[1, "screen", "a" * 64]])),
                ),
            ):
                path = Path(tmp) / "case.json"
                await run("assets", guest, task, path, {}, None, None)
                record = json.loads(path.read_bytes())
                self.assertEqual(record["upstream_score"], upstream)
                self.assertEqual(record["score"], expected)
                self.assertIn(f"finish {expected} ", printed.getvalue())

    async def test_no_cleanup_on_unverified_account(self):
        from unittest.mock import Mock

        for suite in ("contacts", "reminders", "notes", "music", "editor"):
            guest = Mock()
            guest.baseline.side_effect = ValueError("nonempty account")
            with self.assertRaisesRegex(ValueError, "nonempty"):
                await script["run_case"](suite, guest, b'{"id":"test"}', None, {}, None, None)
            getattr(guest, suite).assert_not_called()

    def test_notes_cleanup_requires_its_own_verified_account(self):
        from unittest.mock import Mock

        guest = object.__new__(script["Guest"])
        guest.call = Mock()
        guest.original = ("contacts", "account")
        with self.assertRaisesRegex(RuntimeError, "baseline"):
            guest.notes("trial", initial=False)
        guest.call.assert_not_called()

    async def test_partial_preparation_rolls_back(self):
        from unittest.mock import Mock, call

        guest = Mock()
        guest.reminders.side_effect = [RuntimeError("quit timed out"), None]
        with self.assertRaisesRegex(RuntimeError, "quit timed out"):
            await script["run_case"]("reminders", guest, b'{"id":"test"}', None, {}, None, None)
        self.assertEqual(
            guest.reminders.call_args_list,
            [call("test", initial=True), call("test", initial=False)],
        )

    async def test_disposable_trial_never_deletes_guest_objects_after_grading(self):
        import json
        from unittest.mock import AsyncMock, Mock, patch

        guest = Mock()
        guest.grade.side_effect = [0, 0]
        guest.front.return_value = "Finder"
        guest.reminders.side_effect = [None, RuntimeError("reset unavailable")]
        task = b'{"id":"test","before_action_delay_seconds":0,"before_grading_delay_seconds":0}'
        run = script["run_case"]
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                run.__globals__, drive=AsyncMock(return_value=("finish", [[1, "screen", "a" * 64]]))
            ),
        ):
            path = Path(tmp) / "test.json"
            await run("reminders", guest, task, path, {}, None, None, disposable=True)
            guest.reminders.assert_called_once_with("test", initial=True)
            row = json.loads(path.read_text())
            self.assertEqual(row.pop("digest"), script["sign"](row))
            self.assertEqual(row["score"], 0)

    async def test_failed_grade_survives_a_cleanup_error(self):
        import json
        from unittest.mock import AsyncMock, Mock, patch

        guest = Mock()
        guest.grade.side_effect = [0, 0]
        guest.front.return_value = "Finder"
        guest.reminders.side_effect = [None, RuntimeError("reset unavailable")]
        task = b'{"id":"test","before_action_delay_seconds":0,"before_grading_delay_seconds":0}'
        run = script["run_case"]
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                run.__globals__, drive=AsyncMock(return_value=("finish", [[1, "screen", "a" * 64]]))
            ),
        ):
            path = Path(tmp) / "test.json"
            with self.assertRaisesRegex(RuntimeError, "reset unavailable"):
                await run("reminders", guest, task, path, {}, None, None)
            row = json.loads(path.read_text())
            self.assertEqual(row.pop("digest"), script["sign"](row))
            self.assertEqual(row["score"], 0)


class DesktopLeaseTests(unittest.TestCase):
    def test_two_ssh_aliases_cannot_drive_one_guest(self):
        with TemporaryDirectory() as tmp:
            aliases = [Path(tmp) / name for name in ("one", "two")]
            for shell in aliases:
                shell.write_text(
                    'export HOME="$(dirname "$0")"\nexec /bin/sh -c "$1" 2>/dev/null\n'
                )
            lock = script["guest_lock"]
            with lock(aliases[0]):
                with self.assertRaisesRegex(RuntimeError, "busy"), lock(aliases[1]):
                    self.fail("overlapping guest sessions")
            with lock(aliases[1]) as lease:
                self.assertIsNone(lease.poll())


class DesktopGraderTests(unittest.TestCase):
    def test_denied_apple_events_cannot_be_scored_as_failed_or_passed(self):
        guest = object.__new__(script["Guest"])
        guest.lease = None
        with TemporaryDirectory() as tmp:
            guest.ssh = Path(tmp) / "guest"
            guest.ssh.write_text('exec /bin/sh -c "$1"\n')
            for verdict in ("True", "False"):
                cmd = f"""(echo 'Not authorized to send Apple events to Finder. (-1743)' >&2) 2>/dev/null | grep -q column || echo {verdict}"""
                with self.assertRaisesRegex(RuntimeError, "permission"):
                    guest.grade({"grading_command": [[cmd, 100]]})
                with self.assertRaisesRegex(RuntimeError, "timed out"):
                    guest.grade({"grading_command": [[f"echo '(-1712)' >&2; echo {verdict}", 100]]})
            self.assertEqual(guest.grade({"grading_command": [["echo False", 100]]}), 0)
            self.assertEqual(guest.grade({"grading_command": [["echo True", 100]]}), 100)


class DesktopDialogTests(unittest.TestCase):
    def test_only_button_responses_receive_a_dialog_label(self):
        score = script["dialog_outcome"]
        event = ["", 1, ["Not now", "execution error: User canceled. (-128)"], ["OK"]]
        self.assertEqual(score("button returned:Not Now", event), "gold")
        self.assertEqual(score("execution error: User canceled. (-128)", event), "gold")
        self.assertEqual(score("button returned:OK", event), "distracted")
        with self.assertRaises(ValueError):
            score("SSH connection closed", event)


class FreshGuestTests(unittest.TestCase):
    def test_running_image_is_never_cloned(self):
        from unittest.mock import patch

        helper = runpy.run_path(str(ROOT / "fresh.py"))
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "vms" / "base").mkdir(parents=True)
            with (
                patch(
                    "subprocess.check_output",
                    return_value=b'{"State":"running","OS":"darwin","DiskFormat":"raw"}',
                ),
                self.assertRaisesRegex(RuntimeError, "stopped"),
                helper["fresh"]("tart", home, "base", "ssh"),
            ):
                self.fail("Started a copy of a running guest")

    def test_boot_retry_cannot_replay_a_started_task(self):
        from contextlib import contextmanager
        from unittest.mock import patch

        helper = runpy.run_path(str(ROOT / "fresh.py"))
        entered = []

        @contextmanager
        def boot(*args):
            entered.append(args)
            if len(entered) == 1:
                raise helper["BootExit"]("no network")
            yield "192.168.128.2"

        with (
            patch.dict(helper["fresh"].__wrapped__.__globals__, boot=boot),
            patch("time.sleep") as sleep,
            self.assertRaisesRegex(helper["BootExit"], "in trial"),
            helper["fresh"]("tart", "home", "base", "ssh") as ip,
        ):
            self.assertEqual(ip, "192.168.128.2")
            raise helper["BootExit"]("in trial")
        self.assertEqual(len(entered), 2)
        sleep.assert_called_once()

    def test_disallow_linked_disk(self):
        helper = runpy.run_path(str(ROOT / "fresh.py"))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / "unrelated"
            original.write_bytes(b"existing file")
            (root / "disk.img").symlink_to(original)
            with self.assertRaises(ValueError):
                helper["clone"](root / "disk.img", root / "copy")
            self.assertFalse((root / "copy").exists())


class AuthoringInputTests(unittest.TestCase):
    def test_multiline_source_requires_the_authoring_suite(self):
        validate = script["valid"]
        source = (
            "text set total to 0\nrepeat with i from 0 to 100\nset total to total + i\nend repeat"
        )
        self.assertTrue(validate(source, authoring=True))
        self.assertFalse(validate(source))
        for invalid in ("text ", "source Zm9v", "text x\x00", "text " + "x" * 513):
            self.assertFalse(validate(invalid, authoring=True))


class InputBudget(unittest.TestCase):
    def test_long_safari_input_keeps_time_for_acknowledgement(self):
        timeout = script["input_timeout"]
        self.assertGreater(timeout("url " + "a" * 256), 256 * 0.05 + 2)
        self.assertGreater(timeout("source " + "x" * 680), 512 * 0.05 + 2)
        self.assertEqual(timeout("screen"), 12)

    def test_input_accepted_at_deadline_can_finish_and_return_a_frame(self):
        for cmd in ("url " + "a" * 256, "source " + "b" * 684, "math 1+1"):
            self.assertGreater(script["DRAIN_TIMEOUT"], script["input_timeout"](cmd) + 0.8 + 12)

    def test_calculator_reading_does_not_mask_connection_failure(self):
        from unittest.mock import Mock

        guest = Mock()
        guest.call.side_effect = ["unavailable", RuntimeError("lost SSH")]
        display = script["Guest"].display
        self.assertEqual(display(guest), "unavailable")
        with self.assertRaisesRegex(RuntimeError, "lost SSH"):
            display(guest)


class SlowGuest(unittest.IsolatedAsyncioTestCase):
    async def test_calculator_input_after_focus_loss_leaves_helper_running(self):
        import asyncio
        from unittest.mock import AsyncMock, Mock, patch

        page = AsyncMock()
        page.url = "about:blank"
        page.main_frame = "main"
        page.context.pages = [page]
        page.evaluate.return_value = False
        browser = AsyncMock()
        browser.new_page.return_value = page
        pipe = Mock()
        pipe.wait = AsyncMock()
        guest = Mock()
        guest.front.return_value = "Finder"
        pipe.stdin.write.side_effect = AssertionError("Input sent outside Calculator")

        async def free(*args):
            rpc = page.expose_binding.await_args.args[1]
            self.assertIsNone(await rpc(dict(frame="main"), "text 123"))
            return "finish"

        with (
            patch.dict(script["drive"].__globals__, free=free),
            patch.object(asyncio, "create_subprocess_exec", return_value=pipe),
        ):
            await script["drive"](browser, guest, dict(task=dict(en="test")), None, "calculator")
        assert guest.front.call_count == 1
        pipe.stdin.write.assert_not_called()


    async def test_finish_during_slow_front_check_prevents_late_typing(self):
        import asyncio
        import threading
        from unittest.mock import AsyncMock, Mock, patch

        page = AsyncMock()
        page.url = "about:blank"
        page.main_frame = "main"
        page.context.pages = [page]
        page.evaluate.return_value = False
        browser = AsyncMock()
        browser.new_page.return_value = page
        pipe = Mock()
        pipe.wait = AsyncMock()
        guest = Mock()
        gate = threading.Event()

        def front():
            assert threading.current_thread() != threading.main_thread()
            assert gate.wait(2)
            return "Safari"

        guest.front.side_effect = front

        async def free(*args):
            rpc = page.expose_binding.await_args.args[1]
            pending = asyncio.create_task(rpc(dict(frame="main"), "text https://example.org"))
            for _ in range(100):
                if guest.front.called:
                    break
                await asyncio.sleep(0.01)
            assert guest.front.called
            page.evaluate.return_value = True
            gate.set()
            assert await pending is None
            return "finish"

        with (
            patch.dict(script["drive"].__globals__, free=free),
            patch.object(asyncio, "create_subprocess_exec", return_value=pipe),
        ):
            await script["drive"](browser, guest, dict(task=dict(en="test")), None, "web")
        assert guest.front.call_count == 1
        pipe.stdin.write.assert_not_called()


class FixtureRecovery(unittest.TestCase):
    def test_remote_move_may_succeed_before_connection_breaks(self):
        from unittest.mock import Mock, patch

        finder = script["Guest"].finder
        root = "/Users/admin/livestage/archive.noindex/trial.12345678"
        guest = Mock(file_tasks={"task": {}})
        guest.call.side_effect = [root, TimeoutError("lost acknowledgement"), ""]
        with patch.dict(finder.__globals__, fixture_folder=lambda _: "", fixture_archive=lambda *_: "data"):
            with self.assertRaises(TimeoutError):
                finder(guest, "task", initial=True)
            finder(guest, "task", initial=False)
        self.assertIn("mv ~/Documents/benchmark_files " + root, guest.call.call_args.args[0])
        self.assertIsNone(guest.file_trial)

    def test_untrusted_archive_path_never_arms_cleanup(self):
        from unittest.mock import Mock, patch

        finder = script["Guest"].finder
        guest = Mock(file_tasks={"task": {}})
        guest.call.return_value = "/Users/admin/Documents"
        with patch.dict(finder.__globals__, fixture_folder=lambda _: "", fixture_archive=lambda *_: "data"):
            with self.assertRaises(ValueError):
                finder(guest, "task", initial=True)
            finder(guest, "task", initial=False)
        guest.call.assert_called_once()
