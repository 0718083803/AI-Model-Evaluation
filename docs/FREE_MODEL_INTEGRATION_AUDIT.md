# Free model integration — architecture audit (Phase A)

Date: 11 Dec 2026. Scope: what already exists in Nexora Eval Lab v0.1.0 for running free local
models in Dataset Studio, what is missing, and the smallest plan that closes the gap without
duplicating runtimes, document processors, job queues or dataset services.

## 1. Observed state of this computer and installation (measured, not historical)

| Item | Observed 11 Dec 2026 |
|---|---|
| OS / CPU | Windows 11 Pro; 6 physical / 12 logical cores (AMD Ryzen) |
| RAM | 7,399 MB total, **759 MB available** at the time of inspection |
| Disk free (data drive) | 4,434 MB |
| GPU | Not detected (no detection implemented; CPU-only build of llama.cpp is configured) |
| Python (backend venv) | 3.14.7 |
| Node / npm | 26.14.0 / 11.21.3 (frontend `node_modules` not installed; `frontend/dist` is prebuilt) |
| llama.cpp | `tools/llama.cpp/llama-server.exe` configured in Settings; it has already served SmolLM2-135M successfully (log: ~83–96 tokens/s generation) |
| Running processes | The user's Nexora Eval Lab instance (`python -m nexora_eval`, 2 processes) and one `llama-server.exe` with SmolLM2-135M loaded |
| Backend tests | 45 passed, 1 skipped (baseline before this milestone) |
| Database | schema v1; 32 documents, 378 extracted exam questions, 0 benchmark suites, 0 provider configs |

### Qwen2.5-0.5B-Instruct Q4_K_M download — **not complete, file corrupt**

| Check | Result |
|---|---|
| Source | `Qwen/Qwen2.5-0.5B-Instruct-GGUF`, revision `9217f5db…`, file `qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| Expected size / SHA-256 (from HF API) | 491,400,032 bytes / `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| File on disk | `data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf.checksum-mismatch` — full size, **SHA-256 `4e91e847…` (mismatch)**, quarantined by the existing verifier |
| Model record | none (only SmolLM2-135M is registered) |
| Probable cause | Job history shows two download jobs for the same file created 5 s apart (21:45:25 and 21:45:30 UTC) that ran concurrently, both appending to the same `.part` file after the first attempt stopped at 134,437,260 bytes. The bytes after that point are therefore suspect; a later single-writer job resumed to full size. The in-process duplicate guard (`_ACTIVE_DOWNLOADS`) and API-level `_refuse_duplicate` exist in the current source, but the job history shows they did not prevent this run (the running app may predate them — its compiled bytecode contains strings that are not in the current source). |

Conclusion: the model is **not** installed or verified. The existing checksum gate worked
correctly. Recovery must reuse the quarantined file (no second copy) and repair only the bytes
that differ, ending with a full SHA-256 verification.

## 2. What already works and will be reused

| Area | Existing implementation | Reuse decision |
|---|---|---|
| Provider interface | `providers/base.py` `ChatProvider.chat()` → `GenerationResult` (TTFT, latency, prompt/completion tokens, tokens/s, finish reason, peak RSS) | Keep. Extend with cancellation, JSON mode, capability flags. |
| llama.cpp runtime | `providers/llamacpp.py`: `LlamaServerProcess` (explicit args, loopback, free port, health wait, log file), `LlamaCppProvider` (OpenAI-compatible streaming, RSS sampling), `LoadedModelRegistry` (one resident model) | Keep. Add exit-code capture, resource gate before start, foreign-runtime detection. |
| OpenAI-compatible / Ollama adapters | `openai_compat.py` (streaming, usage, llama.cpp timings), `ollama.py` | Keep as the future-provider path (no new runtimes installed). |
| Mock provider | `providers/mock.py` (scripted responder) | Keep for deterministic tests. |
| Model registry | `LLMModel` + `ModelFile` with SHA-256, provenance, verification status, compatibility estimate | Keep. Register the repaired Qwen file through `register_gguf`. |
| GGUF reader | `modellab/gguf.py` (architecture, quantisation, ctx length, params, licence, chat template) | Keep. Use for runtime-compatibility checks. |
| HF discovery | `modellab/hf.py` (search, details, per-file size/SHA-256/quant, split detection) | Keep. Add a catalogue assessment that hides files lacking the information needed for a responsible choice. |
| Downloads | `models.download` job: resume via Range, retries, size + SHA-256 check, quarantine | Keep. Add a repair mode for quarantined files. |
| Fit estimate | `modellab/compat.py` (weights + KV cache + overhead vs RAM) | Keep. Turn it into an enforced gate (it is advisory only today). |
| Documents | scanning, extraction with page provenance, classification, `DocumentProvenance` permission record, `check_local_operation` | Keep. Tighten the gate for benchmark-question creation (see §3). |
| Exam extraction | `dataset/exam_extract.py`: numbering, sub-parts, stems, printed marks, years, MCQ options, figure detection | Keep. Add exam-structure metadata fields. |
| Answer/rubric drafting | `dataset.generate_references` job, versioned `ReferenceAnswer` / `MarkingRubric` | Extend (local model selection, batch records, visual/marks gates). |
| Textbook generation | `dataset.generate_from_textbook` job, `select_passages`, verbatim-overlap check | Extend (chunk records, resume, settings, metadata, labels). |
| Validation | `dataset/validation.py`: 12 deterministic checks | Extend with structural (Stage A) and academic (Stage B) checks. |
| Human review | `review_question`: approve/reject/needs_revision/expert/retire/reopen, approval re-runs validation | Keep (Stage D). |
| Benchmarks | suites, versions, seeded stratified splits, publish = frozen snapshots, hidden test masking | Keep. Add categories, near-duplicate-aware splits, permission gate. |
| Jobs | persistent queue, cancel, restart recovery, `resource_key` exclusivity | Keep. Use `resource_key="inference"` for all generation jobs. |
| Secrets / settings | keyring secrets, `settings.json` | Keep. No new secrets needed (no paid APIs). |

