"""Bayesian group testing for opaque tools that require all their inputs.

The auditor sees only the masks applied in a controlled environment and the
tools' observed responses. All feed IDs are zero-based. A probe affects every
agent, so one experiment can separate many candidate dependencies at once.
"""

from collections import Counter
from functools import lru_cache
from itertools import combinations
from math import exp, fsum, isclose, isfinite, log, log1p, log2


def _entropy(p: float) -> float:
    """Binary entropy in bits, with limits at zero and one."""
    if p <= 0 or p >= 1:
        return 0.0
    return -p * log2(p) - (1 - p) * log2(1 - p)


def _encode(indices):
    return sum(1 << index for index in indices)


def _subsets(n, limit):
    return tuple(group for size in range(1, limit + 1) for group in combinations(range(n), size))


@lru_cache(maxsize=36)
def _design(n, limit):
    """Share only the fixed experimental design across independent audits."""
    sources = _subsets(n, limit)
    routes = tuple(map(_encode, sources))
    multi = len(routes) - n
    prior = (0.65 / n,) * n + (0.35 / multi,) * multi if multi else (1.0 / n,) * n
    # An empty mask always passes and a full mask always fails. Neither
    # distinguishes hypotheses, though both are useful as manual controls.
    probes = _subsets(n, n - 1)
    passing = tuple(
        tuple(j for j, route in enumerate(routes) if not route & mask)
        for mask in map(_encode, probes)
    )
    return sources, routes, prior, probes, passing


def _finite(x):
    return type(x) in (int, float) and isfinite(x)


