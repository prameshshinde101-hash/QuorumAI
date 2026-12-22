"""Offline tests for the optional loopback model adapter."""

import json
import os
import unittest
from unittest.mock import Mock, patch

from quorum.local_llm import LocalReviewers


BASE = "http://127.0.0.1:18081/v1"
FULL = {"weights-0": True, "weights-1": True, "optimizer": True, "step": True}
MISSING = {**FULL, "weights-1": False}


def reply(text, reason="stop"):
    return {"choices": [{"finish_reason": reason, "message": {"content": text}}]}


def response(payload, status=200):
    result = Mock(status=status)
    result.read.return_value = (
        payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    )
    return result


class LocalReviewersTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("quorum.local_llm.http.client.HTTPConnection")
        self.connect = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = self.connect.return_value
        self.adapter = LocalReviewers(BASE, "tiny")

    def test_rejects_external_hosts_and_ambiguous_urls(self):
        for url in [
            "https://localhost:8080/v1",
            "http://example.org/v1",
            "http://0.0.0.0:8080",
            "http://localhost.example.org/v1",
            "http://127.0.0.1@10.0.0.1/v1",
            "http://localhost:65536",
            "http://localhost:0",
            "http://127.0.0.999",
            "http://127.0.0.1/v1?x=y",
            "http://localhost/#fragment",
            "http://127.1",
            "http://[::1]/v1",
            "http://127.0.0.1\\@example.org/v1",
            "http://127.0.0.1\n/v1",
            "http://127.0.0.1/v1/other",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                LocalReviewers(url, "tiny")
        self.connect.assert_not_called()

    def test_input_errors_happen_before_connection(self):
        for invalid in [0, -1, True, float("inf"), float("nan"), "3"]:
            with self.subTest(timeout=invalid), self.assertRaises(ValueError):
                LocalReviewers(BASE, "tiny", timeout=invalid)
        with self.assertRaises(ValueError):
            LocalReviewers(BASE, " ")
        with self.assertRaises(ValueError):
            self.adapter.review([[{"step": "False"}]])
        self.connect.assert_not_called()

    @patch.dict(os.environ, {"HTTP_PROXY": "http://example.org", "OPENAI_API_KEY": "unused"})
    def test_stateless_requests_anonymous_flags_only(self):
        adapter = LocalReviewers("http://localhost:8080/v1/", "test-model", timeout=12)
        self.client.getresponse.side_effect = [
            response(reply(" YES\n")),
            response(reply("no")),
            response(reply("YES")),
        ]
        # The model, not a hidden rule, decides the verdict on the last report.
        votes = adapter.review([[{**FULL, "source": "PRIVATE"}], [FULL, MISSING], [], [{}]])
        self.assertEqual(votes, [True, False, None, True])
        self.connect.assert_called_with("127.0.0.1", 8080, timeout=12)
        self.assertEqual(self.client.close.call_count, 3)
        inputs = []
        for call in self.client.request.call_args_list:
            self.assertEqual(call.args, ("POST", "/v1/chat/completions"))
            self.assertEqual(call.kwargs["headers"], {"Content-Type": "application/json"})
            body = call.kwargs["body"]
            self.assertNotIn(b"PRIVATE", body)
            payload = json.loads(body)
            self.assertEqual(payload["model"], "test-model")
            self.assertFalse(payload["stream"])
            self.assertEqual(payload["temperature"], 0)
            self.assertEqual(len(payload["messages"]), 1)
            question, values = payload["messages"][0]["content"].split("\n")
            self.assertEqual(question, "Are all these values good? Reply YES or NO.")
            inputs.append(values)
        self.assertEqual(
            inputs,
            [
                "good good good good",
                "good good good good good bad good good",
                "bad bad bad bad",
            ],
        )

    def test_ambiguous_and_truncated_votes_abstain(self):
        payloads = [
            reply("YES or NO"),
            reply("NO!"),
            reply("YES", "length"),
            reply(None),
            reply("NO", "content_filter"),
            reply("YES\nreason"),
            reply(""),
            {"choices": []},
            {},
            ["YES"],
            {"choices": [{"message": {"refusal": "x", "content": "YES"}}]},
        ]
        self.client.getresponse.side_effect = [response(p) for p in payloads]
        self.assertEqual(self.adapter.review([[FULL]] * len(payloads)), [None] * len(payloads))

    def test_no_redirects(self):
        self.client.getresponse.return_value = response(b"", 302)
        with self.assertRaisesRegex(RuntimeError, "HTTP 302"):
            self.adapter.review([[FULL]])
        self.assertEqual(self.connect.call_count, 1)
        self.client.close.assert_called_once()

    def test_bounded_invalid_response(self):
        self.client.getresponse.side_effect = [response(b"x" * (256 * 1024 + 1)), response(b"??")]
        for error in ["exceeded", "JSON"]:
            with self.assertRaisesRegex(RuntimeError, error):
                self.adapter.review([[FULL]])
        self.assertEqual(self.client.close.call_count, 2)

    def test_server_unavailable(self):
        self.client.request.side_effect = ConnectionRefusedError()
        with self.assertRaisesRegex(RuntimeError, "127.0.0.1:18081"):
            self.adapter.review([[FULL]])
        self.client.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
