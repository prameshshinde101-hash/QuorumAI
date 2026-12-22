"""End-to-end tests using a temporary loopback port, no browser or model."""

import errno
import http.client
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import app
import launch


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.make_server(0)
        cls.port = cls.server.server_port
        cls.host = f"127.0.0.1:{cls.port}"
        cls.server.RequestHandlerClass.log_request = lambda *args: None
        worker = threading.Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(worker.join, 3)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            # Use putheader so duplicate and absent fields are testable.
            conn.putrequest("GET" if body is None else "POST", path, skip_host=True)
            if headers is None:
                headers = [("Host", self.host)]
                if body is not None:
                    headers += [
                        ("Content-Type", "application/json"),
                        ("Content-Length", str(len(body))),
                    ]
            for key, value in headers:
                conn.putheader(key, value)
            conn.endheaders(body)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(len(raw), int(response.getheader("Content-Length")))
            return response.status, response.headers, raw
        finally:
            conn.close()

    def api(self, endpoint, data=None, expected=200):
        body = None if data is None else json.dumps(data).encode()
        status, headers, raw = self.request("/api/" + endpoint, body)
        self.assertEqual(status, expected, raw[:250])
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        value = json.loads(raw)
        if expected != 200:
            self.assertTrue(value["error"])
        return value

    def test_only_loopback_and_bundled_assets(self):
        self.assertEqual(self.server.server_address, ("127.0.0.1", self.port))
        for path, (name, mime) in app.STATIC.items():
            status, headers, raw = self.request(path + "?v=2")
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], mime)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertEqual(raw, (app.WEB / name).read_bytes())
        for path in ("/../app.py", "/.runtime/qwen.gguf", "/data/model.json"):
            self.assertEqual(self.request(path)[0], 404)

    def test_recording(self):
        data = self.api("recording")
        self.assertEqual(len(data["cases"]), 4)
        self.assertEqual(data["recording"]["votes"], [True] * 5)
        self.assertFalse(data["cases"][-2]["correct"])

    def test_permitted_host_and_origin_pairs(self):
        for host in (self.host, f"localhost:{self.port}"):
            headers = [
                ("Host", host),
                ("Origin", "http://" + host),
                ("Sec-Fetch-Site", "same-origin"),
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", "2"),
            ]
            self.assertEqual(self.request("/api/run", b"{}", headers)[0], 200)

    def test_reject_missing_or_ambiguous_host_and_cross_origin_requests(self):
        host = ("Host", self.host)
        origin = ("Origin", "http://" + self.host)
        for headers in (
            [],
            [host, host],
            [("Host", "example.invalid")],
            [("Host", "127.0.0.1:0")],
            [host, ("Origin", "null")],
            [host, ("Origin", "https://example.invalid")],
            [host, origin, origin],
            [host, ("Origin", f"http://localhost:{self.port}")],
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.request("/api/info", headers=headers)[0], 403)
                post = headers + [("Content-Type", "application/json"), ("Content-Length", "2")]
                self.assertEqual(self.request("/api/run", b"{}", post)[0], 403)
        for fields in (
            [],
            [("Content-Type", "text/plain")],
            [("Content-Type", "application/json"), ("Sec-Fetch-Site", "cross-site")],
            [("Content-Type", "application/json"), ("Content-Type", "text/plain")],
        ):
            headers = [host, ("Content-Length", "2"), *fields]
            self.assertEqual(self.request("/api/run", b"{}", headers)[0], 403)

    def test_request_limits_and_malformed_json(self):
        headers = [("Host", self.host), ("Content-Type", "application/json")]
        for fields in (
            [],
            [("Content-Length", "-2")],
            [("Content-Length", "two")],
            [("Content-Length", "2")] * 2,
            [("Transfer-Encoding", "chunked"), ("Content-Length", "2")],
        ):
            self.assertEqual(self.request("/api/run", b"{}", headers + fields)[0], 400)
        too_big = headers + [("Content-Length", str(app.MAX_BODY + 1))]
        self.assertEqual(self.request("/api/run", b"", too_big)[0], 413)
        for body in (
            b"",
            b"[",
            b"[]",
            b"null",
            b"{\xff}",
            b'{"seed":1,"seed":2}',
            b'{"noise":NaN}',
        ):
            status, _, raw = self.request("/api/run", body)
            self.assertEqual(status, 400, body)
            self.assertTrue(json.loads(raw)["error"])

    def test_experiment_round_trip_ignores_saved_truth_and_decision(self):
        info = self.api("info")
        self.assertIsNone(info["model"])
        self.assertIn("shared", info["scenarios"])
        run = self.api("run", {"scenario": "shared", "noise": 0})
        self.assertEqual(run["route_accuracy"], 1)
        saved = run.pop("decision")
        run.update(truth={"missing": None}, decision={"action": "fake"})
        replay = self.api("replay", run)
        self.assertEqual(replay["decision"], saved)
        self.assertEqual(replay["summary"], run["steps"][-1]["summary"])
        self.assertNotIn("truth", replay)
        example = self.api("example")
        self.assertEqual(len(self.api("replay", example)["summary"]), len(example["votes"]))

    def test_benchmark_is_paired_and_does_not_overwrite_the_saved_run(self):
        original = self.api("benchmark")
        result = self.api("benchmark", {"count": 3, "budget": 2, "seed": 16})
        self.assertEqual(result["count"], 3)
        self.assertIn("paired_loss_vs_votes", result)
        self.assertEqual(original, self.api("benchmark"))

    def test_invalid_requests_and_failed_model_release_the_gate(self):
        self.api("absent", expected=404)
        self.api("verify", {}, expected=404)
        self.api("run", {"mode": "llm"}, 400)
        self.api("run", {"agents": 101}, 400)
        self.api("benchmark", {"count": 1001}, 400)
        self.api("benchmark", {"count": 1, "save": True}, 400)
        self.api("replay", {"votes": [True], "probes": []}, 400)
        with patch("app.experiment", side_effect=RuntimeError("Model unavailable")):
            self.api("run", {}, 502)
        self.api("run", {})

    def test_concurrent_work_gets_busy_status_while_metadata_remains_available(self):
        started, resume = threading.Event(), threading.Event()

        def wait(*args):
            started.set()
            resume.wait(timeout=5)
            return {"completed": True}

        with patch("app.experiment", side_effect=wait), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.api, "run", {})
            try:
                self.assertTrue(started.wait(timeout=3))
                self.api("benchmark", {"count": 1}, 409)
                self.api("info")
            finally:
                resume.set()
            self.assertTrue(pending.result(timeout=3)["completed"])
        self.api("run", {})


