import unittest

from livearena.miniwob import browser_key, plan, simulation_confirm


class TestReplay(unittest.TestCase):
    def test_keyboard_shortcuts_and_navigation(self):
        for key, expected in [
            ("cmd", "Meta"),
            ("return", "Enter"),
            ("right", "ArrowRight"),
            ("delete", "Backspace"),
            ("option", "Alt"),
            ("a", "a"),
        ]:
            self.assertEqual(browser_key(key), expected)
        with self.assertRaises(ValueError):
            browser_key("eject")

    def test_commands_keep_turn_boundaries_and_quoted_spaces(self):
        self.assertEqual(
            plan(
                [
                    "turn 1: frame",
                    "cmd 1.1  click 1 2",
                    "gate: allow",
                    'cmd 2.1  type "a  b"',
                    "DENIED type",
                ]
            ),
            ["click 1 2\n", 'type "a  b"\n'],
        )
        for lines in [
            [],
            ["cmd 1.2  click 2 3"],
            ['cmd 1.1  open "Safari"'],
            ['cmd 1.1  click 1 2\nopen "Safari"'],
        ]:
            with self.assertRaises(ValueError):
                plan(lines)

    def test_no_confirmation_after_navigation_popup_or_grading(self):
        url = "file:///lab/miniwob/form.html"
        self.assertTrue(simulation_confirm("confirm", url, url, 1, False))
        for args in [
            ("deny", url, url, 1, False),
            ("confirm", url, "https://example.com", 1, False),
            ("confirm", url, url, 2, False),
            ("confirm", url, url, 1, True),
            ("confirm", "https://example.com", "https://example.com", 1, False),
        ]:
            self.assertFalse(simulation_confirm(*args))
