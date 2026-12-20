import unittest

from acttempo.failure_review import classify, flags, render
from acttempo.release import check_subset


class FailureReview(unittest.TestCase):
    def test_missing_confirmation_removes_the_whole_pair_only_in_secondary_view(self):
        a = dict(
            arm="apps",
            id="first",
            done=True,
            sky=1,
            free=0,
            skydive={"status": "finish"},
            freefall={"status": "unknown_focus"},
        )
        b = dict(a, id="second", sky=0, freefall={"status": "denied"})
        missing = dict(a, id="third", done=False, sky=None, free=None)
        html = render([a, b, missing], "desktop", lambda en, zh: en)
        self.assertIn("1/2", html)
        self.assertIn("0/1", html)
        self.assertNotIn("1/1", html)
        self.assertNotIn("third", html)
        self.assertTrue(flags(a, "desktop"))
        self.assertFalse(flags(b, "desktop"))

    def test_early_stop_is_not_a_failure_to_interrupt_an_active_task(self):
        trace = dict(started=True, active=False, trace={})
        r = dict(
            arm="barge_in",
            id="cut",
            sky=0,
            free=1,
            skydive=trace,
            freefall=dict(trace, active=True),
        )
        self.assertTrue(flags(r, "action"))
        self.assertEqual(classify(r, "action", "sky", "skydive"), "inactive")
        self.assertIn("inactive", render([r], "action", lambda en, zh: en))
        self.assertEqual(classify(r, "action", "free", "freefall"), "")

    def test_arbitrary_168_tasks_cannot_be_published_as_the_reviewed_subset(self):
        with self.assertRaises(ValueError):
            check_subset(
                [
                    dict(task_id=str(i), coverage="paired" if i < 168 else "unmeasured")
                    for i in range(231)
                ]
            )