class Auditor:
    """Infer stable input sets from independent noisy Boolean responses.

    An agent approves iff no required source is masked, with independent
    probability `noise` of flipping the result. The prior gives singles 65%
    total mass and splits the rest equally among larger sets. If only singles
    are allowed they have equal probability. Confidence is conditional on
    these assumptions and says nothing about the correctness of a source.
    """

    def __init__(
        self,
        n_feeds: int,
        n_agents: int,
        max_sources: int = 2,
        noise: float = 0.03,
        costs: list[float] | None = None,
        confidence: float = 0.95,
    ):
        if type(n_feeds) is not int or not 1 <= n_feeds <= 8:
            raise ValueError("n_feeds must be an integer from 1 to 8")
        if type(n_agents) is not int or n_agents < 1:
            raise ValueError("n_agents must be a positive integer")
        if type(max_sources) is not int or max_sources < 1:
            raise ValueError("max_sources must be a positive integer")
        if not _finite(noise) or not 0 <= noise < 0.5:
            raise ValueError("noise must be in [0, 0.5)")
        if not _finite(confidence) or not 0 < confidence <= 1:
            raise ValueError("confidence must be in (0, 1]")
        unit_cost = (0.1,) * n_feeds if costs is None else tuple(costs)
        if (
            len(unit_cost) != n_feeds
            or any(not _finite(c) or c < 0 for c in unit_cost)
            or not isfinite(sum(unit_cost))
        ):
            raise ValueError("Provide one finite nonnegative cost per feed")
        self.n_feeds, self.n_agents = n_feeds, n_agents
        self.noise, self.confidence = noise, confidence
        self._log_ratio = log(noise) - log1p(-noise) if noise else None
        self._noise_entropy = _entropy(noise)
        (self._sources, self._routes, self._prior, self._probes, self._passing) = _design(
            n_feeds, min(n_feeds, max_sources)
        )
        self._costs = tuple(1.0 + fsum(unit_cost[i] for i in group) for group in self._probes)
        self._errors = [(0,) * len(self._routes)] * n_agents

    def observe(self, mask: list[int], passed: list[bool | None]) -> None:
        """Record a probe. True means approval and None means no observation."""
        if any(type(i) is not int or not 0 <= i < self.n_feeds for i in mask) or len(
            set(mask)
        ) != len(mask):
            raise ValueError("mask must contain distinct zero-based feed IDs")
        if len(passed) != self.n_agents or any(
            v is not None and type(v) is not bool for v in passed
        ):
            raise ValueError("Provide one Boolean or None per agent")
        bits = _encode(mask)
        prediction = tuple(not route & bits for route in self._routes)
        # With fixed symmetric noise, the mismatch counts are sufficient
        # statistics. Keeping integers lets a later probe revive a hypothesis
        # even if its floating-point probability temporarily underflowed.
        self._errors = [
            previous
            if vote is None
            else tuple(old + (guess != vote) for old, guess in zip(previous, prediction))
            for previous, vote in zip(self._errors, passed)
        ]

    def _posterior(self, errors):
        if self._log_ratio is None:
            weights = [p if e == 0 else 0.0 for e, p in zip(errors, self._prior)]
        else:
            # Remove the common log likelihood of the best-fitting route.
            best = min(errors)
            weights = [p * exp((e - best) * self._log_ratio) for e, p in zip(errors, self._prior)]
        total = fsum(weights)
        if not total:  # Impossible observations under the exact model.
            return ()
        return tuple(w / total for w in weights)

    def recommend(self) -> dict | None:
        """Choose maximal expected information per cost over all valid agents.

        For each agent the gain is H(observation) - H(flip noise). Identical
        histories need only one calculation. A noisy probe may be repeated.
        Stop once every consistent posterior has reached the confidence target.
        Resolve exact-model contradictions by starting a new, revised audit.
        """
        beliefs = [(self._posterior(e), count) for e, count in Counter(self._errors).items()]
        if not any(p and max(p) < self.confidence for p, _ in beliefs):
            return None
        gains = [0.0] * len(self._probes)
        for probabilities, count in beliefs:
            if not probabilities:
                continue
            for j, passing in enumerate(self._passing):
                p = fsum(map(probabilities.__getitem__, passing))
                if 0 < p < 1:
                    q = self.noise + (1 - 2 * self.noise) * p
                    gains[j] += count * max(0.0, _entropy(q) - self._noise_entropy)
        # A fixed decimal cutoff can tie tiny informative gains with zero.
        # Only break relative ties by cost, then by the stable mask order.
        scores = [g / cost for g, cost in zip(gains, self._costs)]
        best = max(scores, default=0.0)
        if not best:
            return None
        ties = (j for j, score in enumerate(scores) if isclose(score, best, rel_tol=1e-13))
        k = min(ties, key=self._costs.__getitem__)
        cost = self._costs[k]
        return {
            "mask": list(self._probes[k]),
            "gain": gains[k],
            "cost": cost,
            "score": gains[k] / cost,
        }

    def summary(self) -> list[dict]:
        """Return posterior modes and feed inclusion probabilities in agent order.

        A contradiction at zero noise has no posterior. Its empty source list
        and zero-valued fields are sentinels, indicated by inconsistent=True.
        """
        result = []
        for errors in self._errors:
            p = self._posterior(errors)
            if not p:
                result.append(
                    {
                        "sources": [],
                        "confidence": 0.0,
                        "marginals": [0.0] * self.n_feeds,
                        "entropy": 0.0,
                        "alternatives": [],
                        "resolved": False,
                        "inconsistent": True,
                    }
                )
                continue
            ranked = sorted(range(len(p)), key=p.__getitem__, reverse=True)
            best = ranked[0]
            marginals = [
                fsum(p[j] for j, route in enumerate(self._routes) if route & (1 << i))
                for i in range(self.n_feeds)
            ]
            result.append(
                {
                    "sources": list(self._sources[best]),
                    "confidence": p[best],
                    "marginals": marginals,
                    "entropy": -fsum(w * log2(w) for w in p if w > 0),
                    "alternatives": [
                        {"sources": list(self._sources[j]), "probability": p[j]}
                        for j in ranked[:3]
                        if p[j] > 0
                    ],
                    "resolved": p[best] >= self.confidence,
                    "inconsistent": False,
                }
            )
        return result
