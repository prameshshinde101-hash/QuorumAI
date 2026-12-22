# Independent evaluation: collection and labeling

Status: protocol and one development example only. No independent cases have been collected or evaluated yet. The existing synthetic results in [RESEARCH.md](../RESEARCH.md) are not real-world evidence.

## Worked example (development only)

The repository's controlled Qwen-local [shared-incomplete trace](../agent_run/shared_incomplete.json) is useful for practicing the record format, but it is not an independent test case. Its [manifest](../agent_run/manifest.json) requires weights-1; the [incomplete directory](../agent_run/incomplete) does not list it. Label: incomplete, based on that missing required file.

The trace records five initial YES votes, so a majority-vote rule would approve this incomplete checkpoint. The recorded policy action is verify (risk about 0.1352); its file check reports weights-1 missing and ok=false. This is a direct-check result, not a successful pre-verification prediction. One designed example cannot establish accuracy or generalization.

## Collect cases

A case is one checkpoint snapshot and its associated agent run. Seek independently sourced workflows or checkpoints not used to design or tune this project, with permission to inspect and share only permitted, sanitized data. Record the source, version or snapshot, collection date, license or permission, and how the case was selected. Do not publish private artifacts or credentials.

For each case retain a stable ID, workflow/source group, required-file manifest and frozen artifact snapshot, feed IDs and versions, agent/model configuration, initial votes, and available probe masks and responses. Keep links or hashes sufficient to audit provenance. Record missing inputs rather than inventing them. A recorded trace is usable for a method only if it contains the interventions that method needs; otherwise mark it not evaluable for that method.

## Reference labels

A labeler compares the frozen snapshot with the authoritative manifest, independently of votes and model outputs. Mark incomplete if a required file is demonstrably missing or mismatched. Mark complete only if every required file is present and verified against the manifest. Use unknown when access, manifest, or verification is insufficient; do not silently treat unknown as complete. Record evidence, checker, date, and unresolved discrepancies. A second reviewer should check labels and disagreements before scoring.

Record agent-to-feed routes only where instrumentation establishes them; otherwise mark routes unknown. A vote change after a probe alone is not proof of a unique route. Keep reference labels separate from inputs until predictions are locked, except for a policy's explicitly requested direct verification.

## Proposed split and evaluation

Before tuning on collected cases, group all related snapshots, traces and probe variants by originating workflow or checkpoint family. Assign groups, not individual probes, to a fixed 70/15/15 train/development/test split using a recorded seed and persist the assignment. Keep duplicates in the same group and avoid overlap with existing development fixtures. If there are too few independent groups, report that limitation rather than claiming a meaningful holdout.

Freeze the model, thresholds, budgets, cost assumptions and baseline rules using only train/development data. On the locked test groups, compare majority vote, votes-only plus risk, and the probing-assisted policy on the same eligible cases. Record exclusions by method and reason; do not compare unequal subsets as if paired. Record the actual masks and responses available to each method and do not expose reference labels to the policy.

For each method retain pre-verification risk and action (approve, hold or verify), then record any real direct check, its result, and the final outcome separately. Do not assume real verification is perfect. Count probe rounds, masked feeds, direct checks and their cost or time; compare at a declared budget and report the cost assumptions. Preserve per-case outputs and versions so the run can be repeated.

## Case record template

Case ID | source and group | snapshot/manifest reference | label and evidence | reviewer/date | agent/model and initial votes | probe masks/responses | method/version | risk/action | direct-check result | final outcome | costs | exclusion or notes

## Report

Report eligible, unknown-label and excluded counts with reasons. For labeled cases, make incomplete the positive class: give TP, FP, FN and TN, precision and recall for final decisions, and missed-incomplete and held-complete cases by ID. Report pre-verification risk calibration separately from final outcomes and route accuracy only on cases with known routes. Include verification and probe effort; state whether checks are included in each metric.

Report uncertainty as well as counts: use intervals for rates and paired group-level resampling for method differences when enough independent groups exist. For small samples show the counts and individual failures, not a strong performance claim. Include collection and split details, deviations, limitations and a comparison to the synthetic results without pooling the two.
