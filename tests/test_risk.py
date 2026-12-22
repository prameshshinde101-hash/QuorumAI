import json
import math
import unittest

from quorum.risk import FEATURE_NAMES, RiskModel, choose_action, features


def route(*marginals, confidence=1.0):
    return {"marginals": list(marginals), "confidence": confidence}


def named(votes, routes):
    return dict(zip(FEATURE_NAMES, features(votes, routes), strict=True))


class RiskFeaturesTests(unittest.TestCase):
    def test_repeated_approval_cannot_outweigh_the_other_feed(self):
        votes = [True, True, True, False]
        routes = [route(1, 0)] * 3 + [route(0, 1)]
        x = named(votes, routes)
        self.assertEqual(x["rejection_rate"], 0.25)
        self.assertEqual(x["feed_balanced_rejection_rate"], 0.5)
        self.assertEqual(x["expected_distinct_feeds"], 2)
        self.assertEqual(x["expected_feeds_with_approval"], 1)
        self.assertEqual(x["feed_concentration"], 0.75**2 + 0.25**2)
        self.assertEqual(x["mixed_vote_exposure"], 0)

    def test_ambiguity_and_mixed_votes(self):
        # Each agent uses one of the two feeds with equal probability.
        routes = [route(0.5, 0.5, confidence=0.5)] * 2
        x = named([True, False], routes)
        self.assertEqual(x["expected_distinct_feeds"], 1.5)
        self.assertEqual(x["expected_feeds_with_approval"], 1)
        self.assertEqual(x["mixed_vote_exposure"], 1)
        self.assertEqual(x["mean_route_confidence"], 0.5)

    def test_inconsistent_routes_have_finite_features(self):
        x = named([False], [route(0, 0, confidence=0.0)])
        self.assertTrue(all(math.isfinite(v) for v in x.values()))
        self.assertEqual(x["feed_balanced_rejection_rate"], 1)
        self.assertEqual(x["expected_distinct_feeds"], 0)

    def test_agent_and_feed_order_invariance(self):
        a = features([True, False, False], [route(1, 0), route(1, 1), route(0, 1)])
        b = features([False, True, False], [route(1, 0), route(0, 1), route(1, 1)])
        self.assertEqual(a, b)

    def test_bad_feature_inputs(self):
        for votes, routes in [
            ([], []),
            ([None], [route(1)]),
            ([True], []),
            ([True, True], [route(1), route(1, 0)]),
            ([True], [route(-0.1, 1)]),
            ([True], [route(1, confidence=math.nan)]),
        ]:
            with self.subTest(votes=votes, routes=routes), self.assertRaises(ValueError):
                features(votes, routes)


class RiskModelTests(unittest.TestCase):
    def test_distinguishes_unanimous_votes_with_different_evidence(self):
        shared = features([True, True], [route(1, 0), route(1, 0)])
        separate = features([True, True], [route(1, 0), route(0, 1)])
        train = [(shared, 1)] * 20 + [(shared, 0)] * 80 + [(separate, 0)] * 100
        model = RiskModel.fit(train)
        self.assertEqual(choose_action(model.predict(shared))["action"], "verify")
        self.assertEqual(choose_action(model.predict(separate))["action"], "approve")

    def test_loss_gradient_at_solution(self):
        rows = [([i, i * i, 10.0], int(i > 1 or i == -2)) for i in range(-5, 8)]
        model = RiskModel.fit(rows)
        gradient = list(model.coefficients)
        bias = 2 * model.predict(list(model.means)) - 1  # Two pseudo-examples
        for x, y in rows:
            error = model.predict(x) - y
            bias += error
            for i, value in enumerate(x):
                gradient[i] += error * (value - model.means[i]) / model.scales[i]
        self.assertLess(max(abs(g) for g in [*gradient, bias]), 1e-4)

    def test_one_class_and_constant_features(self):
        for label, expected in [(1, 11 / 12), (0, 1 / 12)]:
            model = RiskModel.fit([([2, 2], label)] * 10)
            self.assertAlmostEqual(model.predict([2, 2]), expected)

    def test_deterministic_and_stable_at_extremes(self):
        rows = [([-1, -1], 0), ([1, 1], 1)] * 20
        m = RiskModel.fit(rows)
        self.assertEqual(RiskModel.fit(rows), m)
        self.assertEqual(m.predict([-1e6, -1e6]), 0)
        self.assertEqual(m.predict([1e6, 1e6]), 1)

    def test_json_round_trip_and_invalid_model(self):
        m = RiskModel.fit([([1, 2], 1), ([2, 1], 0)])
        d = json.loads(json.dumps(m.to_dict(), allow_nan=False))
        self.assertEqual(m, RiskModel.from_dict(d))
        for bad in [
            {"version": 2},
            {"scales": [0, 1]},
            {"coefficients": [1]},
            {"intercept": math.inf},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                RiskModel.from_dict({**d, **bad})

    def test_bad_training_and_prediction_data(self):
        for rows in [[], [([], 0)], [([0], 2)], [([1], 0), ([1, 2], 1)], [([math.nan], 1)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                RiskModel.fit(rows)
        model = RiskModel.fit([([1], 0)])
        for bad in [[1, 2], [math.inf]]:
            with self.assertRaises(ValueError):
                model.predict(bad)


class DecisionTests(unittest.TestCase):
    def test_cost_tradeoff(self):
        self.assertEqual(choose_action(0.01)["action"], "approve")
        self.assertEqual(choose_action(0.05)["action"], "verify")
        self.assertEqual(choose_action(0.75)["action"], "verify")
        self.assertEqual(choose_action(0.90)["action"], "hold")
        self.assertEqual(choose_action(0.1, check_cost=5)["action"], "approve")
        self.assertEqual(choose_action(0.1, false_hold_cost=0.1)["action"], "hold")
        self.assertEqual(choose_action(0.5)["losses"], {"approve": 10, "hold": 2, "verify": 1})

    def test_invalid_cost_or_risk(self):
        for args in [(-0.1,), (1.1,), (math.nan,), (0.1, -1), (0.1, 2, math.inf)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                choose_action(*args)


if __name__ == "__main__":
    unittest.main()
