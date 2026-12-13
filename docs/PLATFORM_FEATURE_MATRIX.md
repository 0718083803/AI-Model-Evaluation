# Feature completion matrix

Status key: **✅ implemented and verified** · **🟡 implemented with a stated limitation** ·
**⛔ not implemented / not possible in this environment**. "Verified by" refers to the
automated tests in `backend/tests/test_platform.py` unless stated otherwise.

Date: 2026-12-12 (updated after Phase 6 external-pilot preparation).

> **Phase 6 update.** Six Phase 5 issues were fixed: all-rejected imports now create nothing;
> `normalized_match` ignores case, punctuation and whitespace (but not paraphrase); experiment
> summaries state response rows and question rows separately; dataset experiments support an atomic
> human mark + review status; dataset detail has a URL deep link; and the two workflows are labelled
> **Dataset experiments** and **Benchmark evaluation**. Regression: 193 backend passed / 1 skipped,
> 32 evaluator reliability cases, 8 frontend passed, clean build. External human validation is
> **not yet completed**; no participant has been observed.

## Workspaces

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Create, edit, duplicate, archive, delete | ✅ | API `/api/workspaces`; test `test_workspaces_…` |
| Safeguards | ✅ | Default education workspace cannot be archived/deleted; non-empty workspaces refuse deletion; duplicate copies datasets with provenance |
| Independent datasets/experiments/reviews | ✅ | All queries filter `workspace_id`; cross-workspace reads return not-found |
| Direct-ID access is workspace-scoped | ✅ | Experiments, responses, reviews, exports, benchmarks, analytics and judge agreement resolve the active workspace and return 404 on mismatch; 5 tests in `tests/test_security_isolation.py` |
| Default education workspace + migration | ✅ | Seeded workspace, back-fill of existing suites/experiments, idempotent migration test |
| Workspace-level runtime/provider settings | 🟡 | Settings JSON is stored and editable; providers, resource gates and generation defaults remain application-global |

## Universal dataset studio

| Requirement | Status | Evidence / limitation |
|---|---|---|
| CSV/JSON/JSONL/XLSX/manual import | ✅ | `importers.py`; tests for CSV, JSON/JSONL, XLSX (optional `openpyxl`), manual JSON preview |
| Preview, field detection/mapping, schema, validation | ✅ | Preview endpoint returns rows, detected columns, rejected rows; mapping wizard in Datasets page |
| Rejected records + error report | ✅ | Counts stored in `DatasetImport`, up to 200 rows kept, `errors.csv` download. A fully rejected import now returns 400 and creates no dataset/version (`test_fully_rejected_import_creates_no_dataset_or_version`); partial imports still keep accepted rows |
| Streaming/chunking/limits | 🟡 | Hard limits (10 MB file, 50 k rows, 100 k chars/cell) bound memory; XLSX workbooks declaring > 200 MB expansion are refused (`test_import_limits.py`); parsing is bounded but not a streaming ingest pipeline |
| Task types | ✅ | qa, text_generation, classification, structured_output, translation, summarisation, code_generation, custom |
| Explicit field roles | ✅ | Input/reference/metadata roles with alias detection |
| Dataset CRUD / duplicate / version / safe delete | ✅ | Delete refused when referenced by an experiment; archive; frozen versions immutable; `/datasets/:id?version=…` deep link restores the selected dataset and version |
| Record and bulk edit | 🟡 | Backend record patch and bulk-update endpoint exist; the UI exposes single-record editing, not a bulk-edit grid |
| Search / filter | 🟡 | Search across record fields and split filter are in the UI; no tag filter |
| Tags | ⛔ | Not implemented |
| Stats | ✅ | Total, split counts, missing input/reference, duplicate hashes, validation errors |
| Duplicate detection | 🟡 | Content-hash duplicates detected and reported at import and in stats; no separate post-import “find/merge duplicates” action |
| Import history / provenance | ✅ | `DatasetImport` rows plus `source`/`duplicated_from` metadata |
| Export | ✅ | CSV, JSON, JSONL, XLSX with formula-injection guard |
| Reproducible splits + leakage prevention | ✅ | Seeded random, stratified by field, manual; freeze required before experiments; test covers reproducible assignment |
| Retain educational extraction tools | ✅ | Legacy Dataset Studio, document library and benchmark studio untouched |
| Unknown permissions keep blocking | ✅ | Existing permission gate unchanged |

