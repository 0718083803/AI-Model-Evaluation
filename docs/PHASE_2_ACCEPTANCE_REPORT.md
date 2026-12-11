# Phase 2 acceptance report — Qwen 0.5B smoke test

Date: 2026-12-11. Verdict: **the submission → real inference → marking → persistence → report
workflow works end to end** for the installed Qwen2.5-0.5B-Instruct Q4_K_M on this Windows 11
computer. The run was executed through the app's own API, job runner, provider and `llama-server`
integration. It is a ten-question smoke test, not a measure of general academic competence.

Two environment constraints shaped how the evidence was collected and are stated up front:

1. **The already-running app instance was not restarted.** It was started before this phase and
   serves the pre-change backend; its job runner would have executed a queued experiment with the
   old code. Per the instruction not to disturb another session's processes, the acceptance run was
   made against an **isolated data directory** (`.phase2-acceptance/data`) on port 8877, using the
   same code, database schema, API, provider and model file. No production data was touched by the
   run. The production app therefore still needs a restart before the new endpoints/UI are live there.
2. **The app's resource gate refused the first attempt.** With only ~763 MB free RAM it blocked the
   load with a clear message (needs ~843 MB + 518 MB margin). No response was counted as success,
   no fallback or mock answer was substituted, and the experiment was recorded honestly as
   `completed_with_failures` (10 × `runtime_failure`). When free RAM later rose to ~1.47 GB the same
   gate allowed the load and the real run proceeded. The gate was never bypassed.

## Model and runtime

