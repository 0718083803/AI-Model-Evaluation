# Phase 2 acceptance audit

> Implementation status (2026-12-11): the changes planned in section 5 were implemented and the real
> ten-question run was completed through an isolated data directory. Results, evidence and the
> remaining gaps (production-app restart, human review, one repeat) are in
> [PHASE_2_ACCEPTANCE_REPORT.md](PHASE_2_ACCEPTANCE_REPORT.md). This audit is kept as written before
> implementation.

Date: 2026-12-11
Scope: end-to-end evaluation of the installed **Qwen2.5-0.5B-Instruct Q4_K_M** from model selection through
persisted results and a report.
Method: read the running code and the live SQLite database; re-check the installed model, runtime
configuration and available memory. No application files were changed before this audit was written.

Concurrency check: another session last changed `backend/nexora_eval/api/generation.py` and the database
generation tables at 00:52. The files this phase needs (`orm.py`, `db.py`, `evaluation/*`, `api/experiments.py`,
`jobs.py`, `EvaluationCentre.tsx`, `Results.tsx`) have not changed since 00:36–00:52. The app is running
(PIDs 19412/19444, port 8765) and **no llama-server process is running**.

---

## 1. What already works

### Model registry and runtime
- The Qwen model is registered as `mdl_847660da58ad44ef8cf7` with one managed file
  `data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf`.
- File size is 491,400,032 bytes and its SHA-256 is `74a4da8c…a9db`, matching the expected Hugging Face
  LFS digest recorded at installation. `model_files.status = present`.
- The model metadata records `architecture = qwen2`, `quantization = Q4_K_M`, `parameter_count = 630,167,424`,
  `context_length = 32,768`, runtime `llamacpp_server`.
- `llama-server.exe` exists at the configured Settings path and the existing `provider_for_model()` path
  performs the resource gate, single-resident-model loading, health check, RSS sampling, cancellation and
  crash reporting.
- The **application-managed load/test path has not been recorded** for Qwen in this database:
  `verification_status = metadata_ok`. The successful response in the previous milestone was produced by a
  directly started `llama-server` on a private port, not by the Model Laboratory Load button or an
  experiment job.

### Evaluation engine (real code, not a mock)
- `POST /api/experiments` validates model IDs, benchmark versions (must be `published`), prompt template,
  split and scoring profile; it snapshots the model, prompt, judge and generation configuration into the
  experiment.
- `experiments.run` is a resumable background job with `resource_key="inference"`. It skips
  `(experiment_model, benchmark_question, repeat)` combinations that already exist, so a resumed run does
  not duplicate completed responses (enforced by a database unique constraint as well).
- Each request goes through the real provider returned by `provider_for_model()`; a dry-run model uses
  `mock` and is explicitly flagged as a dry run in the model snapshot.
- Per response it records prompt, response text, status (`ok`/`empty`/`timeout`/`runtime_failure`), TTFT,
  latency, completion tokens, tokens/s, peak RSS and seed; runtime failures do not delete successful
  responses.
- Deterministic marking exists for multiple-choice and numeric answers. Subjective answers use an optional
  AI judge or wait for human marking. A human mark overrides the scored outcome; calibration marks are kept
  separate.
- Aggregation (`scoring.py`) computes academic percentage, coverage, outcome counts, subject/topic/
  difficulty/question-type breakdowns, deployment metrics and consistency; unscored answers are excluded
  from percentages and reported as coverage.
- Experiment-level CSV, JSON and HTML exports exist. Experiments can be cancelled and resumed from the
  Results screen.

### Persistence
- SQLite (WAL) stores datasets, benchmark versions and frozen question snapshots, experiments, models,
  responses, evaluations and human marks. The production database currently contains two models, two
  prompt templates, one scoring profile and no benchmarks, experiments or responses.
- `ModelResponse` has a unique constraint on `(experiment_model_id, benchmark_question_id, repeat_index)`,
  and the runner's `existing` set is rebuilt from the database on resume.

### Frontend
- Evaluation Centre selects installed models and published benchmark versions, selects a prompt template,
  generation settings, judge and scoring profile, starts the experiment and shows queued/running progress.
- Results shows the score, coverage, subject breakdowns, deployment metrics, consistency and answer
  inspection; a human score and comment can be saved per answer.
- The UI already labels dry-run models and hidden test splits.

---

## 2. What is incomplete (relative to this phase)

1. **No smoke-test dataset** `QWEN_0.5B_SMOKE_TEST_V1` exists. There are zero benchmark suites/versions and
   zero questions in the production database.
2. **No deterministic four-dimension marker for free-text answers.** The existing deterministic graders
   cover only MCQ and a final numeric value; they do not score factual correctness, completeness,
   reasoning/working and instruction following independently, do not apply the exact two-sentence rule, and
   do not check mathematics step by step. Without a judge, every free-text answer would be
   `pending_review`.
3. **Human-review status is not separate from the score.** There is a boolean `needs_human_review` and a
   human score/comment, but no persistent status `pending / accepted / rejected / needs_correction` that can
   be set without changing the model's score.
4. **Per-question acceptance evidence is incomplete.** `ModelResponse` records `created_at`, latency and
   token metrics but not explicit start/completion timestamps, the inference provider, the context length,
   the generation settings used, or a "real inference" flag. Those values currently have to be inferred
   from the experiment config and model runtime.
5. **Interrupted experiments are not reconciled on startup.** `recover_interrupted_jobs()` re-queues or
   marks interrupted jobs, but an experiment whose job is interrupted can remain `running` in the
   experiments table, so the UI may show it as running forever.
