import unittest
from vmsim.analysis import WorkingSets, WINDOW, FAULT_THRESHOLD
from vmsim.model import Reference


class AnalysisTests(unittest.TestCase):
    def test_nineteen_vs_twenty_references(self):
        a = WorkingSets(1)
        for i in range(19):
            a.record(Reference(1, i), True)
        a.evaluate(19, "reference")
        self.assertFalse(a.warnings[1])
        a.record(Reference(1, 19), True)
        a.evaluate(20, "reference")
        self.assertTrue(a.warnings[1])

    def test_demand_equal_vs_greater_than_frames(self):
        for f, expected in [(2, False), (1, True)]:
            a = WorkingSets(f)
            for i in range(20):
                a.record(Reference(1, i % 2), True)
            self.assertEqual(a.evaluate(20, "reference"), 2)
            self.assertEqual(a.warnings[1], expected)

    def test_fault_threshold_below_vs_equal(self):
        for faults, expected in [(9, False), (10, True)]:
            a = WorkingSets(1)
            for i in range(20):
                a.record(Reference(1, i % 2), i < faults)
            a.evaluate(20, "reference")
            self.assertEqual(a.warnings[1], expected)

    def test_windows_are_per_process(self):
        a = WorkingSets(1)
        for i in range(19):
            a.record(Reference(1, i), True)
        for i in range(40):
            a.record(Reference(2, i), True)
        a.evaluate(59, "reference")
        self.assertEqual(len(a.pages[1]), 19)
        self.assertFalse(a.warnings[1])
        self.assertTrue(a.warnings[2])

    def test_cleanup_clears_other_process_warning(self):
        a = WorkingSets(3)
        for p in [1, 2]:
            for i in range(20):
                a.record(Reference(p, i % 2), True)
        self.assertEqual(a.evaluate(40, "reference"), 4)
        self.assertTrue(all(a.warnings.values()))
        a.finish(2)
        self.assertEqual(a.evaluate(40, "cleanup"), 2)
        self.assertFalse(any(a.warnings.values()))
        self.assertEqual(len(a.transitions), 4)
        self.assertEqual(a.transitions[-1]["stage"], "cleanup")

    def test_new_process_can_enable_other_warning(self):
        a = WorkingSets(2)
        for i in range(20):
            a.record(Reference(1, i % 2), True)
        a.evaluate(20, "reference")
        self.assertFalse(a.warnings[1])
        a.record(Reference(2, 0), True)
        a.evaluate(21, "reference")
        self.assertTrue(a.warnings[1])
        self.assertFalse(a.warnings[2])

    def test_only_transitions_logged(self):
        a = WorkingSets(1)
        for i in range(20):
            a.record(Reference(1, i % 2), True)
        for step in range(20, 25):
            a.evaluate(step, "reference")
        self.assertEqual(len(a.transitions), 1)

    def test_defaults_match_proposal(self):
        self.assertEqual((WINDOW, FAULT_THRESHOLD), (20, 0.50))

    def test_custom_window_size(self):
        a = WorkingSets(1, window=5)
        for i in range(4):
            a.record(Reference(1, i), True)
        a.evaluate(4, "reference")
        self.assertFalse(a.warnings[1])
        a.record(Reference(1, 4), True)
        a.evaluate(5, "reference")
        self.assertTrue(a.warnings[1])
        for i in range(10):
            a.record(Reference(1, 0), False)
        self.assertEqual(a.snapshot({})[1]["working_set"], 1)
        self.assertEqual(a.snapshot({})[1]["window_references"], 5)

    def test_custom_threshold(self):
        # 15 faults of 20 = 0.75: warns at threshold 0.75 but not at 0.80.
        for limit, expected in [(0.75, True), (0.80, False)]:
            a = WorkingSets(1, threshold=limit)
            for i in range(20):
                a.record(Reference(1, i % 2), i < 15)
            a.evaluate(20, "reference")
            self.assertEqual(a.warnings[1], expected)

    def test_invalid_analysis_settings(self):
        for window, limit in [(0, .5), (-1, .5), (2.5, .5), (True, .5), (20, 0), (20, 1.5),
                              (20, -0.1), (20, "0.5"), (20, True)]:
            with self.subTest(window=window, threshold=limit), self.assertRaises(ValueError):
                WorkingSets(1, window, limit)

    def test_working_set_forgets_old_pages(self):
        a = WorkingSets(4)
        for i in range(20):
            a.record(Reference(1, i), True)
        for i in range(20):
            a.record(Reference(1, i % 2), False)
        a.evaluate(40, "reference")
        self.assertEqual(a.snapshot({})[1]["working_set"], 2)
        self.assertEqual(a.snapshot({})[1]["window_fault_rate"], 0)
