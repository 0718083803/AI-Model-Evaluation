# Architecture

## Overview

```
Browser (Chrome/Edge)  ──HTTP 127.0.0.1──▶  FastAPI (uvicorn, single process)
   React + TS SPA                              │
                                               ├─ api/*            HTTP routers (thin)
                                               ├─ documents/       scan · extract · classify · permissions
                                               ├─ dataset/         exam extraction · AI drafting · validation · review
                                               ├─ benchmarks/      suites · versions · splits · publish/freeze
                                               ├─ modellab/        GGUF reader · HF discovery · downloads · fit estimate
                                               ├─ providers/       chat adapters: OpenAI-compatible · Ollama · llama-server · dry-run
                                               ├─ evaluation/      templates · retrieval · graders · judge · runner · scoring
                                               ├─ reports/         CSV / JSON / HTML
                                               ├─ devices/         ADB bridge (read-only)
                                               ├─ jobs.py          persistent background jobs
                                               └─ db.py / orm.py   SQLite (WAL) + SQLAlchemy 2 + migrations
                                                        │
                                   data/nexora_eval.sqlite3, data/logs, data/backups, data/models
```

Modules communicate through the database and small service functions; the evaluation engine only knows the `ChatProvider` interface, so model runtimes, documents and benchmarks are decoupled.

## Key interfaces

- **`ChatProvider.chat(messages, params, timeout) -> GenerationResult`** (`providers/base.py`): `text`, `ttft_ms`, `latency_ms`, `completion_tokens` (with how it was counted), `tokens_per_s`, `peak_rss_mb`. Implementations: `OpenAICompatProvider` (streaming SSE; also used for llama-server), `OllamaProvider` (native timing counters), `LlamaCppProvider` (managed `llama-server` process plus RSS sampler), `MockProvider` (dry-run).
- **Job handlers** (`jobs.py`): `@handler("kind") def fn(ctx: JobContext)`. `ctx.update(progress, total, message)` and `ctx.check_cancelled()`. Jobs persist in the `jobs` table. Resumable jobs are re-queued after restart; others are marked `interrupted`. A `resource_key` (e.g. `inference`) makes jobs exclusive, so two experiments never load models at once.
- **Document pipeline**: `extract(path) -> ExtractionResult(pages[PageText(page_number, text, method, image_count, ocr_confidence)], text_kind, status)` → `classify(filename, pages, page_count) -> ClassificationProposal` (each field with confidence and evidence).
- **Exam extraction**: `extract_questions([(page, text)]) -> [ExtractedQuestion]` (numbering, stem, marks, section, paper/year, type, options, flags).
- **Graders**: `grade_mcq`, `grade_numeric` (deterministic) and `judge(provider, snapshot, response) -> JudgeVerdict` (validated, clamped, blinded).

## Data model (SQLite)

`provider_configs` · `models` · `model_files` · `model_configs` · `documents` · `document_classifications` (append-only) · `document_provenance` · `extracted_pages` · `questions` · `reference_answers` (versioned) · `marking_rubrics` (versioned, mode all|pool) · `review_decisions` · `benchmark_suites` · `benchmark_versions` · `benchmark_questions` (membership + split + **frozen snapshot**) · `prompt_templates` (versioned) · `scoring_profiles` (versioned) · `experiments` (complete frozen config) · `experiment_models` (model snapshot, blind label) · `model_responses` · `evaluation_results` (primary / second_judge / human / calibration; `is_current`) · `criterion_scores` · `hardware_measurements` (with `available` flag) · `device_tests` · `jobs` · `audit_records` · `schema_version`.

All IDs are stable prefixed strings (`doc_…`, `q_…`, `exp_…`).

### Historical integrity

- Publishing a benchmark version stores a snapshot of each question, its answer key and rubric. Experiments read **only** snapshots, so later edits never change past results. Changes require a new version.
- Re-evaluations add new `evaluation_results` rows and mark older ones `is_current=false`. Nothing is overwritten.
- Each experiment stores its full configuration: prompt text, generation settings, judge snapshot (no secrets), scoring weights, model checksums.

## Request flow: one experiment answer

1. Runner loads the model once (`provider_for_model`; one resident llama-server, re-launched if runtime settings differ).
2. Renders the frozen template with the snapshot (plus BM25-retrieved notes in Nexora-integrated mode).
3. Streams the answer, recording TTFT, latency, tokens/s and peak RSS.
4. Saves the response **before** evaluation.
5. Evaluation: runtime failure/timeout/empty → recorded outcome; MCQ → exact match; numeric → tolerance; subjective → judge (only if allowed by the external-transmission policy), optional second judge with disagreement flag; otherwise `pending_review`.
6. Scoring reads the *effective* evaluation (current human mark > current primary).

## Security model

- Binds to `127.0.0.1` only. LAN binding needs an explicit `allow_lan`.
- Host-header allow-list (DNS-rebinding protection) and an `X-Nexora-Client` header on all state-changing requests (CSRF protection; no CORS enabled).
- Secrets live in the OS keyring (Windows Credential Manager) or `NEXORA_SECRET_*` env vars. The API only reports `configured: true/false`. Logs pass through a redaction filter.
- The only executables run are the user-configured `llama-server`, `tesseract` and `adb`, with argument lists (`shell=False`). Nothing from a downloaded model is executed. Downloads are limited to `.gguf` files and verified against source SHA-256 when available.
- External AI calls require a global opt-in **and** per-document `external_processing_permitted=true`. Only question-level content is sent.
