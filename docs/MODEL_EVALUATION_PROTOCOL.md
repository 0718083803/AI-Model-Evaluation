# Model Evaluation Protocol

Date: 2026-12-13
Applies to: generic dataset experiments on frozen Subject Benchmarks v1.0.0

## 1. Purpose

Separate **educational quality** (did the model answer correctly?) from **device performance** (can
it run acceptably on the device?). Both are recorded, but they are never combined into one opaque
score.

## 2. Preconditions

1. The dataset version is frozen. Draft, ready or retired versions cannot start an experiment.
2. Every record is `approved_for_benchmarking`. The freeze gate enforces this for new benchmark
   datasets.
3. Selected models are registered in Model Laboratory with a present file, verified integrity and
   status `load_ok` or `test_prompt_ok`.
4. Generation settings, evaluator and split are fixed before the run.

## 3. Controlled comparison

- **Split**: `test` only (10 records per subject in v1.0.0). Train/dev exist for future work but are
  not used for headline results.
- **Inputs**: identical prompt construction and system instruction for every model.
- **Generation**: identical temperature, max tokens, seed (where supported), timeout and retry policy.
  The current benchmark action uses temperature 0, deterministic seed where the runtime allows it and
  hardware measurement enabled.
- **Repeats**: the same records are re-run. Repeats characterise variance; they are not additional
  test items and must not be pooled as if they were new questions.
- **Isolation**: an experiment references one dataset version. Records from other subjects cannot be
  loaded into it.
- **Judge independence**: model-based judging is refused when the judge is the same model being
  evaluated. No self-verification.

## 4. Educational metrics

Per record the engine stores: outcome, score, max score, method, explanation, confidence, human-review
flag and raw evaluator detail.

Outcomes are one of `correct`, `partially_correct`, `incorrect`, `unanswered`, `skipped`,
`pending_review`, `evaluation_failure`, `timeout`, `runtime_failure`.

Aggregate educational measures:

- mean score and score percentage over **scored** records;
- outcome counts;
- accuracy by topic and difficulty;
- human-review queue size.

Unscored records are excluded from the denominator, not counted as zero. Skipped and pending counts
must be reported alongside any mean so a high score on three answered items is not mistaken for a
benchmark result.

## 5. Performance metrics

The engine records per request: time to first token, total latency, completion tokens, tokens/s and
peak RSS of the runtime process. Aggregates include medians and means over successful requests.

Rules:

- Performance is reported only for records that produced a response; failures are counted separately.
- Cold-load time is not mixed into per-request latency. Model load is verified before benchmarking.
- Results are device-specific. Specs must accompany any published performance number.
- This environment is a desktop test host. Android performance is unmeasured and must not be inferred.

## 6. Failure policy

- Timeout or runtime failure → outcome `timeout`/`runtime_failure`, no score.
- Empty output → `unanswered`, no score.
- Missing reference → `skipped`, no score.
- Invalid judge output/provider failure → `evaluation_failure`, no score.
- Unsupported capability (sandboxed code execution) → `skipped` with an explicit reason.
- No fake zero, no replacement response, no silent model substitution.

## 7. Human review

Items scored by `reference_tokens` that land in `partially_correct`, and every item using `human` or
`none`, are flagged or left `pending_review`. A human decides the final mark. Human overrides are
recorded separately from the automatic verdict.

## 8. Reporting

A benchmark report must include:

- dataset name, version, canonical SHA-256 and approval state;
- split name and seed;
- model names, repository revisions, quantisations and checksums;
- generation settings and repeats;
- per-record outcomes and aggregate educational metrics with unscored counts;
- performance metrics with host specifications;
- explicit limitations and any reviewer decisions.

## 9. Current status

No official benchmark result exists yet. The five datasets are awaiting human approval and are not
frozen, so the protocol above is ready but has not produced validated scores.
