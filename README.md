# QuorumAI

**When five AI agents agree, how many independent sources did they actually check?**

In a controlled example: Five agents approve a training checkpoint. One file is missing. All five consulted the same stale inventory.

QuorumAI is a local research lab for studying **false consensus in multi-agent systems**. It changes copies of evidence feeds, observes which agents change their votes, and estimates which sources each agent relies on. A separate decision model weighs the cost of trusting the vote against the cost of checking the files.

**Evaluation status:** The benchmark is synthetic and the recorded agent example is controlled. No independent cases have been evaluated. See the [independent evaluation protocol](docs/independent-evaluation.md).

[Research report](RESEARCH.md) · [Experiment guide](docs/experiments.md) · [Recorded agent trace](agent_run/shared_incomplete.json) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

![The QuorumAI simulator connects five approving agents to the same Index feed. The independent check catches the missing weights-1 file.](preview.png)

## Run locally

The simulator, dashboard and recorded experiments use **Python 3.10+** and its standard library. They work offline without an API key, model download or GPU.

```sh
git clone https://github.com/prameshshinde101-hash/QuorumAI.git
cd QuorumAI
python3 app.py serve --open
```

On Windows, use `py -3` in place of `python3`.  Press **Ctrl+C** in the terminal to stop the server.

**Just want the demo?** Download the [source ZIP](https://github.com/prameshshinde101-hash/QuorumAI/archive/refs/heads/main.zip), extract it and open `Walkthrough.html` in your browser. The recording is embedded in the file.

## See the evidence change

Open **Agent run** and select each round. Five isolated reviewers used the same local Qwen2.5 0.5B Instruct model. Each requested a read-only inventory tool, then voted on its returned flags in a fresh context.

| Round | Feeds marked incomplete on fresh copies | Approvals |
|---|---|---:|
| Original | None | 5/5 |
| 1 | Manifest and Worker log | 5/5 |
| 2 | Index | 0/5 |
| 3 | Object listing and Replica | 5/5 |

After round 3 the auditor assigned **96.4% probability to Index alone** for each agent. That number describes which feed the agent used. The separate risk model estimated a **13.5% chance of an incomplete checkpoint**. The policy requested a file check, which found the missing `weights-1` file.

The opposite case is just as useful. When five separate feeds all repeated a stale inventory, the policy [approved an incomplete checkpoint](agent_run/separate_incomplete.json). Distinct feeds can still share the same mistake.

## Try a different experiment

| Dashboard tab | What to try |
|---|---|
| **Audit lab** | Move the round slider, inspect an agent and compare its inferred sources with ground truth. Switch between **Shared stale feed** and **Shared accurate feed**. |
| **Replay** | Import a [small example](data/example.json) or a saved audit. QuorumAI rebuilds the source estimates from votes and probes. |
| **Benchmarks** | Run several strategies on the same simulated cases and export the comparison as CSV. |

```sh
python3 app.py replay agent_run/shared_incomplete.json
python3 app.py benchmark --count 500 --seed 2026 --budget 10
python3 -B -m unittest discover -s tests -v
```

## What the benchmark measures


Across **500 simulated cases**, adaptive probing identified **2,483 of 2,500** agents’ exact source sets with an average of **6.03 probes** per case. These are simulator results. Direct verification is assumed perfect in this comparison.

| Policy | Direct checks | False approvals | False holds |
|---|---:|---:|---:|
| Majority vote | 0 | 35 | 40 |
| Risk model using votes alone | 324 | 0 | 28 |
| Risk model with adaptive probes | 264 | 3 | 24 |

The adaptive policy used 60 fewer checks than the votes-only risk model and missed three incomplete checkpoints. The [full report](RESEARCH.md) includes other baselines, costs, assumptions, a three-round comparison and the prompt that failed.

## Scope and source code

QuorumAI assumes stable source choices and reviewers who require every selected feed to pass. It works with controlled copies and small fixtures. It cannot certify a real checkpoint will resume training, and it never triggers a deployment or restart.

- [Bayesian route inference](quorum/inference.py) scores possible sources and chooses the next probe.
- [Risk model](quorum/risk.py) estimates incompleteness and recommends approving, holding or verifying.
- [Experiments](quorum/lab.py) and [benchmark](quorum/benchmark.py) handle simulations and evaluation.
- [Tool-calling demo](agent_demo.py) and [file verifier](quorum/verify.py) exercise the local file check on supported POSIX systems.

See the [experiment guide](docs/experiments.md) for the replay format, HTTP API and optional live agents. Contributions are welcome. Please read the [contribution guide](CONTRIBUTING.md) and [security policy](SECURITY.md).

Released under the [MIT license](LICENSE). The repository excludes third-party model weights and runtimes.
