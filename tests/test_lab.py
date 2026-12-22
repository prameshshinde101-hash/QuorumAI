"""Offline end-to-end checks for the experiment, replay and paired benchmark."""

import json
import unittest
from math import sqrt
from statistics import mean, stdev
from unittest.mock import Mock, patch

from quorum import benchmark, lab
from quorum.risk import RiskModel


DESIGNS = ("adaptive", "individual", "fixed", "random")


def methods(report):
    return {row["key"]: row for row in report["methods"]}


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, _ = benchmark.load()

    def test_presets_recover_routes_and_account_for_each_probe(self):
        for name in lab.SCENARIOS:
            with self.subTest(scenario=name):
                result = lab.experiment(
                    dict(scenario=name, noise=0, confidence=1, budget=24), self.model
                )
                trace = result["steps"]
                self.assertLess(len(trace), 24)
                self.assertEqual(result["route_accuracy"], 1)
                self.assertAlmostEqual(result["cost"], sum(s["cost"] for s in trace))
                self.assertEqual(trace[-1]["resolved"], len(result["votes"]))
                routes = result["truth"]["routes"]
                self.assertEqual([s["sources"] for s in trace[-1]["summary"]], routes)
                for step in trace:
                    self.assertEqual(
                        step["passed"], [set(step["mask"]).isdisjoint(r) for r in routes]
                    )
                    self.assertAlmostEqual(step["cost"], 1 + 0.1 * len(step["mask"]))

    def test_hidden_checkpoint_status_cannot_change_the_policy(self):
        # Same evidence, opposite truth. Only a direct check may separate them.
        for bad, good in (("shared", "healthy"), ("stale", "independent")):
            for risk, action in ((0.01, "approve"), (0.5, "verify"), (0.99, "hold")):
                with self.subTest(bad=bad, action=action):
                    policy = Mock()
                    policy.predict.return_value = risk
                    x, y = [lab.experiment(dict(scenario=s, noise=0), policy) for s in (bad, good)]
                    self.assertNotEqual(x["truth"]["missing"], y["truth"]["missing"])
                    for field in ("votes", "steps", "decision"):
                        self.assertEqual(x[field], y[field])
                    self.assertEqual(len(policy.predict.call_args_list), 2)
                    self.assertEqual(*policy.predict.call_args_list)
                    self.assertEqual(x["decision"]["action"], action)
                    if action == "verify":
                        self.assertEqual((x["final"], y["final"]), ("hold", "approve"))
                        self.assertTrue(x["correct"] and y["correct"])
                    else:
                        self.assertEqual(x["final"], y["final"])
                        self.assertNotEqual(x["correct"], y["correct"])

    def test_observationally_equivalent_wiring_is_ambiguous(self):
        # The first adaptive probe masks both 0 and 1 under the default design.
        # If we stop here, neither the policy nor the posterior may distinguish them.
        with patch.object(
            lab, "scenario", side_effect=[lab.World([[i]] * 5, [True] * 5, None) for i in (0, 1)]
        ):
            a, b = [lab.experiment(dict(noise=0, budget=1), self.model) for _ in range(2)]
        self.assertNotEqual(a["truth"]["routes"], b["truth"]["routes"])
        self.assertEqual(a["steps"], b["steps"])
        self.assertEqual(a["decision"], b["decision"])
        self.assertEqual(a["steps"][0]["resolved"], 0)

    def test_stopping_is_independent_of_trace_collection(self):
        c = lab.config(dict(scenario="independent", budget=24, noise=0))
        world = lab.scenario(c)
        for design in DESIGNS:
            with self.subTest(design=design):
                quiet = lab.run_probes(world, c, 10, design)
                verbose = lab.run_probes(world, c, 10, design, trace=True)
                self.assertEqual(quiet[:3], verbose[:3])
                self.assertEqual(quiet[3], [])
                self.assertEqual(verbose[1], len(verbose[3]))
                self.assertTrue(all(step["resolved"] < 5 for step in verbose[3][:-1]))
                if design in ("adaptive", "individual"):
                    self.assertLess(verbose[1], c["budget"])

    def test_seeded_noise_is_paired_across_designs_and_respects_budget(self):
        c = lab.config(dict(scenario="mixed", budget=6, noise=0.3, confidence=1))
        w = lab.scenario(c)

        def errors(design, seed):
            _, count, _, history = lab.run_probes(w, c, seed, design, trace=True)
            self.assertEqual(count, c["budget"])
            return [
                ok != set(step["mask"]).isdisjoint(route)
                for step in history
                for ok, route in zip(step["passed"], w.routes)
            ]

        baseline = errors("adaptive", 42)
        self.assertTrue(any(baseline) and not all(baseline))
        for design in DESIGNS:
            self.assertEqual(errors(design, 42), baseline)
        self.assertNotEqual(errors("adaptive", 43), baseline)

    def test_replay_reconstructs_every_step_without_hidden_fields(self):
        cfg = dict(
            scenario="custom",
            agents=7,
            feeds=6,
            max_sources=3,
            noise=0.07,
            seed=343,
            confidence=0.97,
            check_cost=0.75,
            budget=12,
        )
        result = lab.experiment(cfg, self.model)
        self.assertEqual(result, lab.experiment(cfg, self.model))
        data = {k: cfg[k] for k in ("feeds", "max_sources", "noise", "confidence", "check_cost")}
        data.update(votes=result["votes"], probes=[])
        replay = lab.replay(data, self.model)
        for step in result["steps"]:
            self.assertEqual(replay["next_probe"]["mask"], step["mask"])
            data["probes"].append({"mask": step["mask"], "passed": step["passed"]})
            replay = lab.replay(json.loads(json.dumps(data)), self.model)
            self.assertEqual(replay["summary"], step["summary"])
        self.assertEqual(replay["decision"], result["decision"])
        self.assertNotIn("truth", replay)
        self.assertNotIn("final", replay)

    def test_contradictions_and_missing_data_request_verification(self):
        first = dict(mask=[0], passed=[False, True])
        for votes, probes in (
            ([None, True], [first]),
            ([True, False], []),
            ([True, True], [first, dict(mask=[0], passed=[True, None])]),
        ):
            model = Mock()
            result = lab.replay(
                dict(feeds=2, max_sources=1, noise=0, votes=votes, probes=probes), model
            )
            self.assertEqual(result["decision"]["action"], "verify")
            self.assertIsNone(result["decision"]["risk"])
            model.predict.assert_not_called()

    def test_reviewer_receives_only_reports_and_no_synthetic_flips(self):
        def review(records):
            for rows in records:
                for report in rows:
                    self.assertEqual(set(report), set(lab.PARTS))
            return [all(all(r.values()) for r in rows) for rows in records]

        reviewer = Mock(model="fake-local")
        reviewer.review.side_effect = review
        c = dict(scenario="mixed", noise=0.3, budget=4)
        lab.experiment(c, self.model, reviewer)
        reviewer.review.assert_not_called()
        result = lab.experiment({**c, "mode": "llm"}, self.model, reviewer)
        self.assertEqual(reviewer.review.call_count, 1 + len(result["steps"]))
        self.assertEqual(result["model"], "fake-local")
        self.assertEqual(result["votes"], [True, True, True, False, False])
        for step in result["steps"]:
            self.assertEqual(
                step["passed"], [set(step["mask"]).isdisjoint(r) for r in result["truth"]["routes"]]
            )

    def test_bad_config_and_malformed_replays(self):
        for raw in (
            {"scenario": "unknown"},
            {"agents": True},
            {"extra": 1},
            {"mode": "llm"},
            {"scenario": "custom", "agents": 101},
            {"noise": float("nan")},
            {"scenario": "custom", "feeds": 2, "max_sources": 3},
        ):
            with self.assertRaises(ValueError):
                lab.experiment(raw, self.model)
        for probes in (
            None,
            [1],
            [{}],
            [{}] * 65,
            [{"mask": [2], "passed": [True, False]}],
            [{"mask": [0], "passed": [True]}],
            [{"mask": [0], "passed": [0, 1]}],
        ):
            with self.assertRaises(ValueError):
                lab.replay(dict(votes=[True, True], feeds=2, probes=probes), self.model)


