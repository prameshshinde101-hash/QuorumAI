# Experiment guide

Run commands from the repository root with Python 3.10 or newer. Use `py -3` on Windows. Simulations, benchmarks, the dashboard and recorded replay use the standard library. The optional live experiments need a trusted local model server.

## Simulate a checkpoint review

```sh
python3 app.py run --scenario shared
python3 app.py run --scenario mixed --noise 0.03 --budget 6 --seed 42
python3 app.py run --scenario custom --agents 20 --feeds 8 --max-sources 3 --budget 12
```

The named scenarios `shared`, `independent`, `mixed`, `healthy` and `stale` fix the network at five agents and five feeds. Use `custom` for 2–100 agents, 2–8 feeds and up to three sources per agent. The number of candidate source sets and probe masks grows with the feed count.

The simulation includes the hidden network for scoring. The auditor receives only the changed feed indices and responses. A policy request for verification in the simulator uses simulated truth. It never reads a local checkpoint.

## Replay your own votes

```sh
python3 app.py replay data/example.json
python3 app.py replay data/qwen_mixed.json
python3 app.py replay agent_run/shared_incomplete.json
```

Open the same files in **Replay → Open JSON → Replay trace**. Here is a minimal observation file with two reviewers and three feeds.

```json
{
  "feeds": 3,
  "votes": [true, true],
  "probes": [
    {"mask": [0], "passed": [false, true]},
    {"mask": [1], "passed": [true, false]},
    {"mask": [2], "passed": [true, true]}
  ]
}
```

- Record the initial votes once. For each probe, start from a clean copy of all feeds, mark only the masked feeds incomplete and repeat the review.
- Index feeds from zero. Keep agents in the same order in every row. Use `true` for approval, `false` for rejection and `null` for a missing response.
- Provide up to 64 probes. Optional parameters are `max_sources` (default 2), `noise` (0.03), `confidence` (0.95) and `check_cost` (1).
- Dashboard exports can contain `config` and `steps` in place of the flat format. The auditor ignores prior inferences and ground truth. **Export inference** retains the original observations so they can be replayed again. Review exports before sharing.

## Verify the test files

On a POSIX system with the required directory operations, try the two commands separately.

```sh
python3 app.py verify agent_run/complete agent_run/manifest.json
python3 app.py verify agent_run/incomplete agent_run/manifest.json
```

The first succeeds. The second intentionally exits with status 2 and reports missing `weights-1`. The verifier reads only files listed in a trusted filename-to-SHA-256 manifest. It rejects unsafe paths and symbolic links. It never deserializes checkpoints. Extra files are outside the check. For an independent check, establish trust in the manifest separately from the target files.

## Use a local model

With a trusted, locally hosted OpenAI-compatible chat server running, replace the port and model name with your own values.

```sh
python3 app.py serve --model-url http://127.0.0.1:8080/v1 --model qwen-local --open
```

Choose the model under **Reviewers** in Audit lab. This sends synthetic status flags in isolated prompts. The dashboard limits live experiments to eight agents and twelve probes. The server must accept local requests without authentication and must have upstream forwarding disabled.

For the four **tool-calling** runs, use a compatible local server with function calling on a supported POSIX host. Choose a new output directory each time.

```sh
python3 agent_demo.py --base-url http://127.0.0.1:8080/v1 --model qwen-local --out runs/experiment-01
python3 app.py replay runs/experiment-01/shared_incomplete.json
```

The demo creates tiny complete and incomplete file sets and calls a read-only inventory tool. Each reviewer requests the tool, then votes on its returned flags in a fresh context. The separate whole-conversation diagnostic is stored as `prompt_check.json`. Model output can differ across servers and versions. **Agent run** always shows the bundled recording.

### Optional Apple Silicon launcher

`python3 launch.py` or **Start QuorumAI.command** starts the simulator. On Apple Silicon with Python's `tarfile.data_filter` available, the launcher can also start a local model if you supply both exact files below. Download them from the upstream publishers and check their licenses. Rename the files as shown and leave the archive compressed.

| Local file | Upstream artifact |
|---|---|
| `.runtime/qwen.gguf` | [Qwen2.5 0.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) · `qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| `.runtime/llama.tar.gz` | [llama.cpp b13409](https://github.com/ggml-org/llama.cpp/releases/tag/b13409) · `llama-b13409-bin-macos-arm64.tar.gz` |

[The launcher](../launch.py) checks pinned SHA-256 digests before startup. It makes no downloads. With verified files, `python3 agent_demo.py --out runs/experiment-02` can also start its own temporary model server.

## Local HTTP API

Start `python3 app.py serve`. Use `http://127.0.0.1:8765` as the base URL, or the local address printed in your terminal. POST requests require a JSON object, `Content-Type: application/json` and a body up to 6,000,000 bytes. The server accepts one experiment at a time.

| Method and path | Purpose |
|---|---|
| `GET /api/info` | Defaults, scenarios, feed labels and local model availability |
| `GET /api/example` | Saved direct-prompt Qwen example |
| `GET /api/recording` | Main tool-calling trace and four control outcomes |
| `GET /api/benchmark` | Saved comparison |
| `POST /api/run` | Experiment options such as `{"scenario":"mixed","seed":42}` |
| `POST /api/replay` | Observation object as shown above |
| `POST /api/benchmark` | A required `count` of 1–1,000 and optional `seed`, `budget` and `noise` |

## Reproduce the evaluation

```sh
python3 app.py benchmark --count 500 --seed 2026 --budget 10
python3 app.py benchmark --count 500 --seed 2026 --budget 3
```

Compare the JSON with the [ten-round results](../data/benchmark.json) and [three-round results](../agent_run/three_probe_benchmark.json). The [research report](../RESEARCH.md) describes the metrics. To refit the two risk models, use `python3 app.py train --count 3500 --seed 1729`. Training replaces `data/model.json`, and `python3 app.py benchmark --save` replaces `data/benchmark.json`. Restart the dashboard after changing either file.
