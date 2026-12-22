# QuorumAI experiment report

**How many sources support five approvals?** In 500 simulated cases, adaptive probing recovered 2,483 of 2,500 agent routes using 6.03 probes per case. It requested 60 fewer direct checks than a policy trained on votes alone, but approved three incomplete checkpoints that the votes-only policy caught. A separate [recorded walkthrough](Walkthrough.html) shows how this can happen even with correct route estimates.

## What the auditor observes

An agent approves a checkpoint if every inventory feed it consults reports all the required parts. Its **route** is the set of feeds it consults. The system saves initial votes for the risk model. Each probe marks one or more feeds incomplete in a separate simulation and collects a new vote from every agent. The route estimator sees only the mask and responses. The simulator keeps the actual routes and checkpoint state hidden from the predictors.

The original fixed design gives each feed a binary code. A one-feed agent reproduces that code in its failures. An agent requiring both feeds `001` and `010` fails in the same pattern as one reading `011`. Repeating the codes cannot separate those explanations. Masking only the third feed can.

The adaptive auditor considers five single feeds and ten pairs per agent. It initially assigns 65% probability to singles and 35% to pairs, split evenly within each group. Each response multiplies a candidate's weight by 0.97 for a match or 0.03 for a mismatch. The auditor scores each possible nonempty, partial mask by expected information gain across agents divided by probe cost. It stops when every agent's most likely route reaches 95% probability or after ten probes. This confidence describes the route. Even an identified feed can be stale.

## Learning and controls

The simulator samples four equally likely arrangements. Agents share one feed, choose from two, read separate feeds, or use a mix of singles and pairs. A checkpoint is incomplete with probability 35%. In 3.5% of cases all feeds report the opposite of the truth. Otherwise, each feed independently gives a false approval with probability 24% on an incomplete checkpoint or a false rejection with probability 9% on a complete one.

Training used 3,500 cases with seed 1729, varying agent and feed counts, probe budgets and noise. Two standardized, L2-regularized logistic regressions predict incompleteness. The votes-only model uses rejection rate and two unanimity indicators. The full model adds seven features, including exposure to shared feeds, disagreement and route confidence. All probing methods use the same full model, trained on adaptive probes.

For predicted risk *p*, the policy minimizes expected loss across approval (20 × *p*), holding (4 × (1 − *p*)) and direct verification (1). It requests verification directly if any initial vote is missing, the evidence is contradictory under a zero-noise model, or no route exceeds 50% confidence. Verification reveals simulation truth perfectly. **Decision loss excludes probing.** Each probe separately costs 1 plus 0.1 per masked feed.

## Paired evaluation with up to ten rounds

Seed 2026 generated 500 fresh cases with five agents and five feeds, including 197 incomplete checkpoints. Methods faced identical cases. Probing methods shared a sequence of independent 3% response flips. Route accuracy counts exact matches of the most likely set, including guesses at the budget limit. Final accuracy includes any direct checks.

| Method | Route accuracy | Probes per case | Direct checks | False approvals | False holds | Final accuracy | Loss per case |
|---|---:|---:|---:|---:|---:|---:|---:|
| Adaptive | 99.32% | 6.03 | 264 | 3 | 24 | 94.6% | 0.840 |
| Random masks | 96.04% | 9.15 | 255 | 3 | 25 | 94.4% | 0.830 |
| One feed at a time | 97.76% | 8.10 | 242 | 3 | 27 | 94.0% | 0.820 |
| Fixed binary codes | 89.64% | 9.26 | 290 | 2 | 25 | 94.6% | 0.860 |
| Votes only + risk | — | 0 | 324 | 0 | 28 | 94.4% | 0.872 |
| Majority vote | — | 0 | 0 | 35 | 40 | 85.0% | 1.720 |
| Verify every case | — | 0 | 500 | 0 | 0 | 100% | 1.000 |

Adaptive probing used the fewest probes among the four route estimators. Testing one feed at a time achieved the lowest decision loss. Before verification, the adaptive and votes-only models had Brier scores of 0.1125 and 0.1224 respectively. This score averages squared probability errors, so lower is better.

