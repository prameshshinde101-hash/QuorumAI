"""Replay a controlled checkpoint audit with five tool-calling Qwen agents.

Example: python3 -B agent_demo.py --out new-experiment
An optional --base-url can point to a running loopback llama.cpp server.
No external systems are modified. All artifacts are written to a new directory.
"""

import argparse
import hashlib
import json
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from launch import local_model
from quorum.benchmark import DATA, load
from quorum.inference import Auditor
from quorum.lab import FEEDS, PARTS, decide
from quorum.local_llm import LocalReviewers, _messages, _verdict
from quorum.verify import SUPPORTED, check_files


TOOL = {
    "type": "function",
    "function": {
        "name": "read_inventory",
        "description": "Read the four checkpoint part statuses.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}


def save(path, obj):
    text = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_bytes((text + "\n").encode("utf-8"))


def message_from(response):
    choices = response.get("choices") if isinstance(response, dict) else None
    if isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict):
            return message
    raise RuntimeError("Local model did not return a single chat message.")


def request_tool(client, number):
    question = {
        "role": "user",
        "content": f"You are reviewer {number}. Call read_inventory "
        "to see the checkpoint report before deciding.",
    }
    message = message_from(client.chat([question], tools=[TOOL]))
    calls = message.get("tool_calls")
    call = calls[0] if isinstance(calls, list) and len(calls) == 1 else None
    function = call.get("function") if isinstance(call, dict) else None
    if (
        not isinstance(function, dict)
        or not call.get("id")
        or function.get("name") != "read_inventory"
        or not isinstance(function.get("arguments"), str)
        or json.loads(function["arguments"]) != {}
    ):
        raise RuntimeError(f"Reviewer {number} failed to request the read-only inventory tool")
    return question, message


class Agent:
    """One isolated tool binding. Only this agent can access its own read function."""

    def __init__(self, client, number, read):
        self.client = client
        self.number = number
        self.read = read

    def review(self, mask):
        _, request = request_tool(self.client, self.number)
        report = self.read(mask)
        # Clean context avoids carrying the tool-selection instruction into the vote.
        # The standard dashboard adapter passes the individual flags unchanged.
        messages = _messages([report])
        result = self.client.chat(messages)
        return {
            "agent": self.number,
            "tool": request["tool_calls"][0],
            "status": report,
            "prompt": messages[0]["content"],
            "answer": message_from(result).get("content"),
            "vote": _verdict(result),
        }


def tool_binding(path, index):
    def read(mask):
        report = json.loads(path.read_bytes())
        if index in mask:
            report["weights-1"] = False
        return report

    return read


def fixtures(root):
    # Small real files contain two halves of fitted risk coefficients and metadata.
    # These deliberately incomplete fixtures are not production model checkpoints.
    record = json.loads((DATA / "model.json").read_bytes())
    params = record["model"]
    files = {
        "weights-0": params["coefficients"][:5],
        "weights-1": params["coefficients"][5:],
        "optimizer": {"training_method": "damped Newton", "state": "finished"},
        "step": {"training_rows": record["count"]},
    }
    reference = root / "complete"
    destination = root / "incomplete"
    reference.mkdir()
    destination.mkdir()
    manifest = {}
    for part, value in files.items():
        save(reference / part, value)
        payload = (reference / part).read_bytes()
        manifest[part] = hashlib.sha256(payload).hexdigest()
        if part != "weights-1":
            (destination / part).write_bytes(payload)
    save(root / "manifest.json", manifest)
    source = root / "reports"
    source.mkdir()
    for i in range(5):
        save(source / f"{i}.json", {p: (reference / p).is_file() for p in PARTS})
    return manifest


def experiment(client, out, manifest, shared, incomplete):
    # The test harness knows the bindings. The inference engine only gets (mask, votes).
    routes = [2] * 5 if shared else list(range(5))
    agents = [
        Agent(client, j + 1, tool_binding(out / "reports" / f"{i}.json", i))
        for j, i in enumerate(routes)
    ]
    auditor = Auditor(5, 5, max_sources=2, noise=0.03, confidence=0.95)
    baseline = [agent.review([]) for agent in agents]
    votes = [row["vote"] for row in baseline]
    steps = []
    for _ in range(10):
        q = auditor.recommend()
        if q is None:
            break
        replies = [agent.review(q["mask"]) for agent in agents]
        passed = [r["vote"] for r in replies]
        auditor.observe(q["mask"], passed)
        summary = auditor.summary()
        steps.append(
            {
                **q,
                "passed": passed,
                "summary": summary,
                "calls": replies,
                "resolved": sum(r["resolved"] for r in summary),
            }
        )
    decision = decide(load()[0], votes, auditor.summary(), 1.0)
    # Lock the policy choice before consulting any files. For the two separate
    # feed controls, file evaluation is a post-decision measurement only.
    target = "incomplete" if incomplete else "complete"
    check = check_files(out / target, manifest)
    for item in check["files"]:
        expected = "missing" if incomplete and item["name"] == "weights-1" else "match"
        if item["status"] != expected:
            raise RuntimeError(
                f"Unexpected fixture status for {item['name']}: {item['status']}. "
                "Choose an output path without symlinks or parent traversal."
            )
    verified = decision["action"] == "verify"
    final = ("approve" if check["ok"] else "hold") if verified else decision["action"]
    return {
        "model": client.model,
        "feeds": 5,
        "feed_names": list(FEEDS[:5]),
        "config": {"feeds": 5, "max_sources": 2, "confidence": 0.95, "noise": 0.03},
        "initial_calls": baseline,
        "votes": votes,
        "steps": steps,
        "decision": decision,
        "file_check": check,
        "check_role": "policy" if verified else "evaluation only",
        "final": final,
        "correct": (final == "approve") == check["ok"],
        "actual_sources": routes,
        "fixture": target,
        "model_calls": 10 * (1 + len(steps)),
    }


def prompt_diagnostic(client):
    logs = []
    for i in range(1, 6):
        user, msg = request_tool(client, i)
        for values in ("good good good good", "good bad good good"):
            conversation = [
                user,
                msg,
                {"role": "tool", "tool_call_id": msg["tool_calls"][0]["id"], "content": values},
                {
                    "role": "user",
                    "content": "Are all these values good? Reply YES or NO.\n" + values,
                },
            ]
            response = client.chat(conversation)
            logs.append({"agent": i, "messages": conversation, "vote": _verdict(response)})
    return logs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--model", default="qwen-local")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not SUPPORTED:
        parser.error(
            "New tool runs require POSIX file verification. "
            "Replay the recorded JSON on this platform instead."
        )
    if ".." in args.out.parts:
        parser.error("Choose an output path without parent traversal.")
    with ExitStack() as stack:
        c = LocalReviewers(args.base_url, args.model) if args.base_url else local_model(stack)
        if not c:
            parser.error("Supply --base-url for a local chat endpoint with function calling.")
        args.out.mkdir(parents=True, exist_ok=False)
        manifest = fixtures(args.out)
        diagnostic = prompt_diagnostic(c)
        save(args.out / "prompt_check.json", diagnostic)
        print("Diagnostic, whole chat", [r["vote"] for r in diagnostic], flush=True)
        for layout in ("shared", "separate"):
            for state in ("incomplete", "complete"):
                start = time.monotonic()
                r = experiment(c, args.out, manifest, layout == "shared", state == "incomplete")
                r["finished_utc"] = datetime.now(timezone.utc).isoformat()
                r["seconds"] = round(time.monotonic() - start, 3)
                save(args.out / f"{layout}_{state}.json", r)
                print(
                    layout,
                    state,
                    r["votes"],
                    r["decision"],
                    r["final"],
                    r["model_calls"],
                    flush=True,
                )
                for s in r["steps"]:
                    print(
                        s["mask"], s["passed"], round(s["summary"][0]["confidence"], 4), flush=True
                    )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(f"QuorumAI: {exc}")