class LauncherTests(unittest.TestCase):
    def test_simulation_works_without_verified_assets(self):
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            stack.enter_context(patch.object(launch, "ROOT", root))
            stack.enter_context(patch.object(launch.sys, "platform", "darwin"))
            stack.enter_context(patch.object(launch.platform, "machine", return_value="arm64"))
            stack.enter_context(patch.object(launch.tarfile, "data_filter", create=True))
            unpack = stack.enter_context(patch.object(launch.tarfile, "open"))
            start = stack.enter_context(patch.object(launch.subprocess, "Popen"))
            stack.enter_context(patch("builtins.print"))
            self.assertIsNone(launch.local_model(stack))
            assets = root / ".runtime"
            assets.mkdir()
            (assets / "qwen.gguf").write_bytes(b"unexpected model")
            (assets / "llama.tar.gz").write_bytes(b"unexpected runtime")
            self.assertIsNone(launch.local_model(stack))
            unpack.assert_not_called()
            start.assert_not_called()

    def test_launcher_can_verify_from_the_current_project_directory(self):
        # macOS may allow access to the project without allowing directory
        # handles on its ancestors. The launcher must still check both hashes.
        with (
            ExitStack() as stack,
            patch.object(launch, "ROOT", Path.cwd()),
            patch.object(launch.sys, "platform", "darwin"),
            patch.object(launch.platform, "machine", return_value="arm64"),
            patch.object(launch.tarfile, "data_filter", create=True),
            patch.object(Path, "is_symlink", return_value=False),
            patch.object(Path, "is_dir", return_value=True),
            patch.object(launch, "check_files", return_value={"ok": False}) as verify,
            patch.object(launch.tarfile, "open") as unpack,
            patch("builtins.print"),
        ):
            self.assertIsNone(launch.local_model(stack))
            verify.assert_called_once_with(
                Path(".runtime"),
                {"qwen.gguf": launch.MODEL_SHA, "llama.tar.gz": launch.RUNTIME_SHA},
            )
            unpack.assert_not_called()

    def test_busy_port_falls_back_to_own_server(self):
        server = MagicMock(server_port=56789)
        with (
            patch("launch.local_model", return_value=None),
            patch(
                "launch.make_server", side_effect=[OSError(errno.EADDRINUSE, "busy"), server]
            ) as serve,
            patch("launch.local_json") as request,
            patch("launch.webbrowser.open") as show,
            patch("sys.argv", ["launch.py", "--no-open"]),
            patch("builtins.print"),
        ):
            launch.launch()
        self.assertEqual(serve.call_args_list, [call(8765, None), call(0, None)])
        request.assert_not_called()
        show.assert_not_called()
        server.serve_forever.assert_called_once()


if __name__ == "__main__":
    unittest.main()
