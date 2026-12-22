"""Shared view of the published tool-call traces for both walkthroughs."""

import json
from pathlib import Path

RECORDINGS = Path(__file__).resolve().parents[1] / "agent_run"


def walkthrough_data():
    cases = []
    for binding in ("shared", "separate"):
        for state in ("incomplete", "complete"):
            path = RECORDINGS / f"{binding}_{state}.json"
            trace = json.loads(path.read_bytes())
            if binding == "shared" and state == "incomplete":
                recording = trace
            cases.append(
                dict(
                    sources="One shared feed" if binding == "shared" else "Five separate feeds",
                    files="Complete" if state == "complete" else "Missing weights-1",
                    yes=sum(v is True for v in trace["votes"]),
                    policy=trace["decision"]["action"].capitalize(),
                    final=trace["final"].capitalize(),
                    correct=trace["correct"],
                )
            )
    return {"recording": recording, "cases": cases}
