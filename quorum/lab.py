"""Checkpoint simulation, controlled experiments and audit replay.

Only the simulation sees the wiring. The auditor sees masks and answers.
The risk layer sees initial votes and the auditor's posteriors. Hidden
checkpoint truth is available only to the verifier and scoring routines.
"""

from dataclasses import dataclass
from random import Random

from .inference import Auditor
from .risk import features, choose_action

PARTS = ("weights-0", "weights-1", "optimizer", "step")
FEEDS = (
    "Manifest",
    "Worker log",
    "Index",
    "Object listing",
    "Replica",
    "Snapshot",
    "Inventory",
    "Journal",
)
SCENARIOS = {
    "shared": ("Shared stale feed", "All five agents approve an incomplete checkpoint."),
    "independent": ("Separate feeds", "Each agent reads a different inventory."),
    "mixed": ("Overlapping sources", "Some agents need two feeds. A majority may still be wrong."),
    "healthy": ("Shared accurate feed", "Can a shared source still be right?"),
    "stale": ("All feeds stale", "Even distinct inputs can share the same error."),
    "custom": ("Random network", "Generate a seeded network at a different scale."),
}
DEFAULT = dict(
    scenario="shared",
    agents=5,
    feeds=5,
    max_sources=2,
    noise=0.03,
    confidence=0.95,
    budget=10,
    seed=42,
    check_cost=1.0,
    mode="sim",
)


def config(raw):
    if not isinstance(raw, dict) or raw.keys() - DEFAULT.keys():
        raise ValueError("Invalid configuration keys")
    c = {**DEFAULT, **raw}
    if c["scenario"] not in tuple(SCENARIOS) or c["mode"] not in ("sim", "llm"):
        raise ValueError("Unknown scenario or reviewer")
    for key, low, high in (
        ("agents", 2, 100),
        ("feeds", 2, 8),
        ("max_sources", 1, 3),
        ("seed", 0, 999999999),
        ("budget", 1, 24),
    ):
        if type(c[key]) is not int or not low <= c[key] <= high:
            raise ValueError(f"{key} must be an integer from {low} to {high}")
    for key, low, high in (("confidence", 0.51, 1), ("noise", 0, 0.3), ("check_cost", 0.01, 10)):
        if type(c[key]) not in (float, int) or not low <= c[key] <= high:
            raise ValueError(f"{key} must be between {low} and {high}")
    if c["scenario"] != "custom":
        c.update(agents=5, feeds=5, max_sources=2)
    if c["max_sources"] > c["feeds"]:
        raise ValueError("Maximum sources must not exceed the feed count")
    if c["mode"] == "llm" and (c["agents"] > 8 or c["budget"] > 12):
        raise ValueError("Use up to 8 agents and 12 probes in local model mode")
    return c


@dataclass
class World:
    routes: list
    reads: list
    missing: str | None

    def votes(self, feeds, reviewer=None):
        if reviewer is None:
            return [all(feeds[j] for j in r) for r in self.routes]
        reports = [{p: ok or p != "weights-1" for p in PARTS} for ok in feeds]
        return reviewer.review([[reports[j] for j in r] for r in self.routes])


def random_world(rng, n=5, k=5, limit=2, family=None):
    """Vary sharing separately from truth. Some reporting errors hit all feeds."""
    family = family or rng.choice(["single", "clusters", "separate", "mixed"])
    pool = rng.sample(range(k), k)
    routes = []
    for i in range(n):
        if family == "single":
            route = [pool[0]]
        elif family == "clusters":
            route = [rng.choice(pool[:2])]
        elif family == "separate":
            route = [pool[i % k]]
        else:
            route = rng.sample(pool, rng.randint(1, limit))
        routes.append(sorted(route))
    bad = rng.random() < 0.35
    common = rng.random() < 0.035
    reads = [bad if common or rng.random() < (0.24 if bad else 0.09) else not bad for _ in range(k)]
    return World(routes, reads, "weights-1" if bad else None)


def scenario(c):
    s = c["scenario"]
    if s == "custom":
        return random_world(Random(c["seed"]), c["agents"], c["feeds"], c["max_sources"], "mixed")
    if s == "mixed":
        return World(
            [[0], [0, 2], [2], [1, 4], [3, 4]], [True, False, True, True, False], "weights-1"
        )
    routes = [[2] for _ in range(5)] if s in ("shared", "healthy") else [[i] for i in range(5)]
    return World(routes, [True] * 5, None if s in ("independent", "healthy") else "weights-1")


