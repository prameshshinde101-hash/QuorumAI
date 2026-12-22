"""Learn the risk that a checkpoint is incomplete from votes and inferred routes.

The model has no access to the simulator's hidden routes or current checkpoint.
Historical labels are required only by fit(). A probability is an estimate for
the training distribution, not a guarantee that a checkpoint can be restored.
"""

from dataclasses import dataclass
from math import exp, fsum, isfinite, log, log1p, prod, sqrt


FEATURE_NAMES = (
    "rejection_rate",
    "feed_balanced_rejection_rate",
    "expected_distinct_feeds",
    "expected_feeds_with_approval",
    "feed_concentration",
    "mixed_vote_exposure",
    "mean_route_confidence",
    "concentrated_rejections",
    "unanimous_approval",
    "unanimous_rejection",
)


def _probability(value: float) -> float:
    # A sum of many posterior probabilities can round just above one.
    if not isfinite(value) or not -1e-12 <= value <= 1 + 1e-12:
        raise ValueError("Expected a probability between zero and one")
    return min(1.0, max(0.0, value))


def features(passed: list[bool], summary: list[dict]) -> list[float]:
    """Build permutation-invariant features with no simulation truth.

    Under independent route posteriors, the chance a feed is used is one
    minus the chance every agent avoids it. For the balanced rejection
    rate, each feed gets this much weight regardless of how many agents
    repeat its report. Mixed exposure measures whether both passing and
    failing agents likely depend on that feed. A failure from a multi-feed
    agent need not implicate *every* feed it reads.
    """
    if not passed or len(summary) != len(passed) or not all(isinstance(v, bool) for v in passed):
        raise ValueError("Supply a boolean vote and a route summary for each agent")
    routes = [[_probability(p) for p in row["marginals"]] for row in summary]
    width = len(routes[0])
    if not width or any(len(route) != width for route in routes):
        raise ValueError("Every route must describe the same nonempty feed set")

    n = len(passed)
    rejected = n - sum(passed)
    reject_rate = rejected / n
    confidence = fsum(_probability(row["confidence"]) for row in summary) / n
    used = approved = mixed = balanced = mass = squared_mass = 0.0
    for probabilities in zip(*routes):
        exposure = fsum(probabilities)
        if not exposure:
            continue
        present = 1 - prod(1 - p for p in probabilities)
        supporting = 1 - prod(1 - p for p, ok in zip(probabilities, passed) if ok)
        negative_share = fsum(p for p, ok in zip(probabilities, passed) if not ok) / exposure
        used += present
        approved += supporting
        balanced += present * negative_share
        mixed += present * 4 * negative_share * (1 - negative_share)
        mass += exposure
        squared_mass += exposure * exposure

    # The Herfindahl index of feed exposure is 1 for one shared feed and
    # 1/k for k equally represented feeds. Unknown routing adds no evidence.
    concentration = squared_mass / (mass * mass) if mass else 0.0
    return [
        reject_rate,
        balanced / used if used else reject_rate,
        used,
        approved,
        concentration,
        mixed / used if used else 0.0,
        confidence,
        concentration * reject_rate,
        float(rejected == 0),
        float(rejected == n),
    ]


def _sigmoid(z: float) -> float:
    t = exp(-abs(z))
    return 1 / (1 + t) if z >= 0 else t / (1 + t)


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _solve(matrix, rhs):
    """Eliminate in place on the small positive definite Newton system."""
    n = len(rhs)
    for k in range(n):
        pivot = matrix[k][k]
        if pivot <= 0 or not isfinite(pivot):
            raise ArithmeticError("Ill-conditioned logistic fit")
        for i in range(k + 1, n):
            factor = matrix[i][k] / pivot
            for j in range(k + 1, n):
                matrix[i][j] -= factor * matrix[k][j]
            rhs[i] -= factor * rhs[k]
    for k in reversed(range(n)):
        rhs[k] = (rhs[k] - _dot(matrix[k][k + 1 :], rhs[k + 1 :])) / matrix[k][k]
    return rhs


def _numbers(values) -> tuple[float, ...]:
    if (
        not isinstance(values, (tuple, list))
        or not values
        or not all(isinstance(x, (float, int)) and isfinite(x) for x in values)
    ):
        raise ValueError("Expected a nonempty vector of finite numbers")
    return tuple(map(float, values))


