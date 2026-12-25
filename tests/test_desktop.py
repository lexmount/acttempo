import asyncio
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from livestage.worker import device_lock

DESKTOP = Path(__file__).resolve().parents[1] / "scripts" / "desktop"


class DesktopTests(unittest.TestCase):
    def test_guest_requirements_depend_on_suite(self):
        import json

        check = runpy.run_path(str(DESKTOP / "guest-profile.py"))["check"]
        profile = json.loads((DESKTOP / "guest-profile.json").read_bytes())
        base = "15.7.7\n24G720\nVirtualMac2,1\n2\n4294967296\narm64\nadmin\nen-US\n1024 768\n"
        apps = "14.3\n14.3\n14.3\n16.2\n/Applications/Xcode.app/Contents/Developer\n"
        with patch("subprocess.check_output", return_value=base) as probe:
            self.assertEqual(check(profile, "ssh.sh", False), [])
            with self.assertRaises(ValueError):
                check(profile, "ssh.sh", True)
            probe.return_value = base + apps
            self.assertEqual(check(profile, "ssh.sh", True), [])
            probe.return_value = base.replace("admin", "guest") + apps.replace("14.3", "missing", 1)
            errors = check(profile, "ssh.sh", True)
            self.assertEqual([item.split(":")[0] for item in errors], ["login", "Pages"])

    def test_foreground_requires_opt_in_and_keeps_exclusive_access(self):
        import os

        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(Path, "home", return_value=Path(home)),
            patch("subprocess.check_output", return_value="Mac16,10"),
            patch.dict(os.environ, {"LIVESTAGE_FOREGROUND": "1"}),
            device_lock(),
        ):
            with self.assertRaisesRegex(RuntimeError, "busy"), device_lock():
                self.fail("Two jobs acquired the same foreground desktop")

    def test_shared_mac_refuses_live_input(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(Path, "home", return_value=Path(home)),
        ):
            with patch("subprocess.check_output", return_value="Mac16,10\n"):
                with self.assertRaisesRegex(RuntimeError, "dedicated"):
                    with device_lock():
                        self.fail("acquired global input on a shared Mac")

    def test_native_workers_refuse_shared_input_before_starting_a_browser(self):
        from livestage import action_live, browser_live

        with patch("subprocess.check_output", return_value="Mac16,10\n"):
            for trial in (
                action_live.trial(None, None, 0, "launcher"),
                browser_live.trial(None, "typed", None, None, "launcher"),
            ):
                with self.assertRaisesRegex(RuntimeError, "dedicated"):
                    asyncio.run(trial)

    def test_unavailable_model_fails_closed(self):
        with patch("subprocess.check_output", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, "Cannot verify"), device_lock():
                self.fail("failed open")

    def test_isolated_mac_serializes_live_input(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(Path, "home", return_value=Path(home)),
        ):
            with patch("subprocess.check_output", return_value="VirtualMac2,1\n"):
                with (
                    device_lock(),
                    self.assertRaisesRegex(RuntimeError, "device busy"),
                    device_lock(),
                ):
                    self.fail("two simultaneous controllers")

    def test_only_headless_fdb_records_can_resume_from_shared_hardware(self):
        from livestage.interruption import versions

        _, current, native = versions("skydive", "fdb")
        _, _, headless = versions("freefall", "fdb")
        shared = "1803429522be5177a011fd5d69e44721582769ccc9fd47d59ea98d4f956ed03c"
        safe = "01c0dde8833b9437e61601b14c0b2929391ab3c871f798d68febba6ff05a840a"
        self.assertNotIn(shared, (current, *native))
        self.assertIn(safe, headless)

    def test_settings_can_be_initialized_and_restored(self):
        guest = runpy.run_path(str(DESKTOP / "remote.py"))["Guest"]
        for line in (DESKTOP / "settings.tsv").read_text().splitlines():
            key = Path(line.split()[0]).stem
            for initial in (True, False):
                with self.subTest(key=key, initial=initial):
                    connection = Mock()
                    connection.call.return_value = "71" if initial else "100"
                    guest.preferences(connection, key, initial=initial)
                    connection.call.assert_called_once()
