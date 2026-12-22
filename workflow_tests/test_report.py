import unittest

from harness.reporting.templates import PAGE_ROLES, recorded_variant

from livestage.report import TEMPLATE, layout


class LayoutTests(unittest.TestCase):
    def test_each_page_uses_a_shared_slot_and_has_a_unique_route(self):
        data = layout()
        variant = recorded_variant(data["template"], TEMPLATE)
        self.assertEqual(len(data["pages"]), len(variant.pages))
        for page in data["pages"]:
            self.assertIn(page["slot"], PAGE_ROLES[page["role"]])
            self.assertEqual(page["route"], "#" + page["key"])

    def test_mismatched_template_version_fails(self):
        with self.assertRaises(ValueError):
            recorded_variant(dict(layout()["template"], base_version=-1), TEMPLATE)