Adaptive minus votes-only loss averaged −0.032. The paired standard error was 0.071, calculated from the standard deviation of the 500 within-case differences divided by √500. The approximate 95% interval of −0.171 to +0.107 includes zero. Adaptive probing used another 7.089 probe units per case. At these point estimates, spending more than 0.0045 decision units per probe unit erases the apparent saving.

## Final-decision precision and recall

These values are derived from the 500 synthetic cases above (197 incomplete, 303 complete); they are not a separate experiment. Treating an incomplete checkpoint as positive, TP is an incomplete checkpoint ultimately held, FP is a complete checkpoint held, and FN is an incomplete checkpoint approved. Precision = TP / (TP + FP); recall = TP / (TP + FN).

| Method | TP | FP | FN | Precision | Recall | Direct checks |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | 194 | 24 | 3 | 89.0% | 98.5% | 264 |
| Votes only + risk | 197 | 28 | 0 | 87.6% | 100.0% | 324 |
| Majority vote | 162 | 40 | 35 | 80.2% | 82.2% | 0 |

These are final policy outcomes, including direct verification, which reveals simulator truth perfectly. They are not pre-verification classifier scores or evidence of real-world performance. Adaptive used 60 fewer checks than votes-only but missed three incomplete checkpoints; the comparison is from one synthetic seed under the stated assumptions.


## What if every method gets exactly three rounds?

The [short-budget comparison](agent_run/three_probe_benchmark.json) uses the same 500 cases and seeds. All four probing methods completed 1,500 rounds each. They masked different numbers of feeds, so their probe costs differ. The three-round limit is below the smallest budget used in training.

| Method | Exact routes | Probe units per case | Direct checks | False approvals | False holds | Loss per case |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | 84.20% | 3.530 | 255 | 3 | 28 | 0.854 |
| Fixed binary codes | 83.04% | 3.700 | 267 | 2 | 30 | 0.854 |
| One feed at a time | 66.76% | 3.300 | 331 | 0 | 26 | 0.870 |
| Random masks | 64.32% | 3.455 | 332 | 1 | 23 | 0.888 |

Adaptive probing recovered 29 more routes than fixed codes, yet the decision loss was identical. The two methods trade one extra false approval for 12 fewer checks and two fewer false holds. The short-budget Brier scores cover only cases where the policy made a prediction, varying from 411 to 500 cases.

## Recorded Qwen experiment

Five reviewers used the same local Qwen2.5 0.5B Instruct model at temperature zero. Each requested a read-only inventory tool, then voted on four status flags in a fresh context. The [original full conversation](agent_run/prompt_check.json) elicited YES on all ten trials, including five with a bad flag. Separating the prompts changed behavior. The four main runs contain 100 tool requests and 100 voting calls, excluding that diagnostic. The auditor assumed 3% noise. The experiment injected no synthetic vote flips.

All initial votes were YES. The feeds described the same complete reference inventory, even when the target omitted one file. The policy committed to its action before a file check against the [manifest](agent_run/manifest.json).

| Feed layout | Target | Probe rounds | Estimated risk | Policy | Final result |
|---|---|---:|---:|---|---|
| Shared | [Missing file](agent_run/shared_incomplete.json) | 3 | 13.52% | Verify | Hold |
| Shared | [Complete](agent_run/shared_complete.json) | 3 | 13.52% | Verify | Approve |
| Separate | [Missing file](agent_run/separate_incomplete.json) | 5 | 1.79% | Approve | **False approval** |
| Separate | [Complete](agent_run/separate_complete.json) | 5 | 1.79% | Approve | Approve |

Each run recovered all five routes. In the separate-feed cases the file check only scored the decision. This is the central failure mode. Five distinct feeds can repeat a common stale snapshot. The [40-response mixed trace](data/qwen_mixed.json) is a separate direct-prompt example using simulated verification.

## Limits and next tests

Both benchmark tables use Boolean simulators with stable routes. The Qwen recording uses tiny files containing split regression coefficients and metadata. It tests file integrity only. The four cases share a model and fixture and provide no population estimate. Test changing dependencies, correlated probe failures and fallback feeds across seeds and models. Measure restore success, latency and verification errors before assigning operational costs.

The saved [model](data/model.json) and [benchmark](data/benchmark.json) record the inputs and results. The [experiment code](quorum/benchmark.py) defines the sampling and scoring procedures.