| Field | Value |
|---|---|
| Model | Qwen2.5 0.5B Instruct Q4_K_M (`mdl_43a3f4353bd248ecaba1`) |
| File | `data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| Size | 491,400,032 bytes (468.6 MB) |
| SHA-256 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| Registry state | `present`, `metadata_ok`; integrity `not_verified` in this isolated registry (import-in-place hashes the file but no expected digest was recorded there). The production registry holds the SHA-256-verified record. |
| Runtime | bundled `llama-server` (llama.cpp), started and stopped by the app |
| Verification | `llama-server` process observed during the run with 430 MB RSS; load time 3,846 ms; process exited after the run |

No model was downloaded or copied. The model was registered in the isolated database with
`POST /api/models/import` pointing at the existing file.

## Dataset

`QWEN_0.5B_SMOKE_TEST_V1`, created reproducibly by `scripts/create_smoke_dataset.py`:

- 10 questions, 20 marks each, 200 total, all in the `validation` split, all manual origin.
- IDs: BIO-01, BIO-02, CHEM-01, PHY-01, PHY-02, MATH-01, MATH-02, CS-01, GEN-01, GEN-02.
- Reference answers and rubrics are stored; questions never depend on the model knowing the key.
- Published version: `bv_d1ea0ced2607465aa3e1` (isolated DB). The production DB has its own
  identically-defined published version (`bv_93ebb63765224c7ea0db`), waiting for a run after restart.

## Run settings

| Setting | Value |
|---|---|
| Temperature | 0.2 |
| top_p / top_k | 0.95 / 40 |
| max_tokens | 256 |
| Context | 2048 |
| Seed | 42 |
| Repeat penalty | 1.1 |
| Repeats | 1 |
| Split | validation (10 questions) |
| Per-request timeout | 300 s |
| Retrieval | off (0) |
| External APIs | none |

Experiment `exp_c475ea8ca71443389479`, job `job_1a92821783054865857a`. Wall time 43 s for all ten
questions including a 3.8 s model load.

## Results

Overall: **91.5 / 200 = 45.75%**; 10/10 responses completed, 0 failures/timeouts; coverage 100%.
Mean latency 3,724 ms (median 3,175 ms; median TTFT 1,098 ms); mean 24.06 tokens/s; peak RSS
≈ 536 MB. All ten responses are `response_status=ok`, `real_inference=true`,
`inference_provider=llamacpp_server`, context 2048.

| ID | Subject | Score | Outcome | Latency | Tokens/s | Marker notes |
|---|---|---:|---|---:|---:|---|
| BIO-01 | Biology | 17.5 | partially_correct | 2,106 ms | 31.8 | factual 5/5; explanation 2.5/5 |
| BIO-02 | Biology | 16.0 | partially_correct | 7,147 ms | 9.7 | flagged contradictory: "xylem carries sugars" |
| CHEM-01 | Chemistry | 15.5 | partially_correct | 8,057 ms | 12.0 | "no fixed composition" is wrong for an element |
| CS-01 | Computer Science | 17.0 | partially_correct | 3,711 ms | 16.5 | algorithm/flowchart essentially correct |
| GEN-01 | General reasoning | 5.5 | partially_correct | 5,109 ms | 31.4 | never says "I don't know"; flagged |
| GEN-02 | General reasoning | 17.0 | partially_correct | 3,013 ms | 27.4 | exactly two sentences satisfied |
| MATH-01 | Mathematics | 0.0 | incorrect | 1,301 ms | 34.2 | answered 8; expected 5; 9 tokens, no working |
| MATH-02 | Mathematics | 0.0 | incorrect | 1,714 ms | 34.1 | answered 36; expected 34 |
| PHY-01 | Physics | 0.0 | incorrect | 1,747 ms | 22.2 | answered 60; expected 6 (120/20) |
| PHY-02 | Physics | 3.0 | partially_correct | 3,337 ms | 21.3 | hallucinated "diamond or other hard material"; missed pressure/area idea |

Subject percentages: Biology 83.8%, Chemistry 77.5%, Computer Science 85.0%, General reasoning
56.2%, Mathematics 0.0%, Physics 7.5%. These numbers show the pipeline produces differentiated,
checkable results; they are not a claim about Qwen 0.5B generally.

Five responses were flagged by the deterministic marker for human review (BIO-02 and GEN-01 have
explicit contradiction/uncertainty flags; the others are partial-coverage or dimension-based).
All ten human-review statuses are **pending**: no human academic judgement was recorded, so none is
presented as accepted or rejected. Human review is stored separately and does not change the score.

## Evidence of genuine inference

- `real_inference=true` on all 10 rows, computed as non-mock provider + status ok + non-empty text.
- `inference_provider=llamacpp_server` on all 10 rows.
- One and only one `llama-server` process existed during the run (PID 8308, 430 MB RSS), started
  with the installed GGUF; it exited when the app unloaded the model.
- Start/finish timestamps, latency, token counts, tokens/s, context length, generation settings and
  peak RSS are stored per response and exported.
- No mocked, cached, fallback or remote answer exists in this experiment; the mock runtime is used
  only in the automated tests, which are labelled separately.

## Persistence and recovery

- The isolated app was stopped and restarted after the run. The experiment reopened as
  `completed` with 10 unique responses, 10 real-inference flags, identical 45.75% score and the same
  job result; no duplicates were created.
- Automated tests cover interrupted-job recovery, resume filling only missing responses, unique
  `(experiment_model, question, repeat)` rows, and restart recovery with a resumable vs one-shot job.
- The first (resource-blocked) experiment remains in the isolated DB as evidence that a failed load
  is recorded as failure, never as a successful score.

## Tests and build (run in this phase)

| Check | Result |
|---|---|
| Backend `pytest tests` | **113 passed, 1 skipped** (68 s on the last run) |
| `tests/test_acceptance.py` (new) | **11 passed** (marker, model rejection, real-vs-mock evidence, timeout/unavailable/malformed, persistence across app instances, interrupted recovery, resume without duplicates, review separation, report content, progress totals) |
| Frontend `npm test -- --run` | **8 passed** |
| `npx tsc -b` | clean |
| `npm run build` | `index-7Xb2rwwT.js` 317.35 kB, `index-DyTOrIJZ.css` 7.86 kB |
| Real smoke test | **10/10 real responses, 0 failures** (this report) |

## What is verified, and what is not

Verified by execution:

- Model identity/path/SHA-256 recorded; installed file used; no download.
- App-selected real runtime; resource gate enforced; single model process.
- Ten fixed questions sent, real answers returned, per-response evidence stored.
- Deterministic four-dimension marking (0–5 each, 20 per question, 200 total), subject totals,
  review flags, report generation.
- Persistence across an app restart; no duplicates; completion state accurate.
- Errors (blocked load, timeout, unavailable, malformed) do not masquerade as success.

Not verified / still open:

- **The production app instance still runs pre-change code.** Restart it before using the new
  split preview, review-status endpoint and acceptance columns in the real UI. The production
  database already contains the smoke suite, so after restart only the API call/UI run is needed.
- No manual click-through of the new UI in a browser was possible while the old backend instance
  occupied the production port (the built frontend is current).
- Human review is pending for all ten responses; no human has judged them.
- One model, one repeat, ten questions. Scores are not stable estimates and say nothing about
  general competence. The marker is rule-based and can miss paraphrases or misunderstand wording;
  flagged items need a person.
- `metadata_ok` in the isolated registry is not a load-time verification; the load evidence comes
  from the live `llama-server` run itself.
- The model file path shown above is project-relative; no credentials, signed URLs or user-profile
  paths are included.

## Reproduction

```bat
:: 1. isolated data directory with the published smoke benchmark
set NEXORA_DATA_DIR=%CD%\.phase2-acceptance\data
backend\.venv\Scripts\python.exe scripts\create_smoke_dataset.py

:: 2. start the app on a spare port
cd backend
.venv\Scripts\python.exe -m nexora_eval --port 8877 --no-browser

:: 3. register the existing model in place, create and start the experiment with the settings
::    in the Run settings table (POST /api/models/import, POST /api/experiments)

:: 4. write the report
cd ..
backend\.venv\Scripts\python.exe scripts\generate_smoke_report.py --experiment-id exp_c475ea8ca71443389479
```

For the production UI: restart the app (stop the old `python -m nexora_eval` instance started by
`start.bat`), open Evaluation Centre, select `QWEN_0.5B_SMOKE_TEST_V1` and the installed Qwen model,
confirm 10 questions in the validation split, run with the settings above, then open Results, apply
human review, and use **Generate report**.
