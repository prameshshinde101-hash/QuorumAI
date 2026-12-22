# Contributing to QuorumAI

A useful first contribution is a small case where agents agree for the wrong reason. Other good starting points are a new probe strategy, a replay edge case or an accessibility fix in the dashboard.

## Local setup

Fork the repository, clone your fork and create a branch for the change. From the project root, run the following commands with Python 3.10 or newer. Use `py -3` on Windows.

```sh
python3 -B -m unittest discover -s tests -v
python3 app.py serve --open
```

The test suite uses only the standard library. HTTP tests bind an ephemeral port on the loopback interface. Tests for POSIX file operations skip when the platform lacks those operations. You can work on the simulator and recorded replay without downloading model weights.

## Making changes

- Add a regression test when fixing a bug. Use small synthetic inputs and deterministic seeds wherever practical.
- Keep the auditor blind to ground truth and hidden source assignments. For a new strategy, report results against a baseline using the same cases, seed, noise and budget. Include false approvals, false holds and verification costs.
- When modifying the recorded demo, edit the source in `web/` or `agent_run/` and rebuild the standalone page with `python3 -m tools.build_walkthrough`. The test suite checks for a stale page. Check both **Agent run** and the offline file in a browser.
- Keep the bundled captures intact unless the change explicitly updates the published experiment. Put new runs in `runs/`. Check all diffs for private data, model downloads and credentials.
- Keep documentation and examples consistent with the actual CLI. See [the experiment guide](docs/experiments.md) for the commands that overwrite results.

## Submitting a change

Open a pull request against `main` describing the problem, your approach, what you tested and any regressions. For a visual change, include a screenshot. For a bug report, use [the issue templates](https://github.com/prameshshinde101-hash/QuorumAI/issues/new/choose). Report sensitive issues through the [security policy](SECURITY.md).

Discuss evidence and trade-offs respectfully. Explain how to reproduce an observation, give credit for prior work and help new contributors understand review feedback. Only submit material you have the right to share under the [MIT license](LICENSE).
