"""Analytical checks and exact-recovery tests for the probe engine."""

import unittest
from itertools import combinations
from math import log2

from quorum.inference import Auditor


class InferenceTests(unittest.TestCase):
    def test_prior_and_bayes_rule_with_a_missing_response(self):
        audit = Auditor(2, 2, noise=0.1)
        prior = audit.summary()[0]
        self.assertEqual(prior["sources"], [0, 1])
        self.assertAlmostEqual(prior["confidence"], 0.35)
        self.assertAlmostEqual(prior["marginals"][0], 0.675)
        audit.observe([0], [False, None])
        first, second = audit.summary()
        self.assertEqual(prior, second)
        z = 0.675 * 0.9 + 0.325 * 0.1
        self.assertAlmostEqual(first["confidence"], 0.35 * 0.9 / z)
        self.assertAlmostEqual(first["marginals"][0], 0.675 * 0.9 / z)
        self.assertAlmostEqual(sum(v["probability"] for v in first["alternatives"]), 1)

    def test_recover_every_one_two_and_three_source_set(self):
        truth = [list(c) for size in (1, 2, 3) for c in combinations(range(5), size)]
        audit = Auditor(5, len(truth), max_sources=3, noise=0, confidence=1)
        seen = set()
        for _ in range(31):
            probe = audit.recommend()
            if probe is None:
                break
            self.assertGreater(probe["gain"], 0)
            key = tuple(probe["mask"])
            self.assertNotIn(key, seen)
            seen.add(key)
            audit.observe(probe["mask"], [set(key).isdisjoint(c) for c in truth])
        self.assertIsNone(audit.recommend())
        for expected, report in zip(truth, audit.summary()):
            self.assertTrue(report["resolved"])
            self.assertEqual(report["confidence"], 1)
            self.assertEqual(report["entropy"], 0)
            self.assertEqual(report["sources"], expected)
            self.assertEqual(report["marginals"], [float(i in expected) for i in range(5)])

    def test_fixed_binary_codes_collide_and_adaptive_probes_resolve(self):
        audit = Auditor(5, 2, noise=0)
        # Feed 3 and feeds 1 AND 2 in the original one-based lab.
        actual = [{2}, {0, 1}]
        for mask in ([0, 2, 4], [1, 2], [3, 4]):
            audit.observe(mask, [route.isdisjoint(mask) for route in actual])
        left, right = audit.summary()
        self.assertEqual(left, right)
        self.assertFalse(left["resolved"])
        for _ in range(4):
            rec = audit.recommend()
            if rec is None:
                break
            audit.observe(rec["mask"], [r.isdisjoint(rec["mask"]) for r in actual])
        self.assertEqual([r["sources"] for r in audit.summary()], [[2], [0, 1]])
        self.assertIsNone(audit.recommend())

    def test_noisy_repeats_entropy_cost_and_confidence(self):
        audit = Auditor(2, 3, max_sources=1, noise=0.1, costs=[4.0, 0.5])
        rec = audit.recommend()
        self.assertEqual(rec["mask"], [1])
        self.assertEqual(rec["cost"], 1.5)
        self.assertAlmostEqual(rec["gain"], 3 * (1 + 0.1 * log2(0.1) + 0.9 * log2(0.9)))
        self.assertAlmostEqual(rec["score"], rec["gain"] / rec["cost"])
        audit.observe([1], [False] * 3)
        self.assertAlmostEqual(audit.summary()[0]["confidence"], 0.9)
        self.assertEqual(audit.recommend()["mask"], [1])
        audit.observe([1], [False] * 3)
        self.assertIsNone(audit.recommend())
        self.assertAlmostEqual(audit.summary()[0]["confidence"], 0.81 / 0.82)
        # New evidence can reopen an audit even after automated stopping.
        audit.observe([1], [False, False, True])
        self.assertIsNotNone(audit.recommend())

    def test_one_contradiction_does_not_contaminate_other_agents(self):
        audit = Auditor(3, 2, max_sources=1, noise=0)
        audit.observe([0], [True, True])
        audit.observe([0], [False, None])
        first, second = audit.summary()
        self.assertTrue(first["inconsistent"])
        self.assertFalse(first["resolved"])
        self.assertEqual(first["sources"], [])
        self.assertEqual(first["marginals"], [0.0] * 3)
        self.assertEqual(first["confidence"], 0)
        self.assertFalse(second["inconsistent"])
        self.assertAlmostEqual(audit.recommend()["gain"], 1)
        audit.observe([1], [None, False])
        self.assertIsNone(audit.recommend())
        self.assertTrue(audit.summary()[0]["inconsistent"])
        self.assertEqual(audit.summary()[1]["sources"], [1])

    def test_log_likelihood_recovery_after_underflow(self):
        audit = Auditor(2, 1, max_sources=1, noise=0.001)
        prior = audit.summary()
        for vote in (True, False):
            for _ in range(1000):
                audit.observe([0], [vote])
            self.assertFalse(audit.summary()[0]["inconsistent"])
        self.assertEqual(audit.summary(), prior)

    def test_one_source_and_control_masks(self):
        only = Auditor(1, 1, noise=0)
        self.assertIsNone(only.recommend())
        only.observe([], [True])
        only.observe([0], [False])
        self.assertTrue(only.summary()[0]["resolved"])
        only.observe([0], [True])
        self.assertTrue(only.summary()[0]["inconsistent"])
        self.assertIsNone(only.recommend())

    def test_large_agent_group_and_no_cross_audit_state(self):
        a = Auditor(8, 100, noise=0)
        b = Auditor(8, 1, noise=0)
        self.assertAlmostEqual(a.recommend()["gain"], 100 * b.recommend()["gain"])
        a.observe([0, 1], [True] * 100)
        self.assertGreater(b.summary()[0]["marginals"][0], 0)
        self.assertEqual(a.summary()[99]["marginals"][0], 0)

    def test_tiny_scores_are_not_tied_with_zero(self):
        audit = Auditor(5, 1, max_sources=1, noise=0, costs=[1e17] * 5)
        audit.observe([0, 1, 2], [True])
        choice = audit.recommend()
        self.assertEqual(choice["mask"], [3])
        self.assertGreater(choice["score"], 0)
        self.assertEqual(choice, audit.recommend())

    def test_exact_confidence_does_not_repeat_useless_probes(self):
        audit = Auditor(5, 1, max_sources=1, noise=0.03, confidence=1)
        for _ in range(24):
            choice = audit.recommend()
            if choice is None:
                break
            self.assertGreater(choice["gain"], 0)
            audit.observe(choice["mask"], [4 not in choice["mask"]])
        self.assertEqual(audit.summary()[0]["sources"], [4])

    def test_invalid_inputs_and_atomic_updates(self):
        for options in (
            {"n_feeds": 0},
            {"n_feeds": 9},
            {"n_agents": False},
            {"max_sources": 0},
            {"noise": -1},
            {"noise": 0.5},
            {"noise": float("nan")},
            {"confidence": 0},
            {"confidence": 1.01},
            {"costs": [1]},
            {"costs": [1, -1]},
            {"costs": [float("inf"), 0]},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Auditor(**({"n_feeds": 2, "n_agents": 2} | options))
        a = Auditor(2, 2)
        prior = a.summary()
        for mask in ([-1], [2], [False], [0, 0], [1.0]):
            with self.assertRaises(ValueError):
                a.observe(mask, [True, False])
        for votes in ([None], [True, 1], ["pass", True], [None, None, None]):
            with self.assertRaises(ValueError):
                a.observe([0], votes)
        self.assertEqual(a.summary(), prior)


if __name__ == "__main__":
    unittest.main()