@dataclass(frozen=True)
class RiskModel:
    """Standardized, L2-regularized binary logistic regression."""

    means: tuple[float, ...]
    scales: tuple[float, ...]
    coefficients: tuple[float, ...]
    intercept: float

    @classmethod
    def fit(cls, rows: list[tuple[list[float], int]]) -> "RiskModel":
        """Fit a damped Newton model. Label 1 means incomplete.

        The objective is summed log loss plus half the squared slope norm.
        One pseudo-observation per class at the feature mean stabilizes the
        intercept, including in small samples with only one observed label.
        """
        if not rows:
            raise ValueError("Training requires at least one example")
        xs = [_numbers(row) for row, _ in rows]
        ys = [label for _, label in rows]
        if any(len(x) != len(xs[0]) for x in xs) or any(y not in (0, 1) for y in ys):
            raise ValueError("Expected equal-width features and binary labels")
        n = len(xs)
        width = len(xs[0]) + 1
        means = tuple(fsum(col) / n for col in zip(*xs))
        scales = []
        for col, mean in zip(zip(*xs), means):
            sd = sqrt(fsum((value - mean) ** 2 for value in col) / n)
            scales.append(sd if sd > 1e-10 else 1.0)
        data = [
            ((1.0, *((x - m) / s for x, m, s in zip(row, means, scales))), y)
            for row, y in zip(xs, ys)
        ]
        center = (1.0,) + (0.0,) * len(means)
        data.extend([(center, 0), (center, 1)])
        positives = sum(ys)
        w = [log((positives + 1) / (n - positives + 1))] + [0.0] * len(means)

        def objective(weights):
            value = _dot(weights[1:], weights[1:]) / 2
            for row, target in data:
                z = _dot(row, weights)
                value += log1p(exp(-abs(z))) + max(0.0, -z if target else z)
            return value

        loss = objective(w)
        for _ in range(40):
            grad = [0.0, *w[1:]]
            hessian = [[0.0] * width for _ in range(width)]
            for j in range(1, width):
                hessian[j][j] = 1.0
            for x, y in data:
                p = _sigmoid(_dot(w, x))
                variance = p * (1 - p)
                for j, xj in enumerate(x):
                    grad[j] += (p - y) * xj
                    weighted = variance * xj
                    h = hessian[j]
                    for k in range(j + 1):
                        h[k] += weighted * x[k]
            for j in range(width):
                for k in range(j):
                    hessian[k][j] = hessian[j][k]
            step = _solve(hessian, grad.copy())
            improvement = _dot(grad, step)
            if improvement < 1e-9:
                break
            # Backtracking keeps the objective decreasing on imbalanced data.
            rate = 1.0
            while rate > 1e-8:
                trial = [a - rate * b for a, b in zip(w, step)]
                candidate = objective(trial)
                if candidate <= loss - 1e-4 * rate * improvement:
                    loss, w = candidate, trial
                    break
                rate *= 0.5
            else:
                break
        return cls(means, tuple(scales), tuple(w[1:]), w[0])

    def predict(self, features: list[float]) -> float:
        """Estimate P(incomplete | observed approvals, route summaries)."""
        values = _numbers(features)
        if len(values) != len(self.means):
            raise ValueError("Feature width differs from fitted model")
        x = ((v - m) / s for v, m, s in zip(values, self.means, self.scales))
        return _sigmoid(self.intercept + _dot(self.coefficients, x))

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "means": list(self.means),
            "scales": list(self.scales),
            "coefficients": list(self.coefficients),
            "intercept": self.intercept,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RiskModel":
        if not isinstance(d, dict) or d.get("version") != 1:
            raise ValueError("Unsupported risk model format")
        means = _numbers(d.get("means"))
        scales = _numbers(d.get("scales"))
        coefficients = _numbers(d.get("coefficients"))
        intercept = _numbers([d.get("intercept")])[0]
        if len(means) != len(scales) or len(means) != len(coefficients) or min(scales) <= 0:
            raise ValueError("Invalid risk model dimensions or scale")
        return cls(means, scales, coefficients, intercept)


def choose_action(
    risk: float,
    check_cost: float = 1.0,
    false_approval_cost: float = 20.0,
    false_hold_cost: float = 4.0,
) -> dict:
    """Minimize expected cost. Ties favor a perfect simulated check, then hold."""
    if not isfinite(risk) or not 0 <= risk <= 1:
        raise ValueError("Risk must be between zero and one")
    if any(not isfinite(c) or c < 0 for c in (check_cost, false_approval_cost, false_hold_cost)):
        raise ValueError("Costs must be nonnegative and finite")
    losses = {
        "approve": risk * false_approval_cost,
        "hold": (1 - risk) * false_hold_cost,
        "verify": check_cost,
    }
    action = min(("verify", "hold", "approve"), key=losses.get)
    return {"action": action, "losses": losses}
