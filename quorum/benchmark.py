"""Reproducible paired experiments. No access to a real training cluster."""

import json
from pathlib import Path
from random import Random
from math import sqrt

from .lab import DEFAULT, decide, random_world, run_probes
from .risk import FEATURE_NAMES, RiskModel, choose_action, features

DATA = Path(__file__).resolve().parents[1] / "data"
NAMES = {
    "adaptive": "Adaptive probes",
    "random": "Random masks",
    "individual": "One feed at a time",
    "fixed": "Fixed binary codes",
    "votes": "Votes only + risk",
    "majority": "Majority vote",
    "all": "Verify every case",
}


def train(count=3500, seed=1729):
    if type(count) is not int or count < 1:
        raise ValueError("Training requires a positive integer case count")
    if type(seed) is not int or seed < 0:
        raise ValueError("Training requires a nonnegative integer seed")
    rng = Random(seed)
    rows, blind = [], []
    for _ in range(count):
        k, n = rng.choice([4, 5, 5, 5, 6]), rng.choice([4, 5, 5, 5, 6, 8])
        c = {
            **DEFAULT,
            "noise": rng.choice([0, 0.03, 0.03, 0.05, 0.1]),
            "budget": rng.choice([4, 6, 8, 10, 10, 12]),
        }
        w = random_world(rng, n, k)
        y = int(w.missing is not None)
        votes = w.votes(w.reads)
        summary, _, _, _ = run_probes(w, c, rng.getrandbits(48))
        x = features(votes, summary)
        rows.append((x, y))
        blind.append(([x[0], x[8], x[9]], y))
    return {
        "count": count,
        "seed": seed,
        "features": FEATURE_NAMES,
        "model": RiskModel.fit(rows).to_dict(),
        "blind": RiskModel.fit(blind).to_dict(),
    }


def load():
    record = json.loads((DATA / "model.json").read_bytes())
    if tuple(record["features"]) != FEATURE_NAMES:
        raise ValueError("Model inputs changed. Run python3 app.py train.")
    return RiskModel.from_dict(record["model"]), RiskModel.from_dict(record["blind"])


def _total(bad, approved, checked):
    return float(checked) + 20 * (bad and approved) + 4 * (not bad and not approved)


def evaluate(models, count=500, seed=2026, noise=0.03, budget=10):
    if type(count) is not int or not 1 <= count <= 5000:
        raise ValueError("Run 1 to 5000 cases")
    if type(seed) is not int or not 0 <= seed < 10**9:
        raise ValueError("Use a nonnegative integer seed under 1 billion")
    if type(noise) not in (float, int) or not 0 <= noise <= 0.30:
        raise ValueError("Noise must be between 0 and 0.30")
    if type(budget) is not int or not 1 <= budget <= 24:
        raise ValueError("Use 1 to 24 probes")
    c = {**DEFAULT, "noise": noise, "budget": budget}
    rng = Random(seed)
    model, blind = models
    totals = {
        key: dict(
            key=key,
            label=name,
            hits=0,
            probes=0,
            probe_cost=0.0,
            checks=0,
            false_approvals=0,
            false_holds=0,
            loss=0.0,
            squared_error=0.0,
            predictions=0,
        )
        for key, name in NAMES.items()
    }
    incomplete = 0
    diffs = []
    for _ in range(count):
        w = random_world(rng)
        probe_seed = rng.getrandbits(48)
        bad = bool(w.missing)
        incomplete += bad
        votes = w.votes(w.reads)
        loss = {}
        for key, row in totals.items():
            p = None
            if key == "majority":
                action = "approve" if sum(votes) > len(votes) / 2 else "hold"
            elif key == "all":
                action = "verify"
            elif key == "votes":
                p = blind.predict(
                    [1 - sum(votes) / len(votes), float(all(votes)), float(not any(votes))]
                )
                action = choose_action(p)["action"]
            else:
                summary, steps, spent, _ = run_probes(w, c, probe_seed, strategy=key)
                row["hits"] += sum(s["sources"] == r for r, s in zip(w.routes, summary))
                row["probes"] += steps
                row["probe_cost"] += spent
                choice = decide(model, votes, summary, 1.0)
                p, action = choice["risk"], choice["action"]
            if p is not None:
                row["squared_error"] += (p - bad) ** 2
                row["predictions"] += 1
            check = action == "verify"
            approved = not bad if check else action == "approve"
            row["false_approvals"] += bad and approved
            row["false_holds"] += not bad and not approved
            row["checks"] += check
            loss[key] = _total(bad, approved, check)
            row["loss"] += loss[key]
        diffs.append(loss["adaptive"] - loss["votes"])
    for row in totals.values():
        row["route_accuracy"] = row["hits"] / (5 * count) if row["probes"] else None
        row["avg_probes"] = row["probes"] / count
        row["avg_loss"] = row["loss"] / count
        row["avg_probe_cost"] = row["probe_cost"] / count
        row["brier"] = row["squared_error"] / row["predictions"] if row["predictions"] else None
        row["accuracy"] = 1 - (row["false_approvals"] + row["false_holds"]) / count
    gap = sum(diffs) / count
    se = sqrt(sum((d - gap) ** 2 for d in diffs) / (count * (count - 1))) if count > 1 else None
    return {
        "count": count,
        "seed": seed,
        "incomplete": incomplete,
        "noise": noise,
        "budget": budget,
        "agents": 5,
        "feeds": 5,
        "methods": list(totals.values()),
        "paired_loss_vs_votes": {"mean": gap, "standard_error": se},
        "notes": "Synthetic data. Loss excludes probes, shown separately. Perfect verification costs 1. False approval costs 20. False hold costs 4.",
    }


def save(name, obj):
    text = json.dumps(obj, indent=2, allow_nan=False)
    (DATA / name).write_bytes((text + "\n").encode("utf-8"))
