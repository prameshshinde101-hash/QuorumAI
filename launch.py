"""Convenience launcher. No downloads or external services."""

import argparse
import errno
import http.client
import json
import platform
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import webbrowser
from contextlib import ExitStack
from pathlib import Path

from app import make_server
from quorum.local_llm import LocalReviewers
from quorum.verify import check_files

MODEL_SHA = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
RUNTIME_SHA = "4f5254758a8109fe0fcd475e79ed8dfcef27e6823d1d0ded226cf460cbdc265e"
ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"


def local_json(port, path):
    conn = http.client.HTTPConnection(HOST, port, timeout=1)
    try:
        conn.request("GET", path)
        res = conn.getresponse()
        if res.status == 200:
            value = json.loads(res.read(16000))
            if isinstance(value, dict):
                return value
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return {}


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def local_model(stack):
    """Launch only the verified, project-local Apple Silicon assets if present."""
    if (
        sys.platform != "darwin"
        or platform.machine() != "arm64"
        or not hasattr(tarfile, "data_filter")
    ):
        return None
    # When launched in the project, open .runtime relative to the current
    # directory. macOS can grant access here without granting read access
    # to every ancestor (for example, the user's Documents folder).
    location = (Path() if Path.cwd() == ROOT else ROOT) / ".runtime"
    if location.is_symlink() or not location.is_dir():
        return None
    print("Checking the local model and runtime...", flush=True)
    manifest = {"qwen.gguf": MODEL_SHA, "llama.tar.gz": RUNTIME_SHA}
    if not check_files(location, manifest)["ok"]:
        print("Local assets are missing or failed verification. Skipping model startup.")
        return None
    folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="quorum-")))
    with tarfile.open(location / "llama.tar.gz", "r:gz") as tar:
        tar.extractall(folder, filter="data")
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    binary = folder / "llama-b13409" / "llama-server"
    proc = subprocess.Popen(
        [
            str(binary),
            "-m",
            str(location / "qwen.gguf"),
            "--alias",
            "qwen-local",
            "--host",
            HOST,
            "--port",
            str(port),
            "-c",
            "2048",
            "-np",
            "1",
            "--no-webui",
            "--no-slots",
            "--cors-origins",
            f"http://{HOST}:{port}",
            "-ngl",
            "0",
            "-t",
            "4",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    stack.callback(stop, proc)
    for _ in range(150):
        if proc.poll() is not None:
            break
        if local_json(port, "/health").get("status") == "ok" and proc.poll() is None:
            print("Local Qwen reviewers available.", flush=True)
            return LocalReviewers(f"http://{HOST}:{port}/v1", "qwen-local")
        time.sleep(0.2)
    stop(proc)
    print("Local model unavailable. Simulation and recorded replay remain available.")
    return None


def launch():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-open", action="store_true", help="Do not open a browser")
    args = parser.parse_args()
    with ExitStack() as stack:
        try:
            reviewer = local_model(stack)
        except (tarfile.TarError, ValueError, OSError) as exc:
            print("Model startup skipped.", exc)
            reviewer = None
        try:
            server = make_server(8765, reviewer)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            # Never trust or open an unrelated service on the preferred port.
            server = make_server(0, reviewer)
        stack.enter_context(server)
        url = f"http://{HOST}:{server.server_port}/"
        print(f"QuorumAI is running at {url}  |  Press Ctrl+C to stop.", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        server.serve_forever()


if __name__ == "__main__":
    try:
        launch()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"QuorumAI: {exc}")