class BenchmarkTests(unittest.TestCase):
    def test_invalid_experiment_limits(self):
        for options in ({"count": 0}, {"count": True}, {"seed": -1}, {"seed": 2.5}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                benchmark.train(**options)
        models = benchmark.load()
        for budget in (0, 25, True, 2.5):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                benchmark.evaluate(models, count=1, budget=budget)

    def test_three_round_comparison_matches_saved_run(self):
        path = benchmark.DATA.parent / "agent_run" / "three_probe_benchmark.json"
        recorded = json.loads(path.read_bytes())
        result = benchmark.evaluate(benchmark.load(), count=500, seed=2026, budget=3)
        self.assertEqual(result["incomplete"], recorded["incomplete"])
        for method in DESIGNS:
            row = methods(result)[method]
            expected = methods(recorded)[method]
            self.assertEqual(row["probes"], 3 * result["count"])
            for field in (
                "hits",
                "checks",
                "false_approvals",
                "false_holds",
                "loss",
                "predictions",
            ):
                self.assertEqual(row[field], expected[field], (method, field))
            for field in ("avg_probe_cost", "brier"):
                self.assertAlmostEqual(row[field], expected[field], msg=(method, field))

    def test_reproducible_training_and_fair_baselines(self):
        record = benchmark.train(42, seed=61)
        self.assertEqual(record, benchmark.train(42, seed=61))
        models = tuple(RiskModel.from_dict(record[k]) for k in ("model", "blind"))
        first = benchmark.evaluate(models, count=12, seed=13)
        self.assertEqual(first, benchmark.evaluate(models, count=12, seed=13))
        changed = benchmark.evaluate(models, count=12, seed=13, noise=0.2, budget=2)
        self.assertEqual(first["incomplete"], changed["incomplete"])
        for key in ("majority", "votes", "all"):
            self.assertEqual(methods(first)[key], methods(changed)[key])
        for row in first["methods"]:
            self.assertEqual(
                row["loss"], 20 * row["false_approvals"] + 4 * row["false_holds"] + row["checks"]
            )
            self.assertAlmostEqual(row["avg_loss"], row["loss"] / first["count"])
            if row["key"] in DESIGNS:
                self.assertAlmostEqual(row["route_accuracy"], row["hits"] / (5 * first["count"]))
            else:
                self.assertIsNone(row["route_accuracy"])

    def test_known_paired_losses_and_standard_error(self):
        # Cross unanimous yes/no with both target labels. Cost of verification
        # is 1, wrong approval costs 20, and wrong hold costs 4.
        cases = [
            lab.World([[i] for i in range(5)], [ok] * 5, missing)
            for ok in (True, False)
            for missing in ("weights-1", None)
        ]
        policy, blind = Mock(), Mock()
        policy.predict.side_effect = lambda x: x[0]
        blind.predict.side_effect = lambda x: 0.02 if x[0] else 0.5
        with patch.object(benchmark, "random_world", side_effect=cases):
            report = benchmark.evaluate((policy, blind), count=4, noise=0, budget=24)
        rows = methods(report)
        self.assertEqual(report["incomplete"], 2)
        self.assertEqual(rows["adaptive"]["loss"], 24)
        self.assertEqual(rows["majority"]["loss"], 24)
        self.assertEqual(rows["votes"]["loss"], 22)
        self.assertEqual(rows["votes"]["checks"], 2)
        self.assertEqual(rows["all"]["loss"], 4)
        self.assertEqual(rows["all"]["accuracy"], 1)
        self.assertAlmostEqual(rows["adaptive"]["brier"], 0.5)
        differences = [20 - 1, 0 - 1, 0 - 20, 4 - 0]
        paired = report["paired_loss_vs_votes"]
        self.assertAlmostEqual(paired["mean"], mean(differences))
        self.assertAlmostEqual(paired["standard_error"], stdev(differences) / sqrt(len(cases)))

    def test_abstention_does_not_count_as_a_perfect_probability(self):
        report = benchmark.evaluate(benchmark.load(), count=1, budget=1, noise=0.3)
        adaptive = methods(report)["adaptive"]
        self.assertEqual(adaptive["checks"], 1)
        self.assertIsNone(adaptive["brier"])
        self.assertIsNone(report["paired_loss_vs_votes"]["standard_error"])


if __name__ == "__main__":
    unittest.main()