## Evaluation engine

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Pluggable task types | ✅ | `default_evaluation` per task; prompt/system instruction per task |
| Exact / normalised / contains / numeric tolerance | ✅ | Deterministic evaluator tests plus a 32-case reliability suite; normalised matching ignores case, punctuation and whitespace but explicitly rejects paraphrase, extra words and negation |
| Math | 🟡 | Numeric tolerance covers numeric answers; there is no symbolic math equivalence engine |
| JSON-schema validation | ✅ | Subset validator (type, required, properties, items, enum); not a full JSON Schema implementation |
| Classification accuracy/precision/recall/F1/confusion matrix | ✅ | `classification_metrics`; UI and Markdown report; labelled descriptive |
| Programmatic tests | ⛔ | `code_tests` explicitly returns `skipped`; no untrusted code is executed on the host |
| Model-based evaluator records identity/version/prompt/rubric/score/explanation/confidence | ✅ | Judge snapshot stored in `raw` and rendered in inspection |
| No self-verification by generator | ✅ | Judge model is rejected as judge for its own responses; test |
| Human evaluation, blind mode, multiple reviewers, history | ✅ | `GenericEvaluation(role=human)` history, review status, audited reveal. Dataset experiments support an atomic mark + review status transaction (`test_review_with_mark_is_atomic_and_keeps_automatic_evidence`). Phase 5 verified mechanics with an **internal reviewer simulation only**; Phase 6 prepared but did not execute external validation |
| Versioned custom rubrics | 🟡 | Rubric text and judge prompt version are recorded per evaluation; there is no separate rubric library/version UI |
| Missing references / invalid / partial / uncertain / failed evaluations and retries | ✅ | `skipped`/`evaluation_failure`/`pending_review`, no zero conversion; rejudge |
| Report scored/unscored/skipped/failed separately | ✅ | Summary, UI columns, reports. Summary exposes `n_response_rows`, `n_question_rows`, scored/failed/unscored/reviewed counts and a `counts` object; `n_rows` remains a response-row alias |

## Multi-model comparison

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Multiple models in one experiment | ✅ | Generic experiment e2e test; per-response model attribution verified with two mock models (`test_multi_model_identity.py`) |
| Real single-model local run | ✅ | Phase 5 ran one SmolLM2 question through the normal resource gate: `real_inference: true`, 331.8 ms, correct text; the strict evaluator scored it 0 and an internal reviewer override set 1.0. This is a mechanics check, not a benchmark |
| Real local multi-model run | 🟡 | Two installed models were identified, but the run was refused by the RAM gate at test time; no gate bypassed. Mocks verify identity plumbing only |
| Providers: llama.cpp, Ollama, OpenAI-compatible, custom | ✅ | Existing provider layer; mock for tests |
| Equivalent inputs/settings | ✅ | Same prompt construction, generation defaults stored per response |
| Record provider differences / non-comparability | ✅ | Runtime, quantization, parameter count, dry-run, context; notes in summary and report |
| Dashboards overall/category/difficulty/task | ✅ | Experiment detail + Analytics page (workspace level) |
| Response inspection | ✅ | Modal with prompt, output, evaluations, raw judge payload |
| Latency/throughput/resource/failure comparison | ✅ | Median latency/TTFT, mean tok/s, peak RSS, failures/timeouts |
| Cost comparison | 🟡 | Cost is available only when a provider returns it (Anthropic); local runs have no invented cost and generic aggregates do not sum cost |
| Structured-output comparison | ✅ | JSON-schema method and classification metrics; structured-output compliance is scored per response |
| Sortable tables / real-data visualisations | 🟡 | Tables are dense and filterable; sortable client-side columns are limited, charts are counts/bars from stored data only |
| No invented metadata | ✅ | Missing metrics shown as unavailable |