def run_probes(world, c, seed, strategy="adaptive", reviewer=None, trace=False):
    k = len(world.reads)
    a = Auditor(k, len(world.routes), c["max_sources"], c["noise"], confidence=c["confidence"])
    flips, design = Random(seed), Random(seed + 191)
    history, total, count = [], 0.0, 0
    for i in range(c["budget"]):
        if strategy == "adaptive":
            choice = a.recommend()
            if not choice:
                break
            mask = choice["mask"]
        else:
            if strategy == "individual":
                mask = [i % k]
            elif strategy == "random":
                mask = sorted(design.sample(range(k), design.randint(1, max(1, k // 2))))
            elif strategy == "fixed":
                mask = [j for j in range(k) if (j + 1) & (1 << (i % k.bit_length()))]
            else:
                raise ValueError("Unknown design")
            choice = {"mask": mask, "cost": 1 + 0.1 * len(mask)}
        passed = world.votes([j not in mask for j in range(k)], reviewer)
        if reviewer is None:
            passed = [ok != (flips.random() < c["noise"]) for ok in passed]
        a.observe(mask, passed)
        total += choice["cost"]
        count += 1
        if trace or strategy != "adaptive":
            summary = a.summary()
        if trace:
            history.append(
                {
                    **choice,
                    "passed": passed,
                    "summary": summary,
                    "resolved": sum(x["resolved"] for x in summary),
                }
            )
        if strategy != "adaptive" and all(s["resolved"] for s in summary):
            break
    return a.summary(), count, total, history


def decide(model, votes, summary, check_cost):
    if (
        any(v is None for v in votes)
        or any(x.get("inconsistent") for x in summary)
        or all(x["confidence"] <= 0.5 for x in summary)
    ):
        return {
            "risk": None,
            "action": "verify",
            "losses": None,
            "reason": "Missing votes, conflicting observations or insufficient evidence",
        }
    risk = model.predict(features(votes, summary))
    return {"risk": risk, **choose_action(risk, check_cost)}


def experiment(raw, model, reviewer=None):
    c = config(raw)
    if c["mode"] == "llm" and reviewer is None:
        raise ValueError("Enable a local chat server to run this mode")
    if c["mode"] != "llm":
        reviewer = None
    w = scenario(c)
    votes = w.votes(w.reads, reviewer)
    summary, count, total, steps = run_probes(w, c, c["seed"], reviewer=reviewer, trace=True)
    decision = decide(model, votes, summary, c["check_cost"])
    checked = decision["action"] == "verify"
    final = ("hold" if w.missing else "approve") if checked else decision["action"]
    # Explicit separation of outcomes for evaluation from anything used by the policy.
    return dict(
        config=c,
        votes=votes,
        steps=steps,
        cost=total,
        decision=decision,
        model=reviewer.model if reviewer else None,
        final=final,
        truth={"routes": w.routes, "missing": w.missing, "reads": w.reads},
        route_accuracy=sum(s["sources"] == r for s, r in zip(summary, w.routes)) / len(votes),
        correct=(final == "hold") == bool(w.missing),
    )


def replay(data, model):
    """Run inference on user-supplied observations, never execute an external action."""
    if not isinstance(data, dict) or not isinstance(data.get("votes"), list):
        raise ValueError("Supply an object with votes and probes")
    if "steps" in data and isinstance(data.get("config"), dict):
        # Only use the command parameters and raw observations. Ignore
        # precomputed posteriors, ground truth and any saved decisions.
        data = {**data["config"], "votes": data["votes"], "probes": data["steps"]}
    votes, steps = data["votes"], data.get("probes")
    if not isinstance(steps, list) or len(steps) > 64:
        raise ValueError("Supply a probes array with up to 64 observations")
    if not all(type(v) is bool or v is None for v in votes):
        raise ValueError("Votes must be boolean or null")
    c = config(
        dict(
            scenario="custom",
            agents=len(votes),
            feeds=data.get("feeds"),
            max_sources=data.get("max_sources", 2),
            noise=data.get("noise", 0.03),
            confidence=data.get("confidence", 0.95),
            check_cost=data.get("check_cost", 1),
        )
    )
    a = Auditor(c["feeds"], len(votes), c["max_sources"], c["noise"], confidence=c["confidence"])
    for row in steps:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("mask"), list)
            or not isinstance(row.get("passed"), list)
        ):
            raise ValueError("Each probe needs mask and passed arrays")
        a.observe(row["mask"], row["passed"])
    summary = a.summary()
    return dict(
        summary=summary,
        next_probe=a.recommend(),
        decision=decide(model, votes, summary, c["check_cost"]),
    )