6. **Evaluation Centre cannot review benchmark questions before starting** and does not show the selected
   benchmark's items except the count.
7. **No Markdown acceptance report.** Exports are CSV/JSON/HTML only; the required
   `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md` does not exist.
8. **No dedicated Phase 2 tests** for four-dimension marking, human-review separation, real-vs-mock
   inference evidence, interrupted-experiment status, resume-without-duplicates in a full experiment, or
   report generation.

---

## 3. What is simulated

- The `mock` runtime (`MockProvider`) is a scripted dry-run model used for UI and pipeline tests. It is
  correctly labelled `is_dry_run` and must never be counted as Qwen evidence.
- The previous "Qwen runtime load" was a direct `llama-server` check, not an application-managed experiment.
- No current benchmark/experiment data is simulated: there is simply none.
- The AI judge (if configured) is an external or local model estimate; no judge provider is configured in
  this database and none will be used for acceptance.

---

## 4. What is genuinely connected to the real model

- The model file, SHA-256, GGUF metadata, managed path and file status are real and verified.
- `provider_for_model()` genuinely starts the configured `llama-server` binary with the real GGUF path,
  binds it to `127.0.0.1`, waits for `/health`, and sends OpenAI-compatible chat requests.
- `runner._job_run_experiment()` genuinely calls that provider for every unanswered item and persists the
  returned text and metrics.
- The missing link is evidence: no app-managed Qwen load/test prompt and no experiment responses are
  recorded yet. This phase must produce that evidence through the running application, not by hand.

---

## 5. What must change to complete acceptance

All changes will be additive and backward-compatible.

### 5.1 Data (production database, additive)
- Create the suite/version `QWEN_0.5B_SMOKE_TEST_V1` with the ten specified questions, subjects, reference
  answers, four 5-mark rubric dimensions and deterministic marking specifications.
- Approve the questions through the existing review workflow, assign every item to the `validation` split
  (these are not hidden examination questions; they are a transparent smoke test), and publish version 1
  so its question snapshots are frozen and reproducible.
- Store the deterministic marking specification in `benchmark_versions.marking_rules`, keyed by question
  ID, so it is frozen with the benchmark version and does not depend on the model seeing an answer key.

### 5.2 Schema migration 3 (additive columns only)
Add to `model_responses`:
- `started_at`, `finished_at` (per-question wall-clock timestamps);
- `inference_provider` (e.g. `llamacpp_server`, `mock`), `n_ctx`, `generation_settings` (JSON);
- `real_inference` (boolean; true only for a genuine non-mock inference that returned text);
- `review_status` (`pending` | `accepted` | `rejected` | `needs_correction`), `review_comment`,
  `reviewed_at`.

No existing column is removed or renamed and no existing row is rewritten.

### 5.3 Deterministic smoke marker
- Add a minimal `deterministic_smoke_v1` marker selected only when the benchmark version explicitly asks
  for it. It awards four dimensions of 0–5: factual correctness, completeness, explanation/reasoning and
  instruction following (20 per question, 200 total).
- It accepts equivalent wording through concept/alternative patterns, requires the correct final value
  for calculations, checks working steps separately, applies exactly two sentences to GEN-02, honours
  "show your working", and flags ambiguous/partial evidence for human review. It never awards marks for a
  confidently wrong final value.
- The wider MCQ/numeric/judge engine and existing benchmark data are unchanged. The marker returns
  dimension scores in the existing 0–1 store plus the four raw 0–5 dimensions for the report.

### 5.4 Runner and jobs
- Record the new per-response fields around each provider call.
- Mark `real_inference` false for mock runs and failed/load-failed calls.
- On startup, map an interrupted/requeued job back to its experiment status so the UI does not show a dead
  experiment as running.

### 5.5 API and UI
- `GET /api/experiments/{id}` and `/responses` expose the new evidence and review status.
- `POST /api/responses/{rid}/review` sets only the human-review status (audited); it does not alter the
  model score.
- Evaluation Centre gains a compact "selected questions" preview (subject, marks, wording) and a dry-run
  warning.
- Results gains a review-status filter/column and Accept / Reject / Needs correction / Pending actions,
  plus real-inference/provider/timestamp evidence in the answer inspector.
- Status badges distinguish queued, running, completed, completed with failures, failed, interrupted,
  cancelled and the human-review states.

### 5.6 Report and tests
- Add a Markdown report builder and a script that writes
  `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md` from the persisted experiment (model info, summary,
  every question with response/reference/four dimension scores/human status/timing, findings and the
  explicit "preliminary smoke test" label).
- Add backend tests for model rejection, mock-vs-real evidence, timeout/unavailable/malformed handling,
  deterministic dimensions, two-sentence rule, step marking, persistence, resume without duplicates,
  interrupted status, review separation and report generation; run the existing suites, TypeScript checks,
  production build and the real smoke test separately.

### 5.7 Acceptance run
- Verify model identity/integrity again, check resources, then run the ten questions through the running
  application against Qwen with modest consistent settings (temperature 0.2, max_tokens 256, n_ctx 2048,
  seed 42), capture every response and metric, mark deterministically, leave human review pending, export
  the report, and record the result honestly.
- If the resource gate refuses because the machine lacks RAM, record that as an incomplete acceptance item;
  do not bypass it or fabricate inference evidence.

---

## 6. Audit conclusion

The evaluation pipeline is real and reusable, but it has never carried a real installed model end to end.
The missing pieces are a frozen smoke dataset, four-dimension deterministic marking, separate human-review
status, per-response acceptance evidence, startup reconciliation, a Markdown report and tests. These can be
added without rebuilding the architecture or touching existing models, documents and results.