## Providers

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Discovery / metadata / health / load / unload | ✅ | Existing Model Laboratory and provider registry; unchanged gates |
| Generation / errors / timeouts / cancellation | ✅ | Provider errors mapped to `runtime_failure`/`timeout`; cooperative job cancel |
| Streaming / token and latency measurement | 🟡 | Non-streaming generation with TTFT/latency/token counts recorded; no token-by-token UI stream |
| Structured output | 🟡 | JSON prompt/schema enforcement and validation; provider-level JSON mode exists for llama.cpp but is not uniformly guaranteed across all providers |
| Credentials never exposed | ✅ | Existing secret store and export redaction |
| Local-first + consent before external transmission | ✅ | Global switch plus per-run consent for external models, judges and model tests; provider/data snapshot stored in `Experiment.config`; `test_external_consent.py` (3 tests) |

## Experiments

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Full reproducibility record | ✅ | Config, dataset/version/split, models, providers, prompts, settings, evaluators, outputs, scores, reviews, timestamps, errors, hardware fields |
| Pause / cancel / resume | 🟡 | Cooperative cancel; completed responses kept; resume fills gaps. No hard freeze of an in-flight HTTP request |
| Duplicate / compare / rerun | ✅ | Duplicate creates a new experiment; completed results are not overwritten |
| Never overwrite completed results | ✅ | API refuses edits on completed experiments; rejudge appends current evaluations |
| Mark impossible exact reproducibility | ✅ | Stated in every Markdown/PDF report and the summary notes |
| Export | ✅ | 7 formats for experiments, 4 for datasets |

## Performance and hardware

| Requirement | Status | Evidence / limitation |
|---|---|---|
| TTFT, latency, tokens/s, token counts | ✅ | Stored per response where the provider reports them |
| Peak RAM, load time | ✅ | RSS sampler for llama.cpp; load time/status stored |
| VRAM / GPU / CPU utilisation | ⛔ | Not captured by this runtime; reported as unavailable, never estimated |
| Failure/timeout/cancel rates | ✅ | Outcome and status breakdowns |
| Preserve resource gates / one-model policy / safe unload / disk checks | ✅ | Unchanged; no bypass added |
| Do not download models automatically | ✅ | Downloads remain explicit user actions |

## Analytics and reporting

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Only stored measurements, with labels/units/sample sizes | ✅ | Analytics and summary use stored rows only |
| CSV/JSON/JSONL/XLSX/PDF where practical | ✅ | XLSX/PDF optional dependencies; precise error if absent |
| Full experiment/workspace/dataset/model/methodology/metrics/performance/failures/review/limitations/conclusions | ✅ | Markdown/PDF report; measured facts separated from interpretation |
| Reports page listing experiments and exports | ✅ | `Reports.tsx` |
| Workspace analytics page | ✅ | `/api/workspaces/{id}/analytics` |