## 3. Gaps found

1. **Dataset Studio cannot use an installed local model.** Generation only resolves a
   `ProviderConfig` via Settings roles; there are none configured, and the llama.cpp models in
   Model Laboratory are not selectable as generators.
2. **Permission gate is too permissive for this milestone.** With the default
   `local_permission_policy = "flag"`, documents with `UNKNOWN` / `PUBLIC_DOWNLOAD_ONLY` /
   `PERMISSION_PENDING` status are *allowed* for adaptation and extraction (flagged). The
   milestone requires blocking benchmark-question creation from such sources;
   `PERMISSION_GRANTED` must allow only explicitly granted uses.
3. **No resource enforcement.** The fit estimate is advisory; nothing stops loading a model when
   RAM is short; dataset jobs do not take the `inference` resource key, so a generation job and
   an experiment could load models concurrently; foreign `llama-server` / Ollama processes are
   not detected.
4. **No cancellation inside a generation call**, no runtime exit code reporting, no JSON-mode
   request to llama-server.
5. **Batch processing is all-or-nothing per job**: no per-chunk records, no retry-failed-only,
   no pause/resume semantics beyond cancel, duplicate prevention relies on text equality only.
6. **Missing metadata**: record label (`SYNTHETIC_BENCHMARK_QUESTION` / `SOURCE_EXAM_QUESTION`),
   subtopic, form, generation model ID, prompt version, full generation config, verification
   status, exam board/session/paper/sub-question, visual references.
7. **Exam answers are generated even when a diagram is missing**; marks may be invented when not
   printed (the rubric total falls back to the model's sum).
8. **No independent verification stage** (Stage C) and no record of generator vs verifier.
9. **Benchmarks lack categories** (synthetic / exam / mixed) and splits can place near-duplicates
   in different splits (leakage).
10. **No generation-model comparison** separate from tutor evaluation.
11. **Catalogue** shows any GGUF file; there is no "enough information to choose responsibly"
    filter or runtime-architecture check.
12. **Quarantined downloads cannot be repaired**; the only option is a full re-download.

## 4. Smallest implementation plan (phases B–J)

| Phase | Change | Files |
|---|---|---|
| B | `repair_download` (block-compare against ranged re-fetch, write only differing blocks, full SHA-256 at the end); register the verified file | `modellab/service.py`, `api/models.py` |
| C | Real inference smoke test via the existing `LlamaServerProcess`, behind the new resource gate | `modellab/resources.py`, `scripts/real_inference_check.py` |
| D | `model_id` option for dataset jobs → `provider_for_model`; cancellation + JSON mode + exit code in providers; all dataset jobs use `resource_key="inference"` | `providers/*`, `dataset/service.py` |
| E | Textbook workflow: chunk planner (page/passage references, ctx-bounded), `GenerationBatch` / `GenerationChunk` records, settings, labels, metadata | `dataset/batches.py`, `dataset/prompts.py`, migration 2 |
| F | Exam workflow: visual/marks gates, `SOURCE_EXAM_QUESTION`, exam structure fields, uncertainty flags | `dataset/batches.py` |
| G | Stage A structural + Stage B academic validators; Stage C verifier job with independence flag | `dataset/quality.py`, `orm.py` |
| H | Review status mapping and approval rules (existing review service, extended checks) | `dataset/service.py` |
| I | Pause/resume/retry-failed, interrupted-batch recovery, resource gate everywhere | `dataset/batches.py`, `modellab/resources.py` |
| J | Benchmark categories, permission gate, near-duplicate-aware splits; generation-model comparison; UI; docs | `benchmarks/service.py`, `api/*`, `frontend/src/pages/*`, `docs/*` |

Schema changes go through a new append-only migration (v2) using `ALTER TABLE … ADD COLUMN`
and new tables; the automatic pre-migration backup is kept.

## 5. Decisions and constraints

- No new runtimes are installed; Ollama stays an optional provider that is only used if the
  user already runs it.
- No cloud provider is added; external providers remain blocked unless the existing master
  switch and per-document permission both allow them.
- No model is downloaded automatically. The Qwen repair re-fetches only the byte ranges needed
  to complete the download the user already started.
- The user's document permission records are not modified. Real-inference demonstrations use
  short original passages written for this project and recorded as `ORIGINAL_USER_CREATED` in an
  isolated data directory, so the user's library and database are not polluted.
