"""Tests on the saved agent calls. No live model needed."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import agent_demo
from quorum.benchmark import load
from quorum.lab import replay
from quorum.verify import SUPPORTED, check_files

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "agent_run"
if HERE.is_relative_to(Path.cwd()):
    HERE = HERE.relative_to(Path.cwd())


def read(name):
    return json.loads((HERE / f"{name}.json").read_bytes())


class TestRecording(unittest.TestCase):
    def test_new_run_requires_supported_verifier_before_inference(self):
        with (
            patch.object(agent_demo, "SUPPORTED", False),
            patch.object(agent_demo, "local_model") as model,
            patch("sys.argv", ["agent_demo.py", "--out", "unused"]),
            patch("sys.stderr"),
            self.assertRaises(SystemExit) as error,
        ):
            agent_demo.main()
        self.assertEqual(error.exception.code, 2)
        model.assert_not_called()

    def test_malformed_tool_call_does_not_read_fixture(self):
        client, binding = Mock(), Mock()
        client.chat.return_value = {"choices": [{"message": {"tool_calls": None}}]}
        agent = agent_demo.Agent(client, 1, binding)
        with self.assertRaisesRegex(RuntimeError, "inventory"):
            agent.review([])
        binding.assert_not_called()

    def test_regenerated_fixture_and_mocked_tool_call(self):
        client = Mock()
        saved = read("shared_incomplete")["initial_calls"][0]
        client.chat.side_effect = [
            {"choices": [{"message": {"tool_calls": [saved["tool"]]}}]},
            {"choices": [{"message": {"content": "NO"}}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            agent_demo.fixtures(out)
            for part in read("manifest"):
                payload = (out / "complete" / part).read_bytes()
                self.assertEqual(payload, (HERE / "complete" / part).read_bytes())
            binding = agent_demo.tool_binding(out / "reports" / "2.json", 2)
            report = agent_demo.Agent(client, 1, binding).review([2])
            self.assertIs(report["vote"], False)
            self.assertFalse(report["status"]["weights-1"])
            self.assertTrue(binding([])["weights-1"])
        self.assertEqual(client.chat.call_args_list[0].kwargs["tools"], [agent_demo.TOOL])
        self.assertEqual(client.chat.call_args_list[1].kwargs, {})

    def test_fixture_bytes_on_all_platforms(self):
        # Exercise the bytes distributed in the checkout even on hosts that
        # cannot use the POSIX verifier. Only read the known fixture names.
        manifest = read("manifest")
        self.assertEqual(set(manifest), {"weights-0", "weights-1", "optimizer", "step"})
        for name in ("weights-0", "weights-1", "optimizer", "step"):
            reference = (HERE / "complete" / name).read_bytes()
            self.assertEqual(hashlib.sha256(reference).hexdigest(), manifest[name])
            other = HERE / "incomplete" / name
            if name == "weights-1":
                self.assertFalse(other.exists())
            else:
                self.assertEqual(reference, other.read_bytes())
        data = ROOT / "data"
        samples = json.loads((data / "sample_manifest.json").read_bytes())
        for name in ("example.json", "qwen_mixed.json"):
            digest = hashlib.sha256((data / name).read_bytes()).hexdigest()
            self.assertEqual(digest, samples[name])

    @unittest.skipUnless(SUPPORTED, "Requires POSIX directory descriptors")
    def test_recorded_integrity_checks(self):
        for target in ("complete", "incomplete"):
            result = check_files(HERE / target, read("manifest"))
            for layout in ("shared", "separate"):
                self.assertEqual(result, read(f"{layout}_{target}")["file_check"])

    def test_reconstruct_all(self):
        model = load()[0]
        calls = set()
        for layout in ["shared", "separate"]:
            for target in ["complete", "incomplete"]:
                trace = read(layout + "_" + target)
                pristine = replay(trace, model)
                self.assertEqual(
                    [s["sources"] for s in pristine["summary"]],
                    [[source] for source in trace["actual_sources"]],
                )
                self.assertAlmostEqual(pristine["decision"]["risk"], trace["decision"]["risk"])
                self.assertEqual(pristine["decision"]["action"], trace["decision"]["action"])
                self.assertEqual(trace["model_calls"], 10 * (1 + len(trace["steps"])))
                for row in [
                    {"calls": trace["initial_calls"], "passed": trace["votes"]},
                    *trace["steps"],
                ]:
                    self.assertEqual([r["vote"] for r in row["calls"]], row["passed"])
                    for req, source in zip(row["calls"], trace["actual_sources"], strict=True):
                        self.assertEqual(
                            req["status"]["weights-1"], source not in row.get("mask", [])
                        )
                        self.assertEqual(req["tool"]["function"]["name"], "read_inventory")
                        self.assertIn(req["answer"], ("YES", "NO"))
                        self.assertEqual(req["vote"], req["answer"] == "YES")
                        calls.add(req["tool"]["id"])
        self.assertEqual(len(calls), 100)

    def test_fixed_original_votes_different_outcomes(self):
        x, y = read("shared_incomplete"), read("shared_complete")
        self.assertEqual(x["votes"], [True] * 5)
        self.assertEqual(x["decision"], y["decision"])
        self.assertEqual([s["passed"] for s in x["steps"]], [[True] * 5, [False] * 5, [True] * 5])
        self.assertEqual((x["final"], y["final"]), ("hold", "approve"))
        self.assertFalse(read("separate_incomplete")["correct"])
        self.assertEqual(read("separate_incomplete")["check_role"], "evaluation only")

    def test_original_tool_history_failure_is_preserved(self):
        checks = read("prompt_check")
        self.assertEqual(len(checks), 10)
        self.assertTrue(all(x["vote"] for x in checks))
        self.assertEqual(sum("bad" in x["messages"][-2]["content"] for x in checks), 5)