## UI

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Navigation: Dashboard, Workspaces, Datasets, Models, Experiments, Comparisons, Evaluation, Human Review, Analytics, Reports, Settings | ✅ | `App.tsx` NAV groups; app-shell test asserts labels |
| Specialised Education tools remain | ✅ | Second NAV group; legacy routes unchanged |
| Loading/empty/error/confirmation states, no dead controls | 🟡 | Shared primitives used; destructive actions confirm. Not manually exercised in a browser this session (see below) |
| Browser verification | 🟡 | Phase 5 loaded the production build and verified dashboard, datasets, dry-run and real experiment detail, human review, reports and settings through accessibility snapshots, with no console errors and only local requests. The in-app browser surface had no attached viewport for pointer clicks (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`), so click-driven dialogs were not independently re-exercised; data operations used the same API. External non-developer walkthrough is still outstanding |

## Security and privacy

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Validation, file size/type limits | ✅ | Import allow-list; 10 MB file/cell bounds; XLSX expansion > 200 MB refused; text upload capped |
| Path traversal / SQLi / XSS | ✅ | ORM queries, no user paths, escaped exports/HTML |
| Credential encryption/redaction | ✅ | Existing secret store and `safe_config` |
| External consent | ✅ | Global switch plus per-run consent recorded in experiment config; model-test path included |
| Workspace isolation | ✅ | Scoped queries and direct-ID ownership checks; `test_security_isolation.py` |
| Document scan roots | ✅ | Explicit allow-list; strict resolution; symlink/junction escape refused; originals served only inside the root |
| HTTP hardening | ✅ | CSRF client header (legacy fallback fixed), Host guard, CSP, Permissions-Policy, nosniff/SAMEORIGIN/no-referrer; no CORS |
| Deletion / backup / audit | ✅ | Archive-before-delete, DB backup before migration and on demand via SQLite backup API, audit rows |
| Never execute untrusted code | ✅ | `code_tests` skipped; no sandbox claims |

## Operational reliability

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Health endpoint | ✅ | `GET /api/health` (DB probe, version, schema) |
| Startup / shutdown | ✅ | Startup migrations, template seed, job recovery, model unload on shutdown; documented in `OPERATIONAL_RECOVERY_GUIDE.md` |
| Job recovery after restart | ✅ | Resumable running jobs re-queued (max 5 attempts); others marked `interrupted`; tested |
| Detached operation | ✅ | Isolated backend on port 8799 survived launcher shell exit; health verified; only its PID stopped |
| Backup / restore | ✅ | SQLite backup API (`POST /api/system/backup`), pre-migration copy, documented restore steps; integrity checked |
| Logs / diagnostics | ✅ | `data/logs/app.log` JSON lines, 5 MB × 3 rotation; job history API |
| Physical reboot | 🟡 | Not performed (would interrupt operator work); controlled restart/recovery exercised instead |

## Documents and OCR

| Requirement | Status | Evidence / limitation |
|---|---|---|
| Scanned-document honesty | ✅ | Pages without a text layer are marked `needs_ocr`/`partial`, never presented as complete |
| OCR availability | 🟡 | `pytesseract` installed but Tesseract binary absent on this machine; no install/download performed. Alternatives documented in `FILE_ACCESS_SECURITY_REPORT.md` |

## Education workspace backward compatibility

| Requirement | Status | Evidence |
|---|---|---|
| ZIMSEC workflows and rules | ✅ | Legacy routes, pages, graders and judge untouched |
| Qwen smoke dataset/history | ✅ | Migration rehearsal preserved all rows and IDs |
| Failed generation never shown as success | ✅ | Legacy status/error handling unchanged; generic dry runs marked |
| Historical results immutable | ✅ | Completed experiments read-only; no overwrite path added |

## Phase 5 controlled-pilot verification (2026-12-12)

| Area | Status | Evidence / limitation |
|---|---|---|
| Workspace → dataset → freeze → experiment → results → review → export → reopen | ✅ | Live API workflow with two synthetic workspaces, four frozen versions and four experiments; `PHASE_5_PILOT_REPORT.md` |
| Seven experiment export formats | ✅ | CSV 7,222 B; JSON 33,083 B; JSONL 15,867 B; MD 16,825 B; HTML 17,515 B; XLSX 10,801 B; PDF 3,721 B; JSON matched 20 stored responses |
| Failure recording | ✅ | Unreachable local provider produced `runtime_failure: 1`, `n_scored: 0`, no zero conversion |
| Blind mode / audited reveal | ✅ | Hidden `Candidate-1`; revealed `Phase 3 Dry Run` |
| Human review mechanics | ✅ | Automatic 0 → human 1.0; original retained; summary 100%; internal simulation, not external validation |
| Workspace isolation | ✅ | Cross-workspace experiment/dataset/export/start 404; list excluded |
| Live security | ✅ | 18/18 checks; CSP, CSRF, Host guard, roots, consent, DB integrity |
| Backup / restore | ✅ | Pre/post backups integrity ok; isolated port-8799 restore passed |
| Automated regression | ✅ | Backend 193 passed / 1 skipped; frontend 8 passed; build clean |
| Fully rejected import | 🟡 | Returns 200 with `imported:0`, creates an empty dataset (PX5-01); delete and inspect errors |
| Strict normalized match | 🟡 | Semantically correct sentence can score 0 (PX5-02); use appropriate evaluator/human review |
| Summary row unit | 🟡 | `n_rows` counts responses (20), comparison counts questions (10) (PX5-03) |
| Human review workflow | 🟡 | Human mark and review status are separate saves; save both (PX5-04) |
| External independent human validation | ⛔ | Not performed; required before expanded validation |
| Real multi-model comparison | ⛔ | RAM gate; single real model only, no bypass |
| OCR / physical reboot / ADB | ⛔ | Not verified in Phase 5 |
