import random
import unittest
from vmsim.engine import simulate
from vmsim.model import Reference
from vmsim.workloads import anomaly, phase_change, preset, skewed_workload

POLICIES = ("fifo", "lru", "clock")


def refs(pages):
    return [Reference(1, p) for p in pages]


class EngineTests(unittest.TestCase):
    def assert_counts(self, run, hits, faults, eviction=0, completion=0):
        s = run.summary
        self.assertEqual((s["hits"], s["faults"], s["eviction_writebacks"], s["completion_flushes"]),
                         (hits, faults, eviction, completion))
        self.assertEqual(s["page_ins"], faults)
        self.assertEqual(s["final_occupied_frames"], 0)

    def test_one_frame_clean_evictions(self):
        for policy in POLICIES:
            with self.subTest(policy=policy):
                self.assert_counts(simulate(refs([0, 1, 0]), 1, policy), 0, 3)

    def test_repeated_page_dirty_preserved_on_read(self):
        for policy in POLICIES:
            with self.subTest(policy=policy):
                r = simulate([Reference(1, 0), Reference(1, 0, "W"), Reference(1, 0)], 1, policy)
                self.assert_counts(r, 2, 1, completion=1)
                self.assertTrue(r.events[-1]["frames"][0]["dirty"])

    def test_dirty_eviction(self):
        for policy in POLICIES:
            with self.subTest(policy=policy):
                self.assert_counts(simulate([Reference(1, 0, "W"), Reference(1, 1)], 1, policy),
                                   0, 2, eviction=1)

    def test_multiple_writes_only_one_writeback(self):
        r = simulate([Reference(1, 0, "W")] * 4 + [Reference(1, 1)], 1, "fifo")
        self.assert_counts(r, 3, 2, eviction=1)

    def test_fifo_vs_lru(self):
        trace = refs([0, 1, 0, 2, 0])
        self.assert_counts(simulate(trace, 2, "fifo"), 1, 4)
        self.assert_counts(simulate(trace, 2, "lru"), 2, 3)

    def test_clock_bits_and_hand(self):
        r = simulate(refs([0, 1, 0, 2, 1]), 2, "clock")
        self.assert_counts(r, 2, 3)
        before, after = r.events[2:4]
        self.assertEqual(before["policy_state"]["hand"], 0)
        self.assertEqual([f["referenced"] for f in before["frames"]], [True, True])
        self.assertEqual(after["victim"]["page"], 0)
        self.assertEqual(after["policy_state"]["hand"], 1)
        self.assertEqual([f["referenced"] for f in after["frames"]], [True, False])
        self.assertTrue(r.events[4]["frames"][1]["referenced"])

    def test_separate_page_identities(self):
        trace = [Reference(p, 0) for p in [1, 2, 1, 2]]
        for policy in POLICIES:
            with self.subTest(policy=policy):
                r = simulate(trace, 2, policy)
                self.assert_counts(r, 2, 2)
                self.assertEqual([p["faults"] for p in r.processes], [1, 1])

    def test_completion_frees_before_next_process(self):
        for policy in POLICIES:
            with self.subTest(policy=policy):
                r = simulate([Reference(1, 0, "W"), Reference(2, 0)], 1, policy)
                self.assert_counts(r, 0, 2, completion=1)
                self.assertEqual(r.events[0]["freed_frames"], [0])
                self.assertIsNone(r.events[1]["victim"])
                self.assertEqual(r.events[0]["demand_post"], 0)

    def test_writeback_attributed_to_page_owner(self):
        trace = [Reference(1, 0, "W"), Reference(2, 0), Reference(1, 1), Reference(2, 0)]
        r = simulate(trace, 1, "fifo")
        self.assertEqual(r.processes[0]["eviction_writebacks"], 1)
        self.assertEqual(r.processes[1]["eviction_writebacks"], 0)
        self.assertEqual(r.events[1]["victim"]["pid"], 1)

    def test_clock_hand_retained_and_lowest_free_frame(self):
        trace = [Reference(1, 0), Reference(2, 0), Reference(1, 1), Reference(2, 1), Reference(2, 0)]
        r = simulate(trace, 3, "clock")
        self.assertEqual(r.events[2]["freed_frames"], [0, 2])
        self.assertEqual(r.events[3]["frame"], 0)
        self.assertEqual(r.events[3]["policy_state"]["hand"], 1)

    def test_clock_cleanup_does_not_reset_hand(self):
        trace = [Reference(1, 0), Reference(2, 0), Reference(1, 0), Reference(2, 0)]
        r = simulate(trace, 3, "clock")
        self.assertEqual(r.events[2]["policy_state"]["hand"], 2)
        self.assertEqual(r.events[3]["policy_state"]["hand"], 2)

    def test_empty_trace(self):
        for policy in POLICIES:
            r = simulate([], 2, policy)
            self.assert_counts(r, 0, 0)
            self.assertIsNone(r.summary["fault_rate"])
            self.assertIsNone(r.summary["mean_utilization"])
            self.assertEqual(r.events, [])

    def test_invalid_frame_counts(self):
        for f in [0, -1, 1.5, "2", True]:
            with self.subTest(frames=f), self.assertRaises(ValueError):
                simulate([], f, "fifo")

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            simulate([], 1, "random")

    def test_invalid_reference(self):
        for args in [(0, 0, "R"), (1, -1, "R"), (1, 0, "r"), (True, 0, "R")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Reference(*args)

    def test_fifo_anomaly(self):
        self.assert_counts(simulate(anomaly(), 3, "fifo"), 3, 9)
        self.assert_counts(simulate(anomaly(), 4, "fifo"), 2, 10)

    def test_utilization_sampled_before_cleanup(self):
        r = simulate(refs([0, 1]), 4, "fifo")
        self.assertEqual(r.summary["mean_utilization"], .375)
        self.assertEqual(r.summary["peak_utilization"], .5)
        self.assertEqual(r.events[-1]["occupied_frames_post"], 0)

    def test_rates_weighted_by_counts(self):
        r = simulate([Reference(1, 0)] * 9 + [Reference(2, 0)], 2, "lru")
        self.assertEqual(r.summary["fault_rate"], .2)
        self.assertNotEqual(r.summary["fault_rate"], sum(p["fault_rate"] for p in r.processes) / 2)

    def test_runs_reset_all_state(self):
        for policy in POLICIES:
            first = simulate(anomaly(), 3, policy)
            simulate(refs([8, 9, 8]), 1, policy)
            self.assertEqual(first, simulate(anomaly(), 3, policy))

    def test_phase_change_recovery(self):
        for policy in POLICIES:
            with self.subTest(policy=policy):
                r = simulate(phase_change(), 4, policy)
                self.assertFalse(any(e["system_warning_pre"] for e in r.events[:80]))
                self.assertTrue(all(e["system_warning_pre"] for e in r.events[100:240]))
                self.assertEqual(r.events[259]["processes_pre"][1]["working_set"], 2)
                self.assertFalse(r.events[259]["system_warning_pre"])
                self.assertFalse(any(e["system_warning_pre"] for e in r.events[260:]))

    def test_against_independent_fifo_lru_oracle(self):
        # Independent list-of-page-keys model, including multi-process completion.
        for seed in range(12):
            rng = random.Random(seed)
            trace = [Reference(rng.randint(1, 3), rng.randrange(7)) for _ in range(90)]
            last = {r.pid: i for i, r in enumerate(trace)}
            for f in [1, 2, 4, 8]:
                for policy in ["fifo", "lru"]:
                    resident, faults = [], 0
                    for i, ref in enumerate(trace):
                        if ref.key in resident:
                            if policy == "lru":
                                resident.remove(ref.key)
                                resident.append(ref.key)
                        else:
                            faults += 1
                            if len(resident) == f:
                                resident.pop(0)
                            resident.append(ref.key)
                        if i == last[ref.pid]:
                            resident = [key for key in resident if key[0] != ref.pid]
                    with self.subTest(seed=seed, frames=f, policy=policy):
                        self.assertEqual(simulate(trace, f, policy).summary["faults"], faults)

    def test_randomized_accounting_for_all_policies(self):
        rng = random.Random(23)
        trace = [Reference(rng.randint(1, 4), rng.randrange(9), rng.choice(["R", "W"])) for _ in range(150)]
        for policy in POLICIES:
            for f in [1, 3, 8]:
                r = simulate(trace, f, policy)
                self.assertEqual(r.summary["references"], len(trace))
                self.assertEqual(sum(p["faults"] for p in r.processes), r.summary["faults"])
                writes = r.summary["eviction_writebacks"] + r.summary["completion_flushes"]
                self.assertLessEqual(writes, sum(x.op == "W" for x in trace))
                self.assertTrue(all(e["occupied_frames"] <= f for e in r.events))


class ClockOracleTests(unittest.TestCase):
    """Independent second-chance model, written without the engine's classes."""

    @staticmethod
    def clock_faults(trace, f):
        last = {r.pid: i for i, r in enumerate(trace)}
        slots, bits, hand, faults = [None] * f, [0] * f, 0, 0
        for i, ref in enumerate(trace):
            if ref.key in slots:
                bits[slots.index(ref.key)] = 1
            else:
                faults += 1
                if None in slots:
                    j = slots.index(None)
                else:
                    while bits[hand]:
                        bits[hand] = 0
                        hand = (hand + 1) % f
                    j = hand
                slots[j], bits[j] = ref.key, 1
                hand = (j + 1) % f
            if i == last[ref.pid]:
                for j, key in enumerate(slots):
                    if key is not None and key[0] == ref.pid:
                        slots[j], bits[j] = None, 0
        return faults

    def test_against_independent_clock_oracle(self):
        for seed in range(12):
            rng = random.Random(100 + seed)
            trace = [Reference(rng.randint(1, 3), rng.randrange(7)) for _ in range(90)]
            for f in [1, 2, 4, 8]:
                with self.subTest(seed=seed, frames=f):
                    self.assertEqual(simulate(trace, f, "clock").summary["faults"],
                                     self.clock_faults(trace, f))


class ConfigurableAnalysisTests(unittest.TestCase):
    def test_default_settings_recorded(self):
        s = simulate(anomaly(), 3, "fifo").summary
        self.assertEqual((s["window"], s["fault_threshold"]), (20, 0.5))

    def test_window_changes_warning_but_not_replacement(self):
        base = simulate(phase_change(), 4, "lru")
        short = simulate(phase_change(), 4, "lru", window=10, threshold=0.5)
        self.assertEqual(base.summary["faults"], short.summary["faults"])

        def onset(run):
            return next(e["step"] for e in run.events if e["system_warning_pre"])
        self.assertLess(onset(short), onset(base))

    def test_invalid_settings_rejected(self):
        for window, limit in [(0, .5), (20, 0), (20, 2)]:
            with self.subTest(window=window, threshold=limit), self.assertRaises(ValueError):
                simulate(anomaly(), 3, "fifo", window, limit)


class SkewedWorkloadTests(unittest.TestCase):
    def test_reproducible_and_in_range(self):
        a = skewed_workload([40, 30], [2, 3], [5, 0], 0.7, seed=4)
        self.assertEqual(a, skewed_workload([40, 30], [2, 3], [5, 0], 0.7, seed=4))
        self.assertNotEqual(a, skewed_workload([40, 30], [2, 3], [5, 0], 0.7, seed=5))
        self.assertEqual(len(a), 70)
        self.assertTrue(all(r.page < 7 for r in a if r.pid == 1))
        self.assertTrue(all(r.page < 3 for r in a if r.pid == 2))

    def test_hot_probability_endpoints(self):
        hot = skewed_workload([50], [2], [6], hot_probability=1)
        cold = skewed_workload([50], [2], [6], hot_probability=0)
        self.assertTrue(all(r.page < 2 for r in hot))
        self.assertTrue(all(2 <= r.page < 8 for r in cold))

    def test_invalid_settings(self):
        for args in [([], [], []), ([5], [0], [1]), ([5], [2], [-1]), ([5, 5], [2], [1]),
                     ([0], [2], [1])]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                skewed_workload(*args)
        with self.assertRaises(ValueError):
            skewed_workload([5], [2], [1], hot_probability=1.5)

    def test_policies_differ_on_skewed_workload(self):
        refs, _ = preset("skewed")
        faults = {p: simulate(refs, 12, p).summary["faults"] for p in POLICIES}
        # Recency-aware policies exploit the hot set; FIFO ignores reuse.
        self.assertLess(faults["lru"], faults["clock"])
        self.assertLess(faults["clock"], faults["fifo"])
