# Phase 5 Metrics and Evaluation Protocol

Date: 2026-12-12
Applies to: the Phase 5 internal pilot experiments
Status: protocol fixed before interpretation; results reported in `PHASE_5_TEST_RESULTS.md`

## 1. Purpose

The protocol separates four things that are easy to confuse:

1. whether the workflow ran (implementation evidence);
2. what the evaluator stored (measured scores and outcomes);
3. what a human reviewer decided (separate evidence, with precedence);
4. whether the model or the benchmark is any good (not established by this pilot).

The pilot is a workflow and safety validation, not a model-quality study. Its datasets are tiny,
synthetic and deliberately simple.

## 2. Units and denominators

| Term | Definition |
|---|---|
| Record | One dataset row after field mapping; one task item |
| Response | One model generation for one record and one repeat |
| Expected responses | records selected × repeats × models |
| Scored response | A response with a usable automatic or human score |
| Unscored response | Skipped, failed, timed out, empty, pending review or evaluation failure; never counted as zero |
| Question row | One row in the comparison table, aggregated across models/repeats for a record |

The experiment summary's `n_rows` is a count of **response rows**, not question rows. The
comparison view is **question-oriented** (one row per record). This distinction caused two initial
harness expectations to be corrected; see `PHASE_5_TEST_RESULTS.md` §7.

## 3. Primary metrics

For each model and experiment:

- `n_responses` — stored responses of any status.
- `n_scored` — responses with a usable score.
- `coverage_pct = 100 × n_scored / n_responses`.
- `marks_awarded` — sum of the effective score for scored responses.
- `marks_available` — sum of maximum marks for scored responses.
- `score_pct = 100 × marks_awarded / marks_available`; undefined when no response is scored.
- `outcomes` — counts of correct, partially_correct, incorrect, skipped, pending_review,
  evaluation_failure, timeout, runtime_failure, unanswered.
- `runtime_failures`, `timeouts`, `empty`, `evaluation_failures` — separate counts.
- `real_inference_responses` — responses produced by a real runtime (not mock/dry-run).

Scores are never inferred from missing data. A timeout, failure or pending review is excluded from
the denominator or reported separately; it is not zero.

## 4. Performance metrics

When the provider reports them:

- TTFT (ms) and total latency (ms) per response; median across responses.
- Completion tokens and tokens/s.
- Peak RSS (MB) for local llama.cpp processes, where sampled.
- Load time where available.
- Failure/timeout/cancel counts.

Unavailable metrics (GPU/VRAM, CPU utilisation, cost for local runs) are reported as unavailable,
not estimated.

## 5. Human evaluation rules

- A human mark is stored as a separate `GenericEvaluation` with `role = human`.
- It takes precedence in the effective score while the original automatic evaluation is retained.
- Review status (`pending`, `accepted`, `rejected`, `needs_revision`) is separate from the score.
  A human mark alone does not remove an item from the pending queue; the reviewer must also save a
  review status. This is recorded as issue PX5-04.
- Blind experiments hide model identities until an audited reveal. Human review can still score a
  response without seeing the identity.
- Internal reviewer simulation must be labelled as such; it is not independent human validation.

## 6. Evaluation configuration used in the pilot

The datasets were imported with `normalized_match`, max score 1.0, `needs_human_review = false`.
The experiment configuration used the dataset evaluator, temperature 0.2, top-p 0.95, top-k 40,
max tokens 512, context 4096, seed 42, repeat penalty 1.1, no GPU layers, batch size 512, and
system prompt: "You are a helpful, accurate assistant. If you are unsure, say so rather than
inventing an answer."

`normalized_match` compares normalized strings. It does not understand paraphrase or extra words.
The real spot-check response "The capital of France is Paris." was semantically correct but scored
0 because the reference was "Paris"; this is expected strict behavior and is recorded as issue
PX5-02. A human reviewer overrode it to 1.0.

## 7. Reproducibility controls

Recorded with each experiment/response:

- dataset and frozen version ID; source SHA-256; schema; split seed and ratios;
- model ID and snapshot (runtime, quantization, file size, provider);
- generation settings and system prompt;
- evaluator method, maximum score and version;
- repeats, split selection, blind flag and external-consent flag;
- timestamps, errors and hardware fields.

Exact reproduction is not guaranteed: local runtimes, sampling, batching and host load can differ.
Reports state this limitation. The pilot did not change any completed result; the real spot check
was a new experiment, and the human mark appended evidence.

## 8. Test battery (1–14) and pass criteria

| # | Test | Pass criterion |
|---|---|---|
| 1 | Deployment, health, schema, security headers | Current build served; health ok; schema 5; CSP/guards present |
| 2 | Workspace create/select and isolation | Pilot data visible in its workspace; cross-workspace reads/writes 404 |
| 3 | Dataset import, mapping, limits, rejected rows | Rows imported with explicit roles; invalid inputs rejected safely; no silent truncation |
| 4 | Versioning, splits, freeze, immutability | Frozen version reproducible; edits refused; v2 coexists with v1 |
| 5 | Model registration/verification and real local inference | Installed model test-prompt ok; one real response recorded; resource gate respected |
| 6 | Provider/external consent | External model test refused while switch off; no network call |
| 7 | Evaluation configuration | Effective evaluator recorded; outcome and explanation stored |
| 8 | Experiment execution (dry-run and real) | Job completes; expected responses stored; dry-run labelled |
| 9 | Blind mode and audited reveal | Hidden label shown; reveal returns real name; audited |
| 10 | Results inspection | Prompts, outputs, scores, coverage, failures, timings inspectable |
| 11 | Comparison view | One row per question; model column; unscored/failures separated |
| 12 | Human review and override | Human mark recorded separately and takes precedence; queue status can be updated |
| 13 | Exports and reopen | All seven formats returned; export matches stored responses; experiment reopens after completion |
| 14 | Failure/recovery/integrity/security | Runtime failure recorded not zeroed; backup restore works; DB integrity ok; 18/18 security checks |

## 9. Pilot success thresholds

The internal pilot is considered technically successful only if all of the following hold:

- all 14 tests execute, with any limitation explicitly recorded;
- zero P0 and zero P1 defects;
- zero data loss and no corruption;
- zero external transmissions while the switch is off;
- zero gate bypasses or unapproved downloads/installations;
- exports match stored evidence;
- workspace isolation holds on read, write and export paths;
- backup/restore and database integrity checks pass.

External human validation is a **separate** threshold. The internal pilot cannot satisfy it.

## 10. Reporting rules

- Percentages always show coverage and sample size.
- Dry-run and mock outputs are labelled and never presented as model performance.
- A single-question spot check is labelled as a mechanics check, not a benchmark.
- Human marks are reported as review evidence, not as an independent gold standard.
- Missing data is reported as missing.
- The release decision distinguishes implemented, tested, verified, simulated and unverified.
