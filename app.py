#!/usr/bin/env python3
"""Run the local app, generate an experiment or benchmark, or replay a trace."""

import argparse
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from quorum.benchmark import DATA, evaluate, train, load, save
from quorum.lab import DEFAULT, FEEDS, SCENARIOS, experiment, replay
from quorum.local_llm import LocalReviewers
from quorum.recording import walkthrough_data

WEB = Path(__file__).resolve().parent / "web"
MAX_BODY = 6_000_000
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/walkthrough.js": ("walkthrough.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}


def dumps(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, indent=2)


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys are not allowed")
    return result


def _invalid_constant(_):
    raise ValueError("Only finite JSON numbers are supported")


def parse_json(data):
    return json.loads(data, object_pairs_hook=_unique_keys, parse_constant=_invalid_constant)


def make_server(port, reviewer=None):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Port must be an integer from 0 to 65535")
    models = load()
    training_count = json.loads((DATA / "model.json").read_bytes())["count"]
    gate = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        # A partial request must not hold a worker open indefinitely.
        timeout = 15

        def safe_host(self):
            # Host prevents DNS rebinding. Browser-originated writes must also
            # come from this exact origin. Local CLI clients can omit Origin.
            hosts = self.headers.get_all("Host", [])
            origins = self.headers.get_all("Origin", [])
            if len(hosts) != 1:
                return False
            host = hosts[0].lower()
            allowed = {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1")}
            if self.server.server_port == 80:
                allowed.update(("localhost", "127.0.0.1"))
            return host in allowed and (not origins or origins == ["http://" + host])

        def reply(self, data, status=200, mime="application/json"):
            raw = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            )
            try:
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

        def do_GET(self):
            if not self.safe_host():
                return self.reply({"error": "Local requests only"}, 403)
            path = self.path.partition("?")[0]
            if path in STATIC:
                name, mime = STATIC[path]
                return self.asset(WEB / name, mime)
            if path == "/api/info":
                return self.reply(
                    dict(
                        defaults=DEFAULT,
                        scenarios=SCENARIOS,
                        feeds=FEEDS,
                        model=reviewer.model if reviewer else None,
                        training=training_count,
                    )
                )
            if path == "/api/benchmark":
                return self.asset(DATA / "benchmark.json", "application/json")
            if path == "/api/recording":
                try:
                    return self.reply(walkthrough_data())
                except (OSError, ValueError, KeyError, TypeError):
                    return self.reply({"error": "The bundled recording is unavailable"}, 500)
            if path == "/api/example":
                return self.asset(DATA / "qwen_mixed.json", "application/json")
            return self.reply({"error": "Unknown resource"}, 404)

        def asset(self, path, mime):
            try:
                contents = path.read_bytes()
            except OSError:
                return self.reply({"error": "Bundled resource unavailable"}, 500)
            return self.reply(contents, mime=mime)

        def do_POST(self):
            if (
                not self.safe_host()
                or len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")
            ):
                return self.reply({"error": "Local JSON requests only"}, 403)
            if self.path not in ("/api/run", "/api/benchmark", "/api/replay"):
                return self.reply({"error": "Unknown endpoint"}, 404)
            lengths = self.headers.get_all("Content-Length", [])
            if (
                "Transfer-Encoding" in self.headers
                or len(lengths) != 1
                or not lengths[0].isascii()
                or not lengths[0].isdecimal()
            ):
                return self.reply({"error": "Provide a single decimal Content-Length"}, 400)
            try:
                size = int(lengths[0])
                if size > MAX_BODY:
                    return self.reply({"error": "Request exceeds 6 MB"}, 413)
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError("Incomplete request body")
                body = parse_json(raw.decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("Expected an object")
                if not gate.acquire(blocking=False):
                    return self.reply(
                        {"error": "Another experiment is running. Try again shortly."}, 409
                    )
                try:
                    if self.path == "/api/run":
                        value = experiment(body, models[0], reviewer)
                    elif self.path == "/api/benchmark":
                        if (
                            body.keys() - {"seed", "count", "noise", "budget"}
                            or type(body.get("count")) is not int
                            or body["count"] > 1000
                        ):
                            raise ValueError("Use up to 1,000 cases in the dashboard")
                        value = evaluate(models, **body)
                    else:
                        value = replay(body, models[0])
                finally:
                    gate.release()
            except TimeoutError:
                return self.reply({"error": "Request body timed out"}, 408)
            except ConnectionResetError:
                return
            except (ValueError, OverflowError, RecursionError, TypeError) as exc:
                return self.reply({"error": str(exc)}, 400)
            except RuntimeError as exc:
                return self.reply({"error": str(exc)}, 502)
            return self.reply(value)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    serving = sub.add_parser("serve")
    serving.add_argument("--port", default=8765, type=int)
    serving.add_argument("--open", action="store_true")
    run = sub.add_parser("run")
    run.add_argument("--scenario", choices=SCENARIOS, default="shared")
    run.add_argument("--agents", type=int, default=5)
    run.add_argument("--feeds", type=int, default=5)
    run.add_argument("--max-sources", type=int, default=2)
    run.add_argument("--check-cost", type=float, default=1.0)
    run.add_argument("--confidence", type=float, default=0.95)
    for p in (serving, run):
        p.add_argument("--model-url", help="Optional loopback chat endpoint base including /v1")
        p.add_argument("--model", default="qwen-local")
    retrain = sub.add_parser("train")
    retrain.add_argument("--count", type=int, default=3500)
    retrain.add_argument("--seed", type=int, default=1729)
    bench = sub.add_parser("benchmark")
    bench.add_argument("--count", type=int, default=500)
    bench.add_argument("--save", action="store_true", help="Update the saved web benchmark")
    for p in (bench, run):
        p.add_argument("--noise", type=float, default=0.03)
        p.add_argument("--budget", type=int, default=10)
        p.add_argument("--seed", type=int, default=42 if p is run else 2026)
    sub.add_parser("replay").add_argument("path", type=Path)
    verify = sub.add_parser("verify", help="Read-only check of files against a trusted manifest")
    verify.add_argument("directory", type=Path)
    verify.add_argument("manifest", type=Path)
    verify.add_argument(
        "--audit", type=Path, help="Recompute an observed trace alongside a real check"
    )
    args = parser.parse_args()
    if args.cmd == "verify":
        from quorum.verify import check_files

        result = check_files(args.directory, parse_json(args.manifest.read_bytes()))
        if args.audit:
            result["audit"] = replay(parse_json(args.audit.read_bytes()), load()[0])
        print(dumps(result))
        if not result["ok"]:
            sys.exit(2)
        return
    if args.cmd == "train":
        save("model.json", train(args.count, args.seed))
        print("Fitted both risk models. Run benchmark --save before restarting the app.")
        return
    if args.cmd == "benchmark":
        result = evaluate(load(), args.count, args.seed, args.noise, args.budget)
        if args.save:
            save("benchmark.json", result)
        print(dumps(result))
        return
    if args.cmd == "replay":
        print(dumps(replay(parse_json(args.path.read_bytes()), load()[0])))
        return
    reviewer = LocalReviewers(args.model_url, args.model) if args.model_url else None
    if args.cmd == "run":
        values = {k: v for k, v in vars(args).items() if k in DEFAULT}
        values["mode"] = "llm" if reviewer else "sim"
        print(dumps(experiment(values, load()[0], reviewer)))
        return
    with make_server(args.port, reviewer) as httpd:
        url = f"http://127.0.0.1:{httpd.server_port}/"
        print(f"QuorumAI is running at {url}  |  Press Ctrl+C to stop.", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as e:
        sys.exit(f"QuorumAI: {e}")
