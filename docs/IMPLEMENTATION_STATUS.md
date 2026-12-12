# Implementation status

Last updated: 2026-12-11 (Windows 11; general-purpose platform transformation added beside the education workflow).

## Current state

| Area | Status |
|---|---|
| Application shell, SQLite migrations, jobs, settings, secrets, logging | ✅ working on Windows 11 |
| Document Library (scan, extract, classify, permissions, review) | ✅ 378 questions extracted from the real Heritage compilation |
| Dataset Studio (drafting, validation, review, versions) | ✅ (generation needs a configured model) |
| Model Laboratory / Downloads | ✅ downloads, resume, checksum, installation, recovery and diagnostics verified; Qwen2.5-0.5B repaired, SHA-256 verified and loaded |
| Benchmark Studio (suites, splits, publish/freeze) | ✅ |
| Evaluation Centre (runner, graders, judge, adjudication) | ✅ **real Qwen inference through the app path verified** (10/10 questions, 0 failures, 45.75% on the fixed smoke set); AI judge still needs real calibration |
| Results, leaderboards, exports | ✅ including per-response real-inference and human-review fields; smoke Markdown report |
| Workspaces + migrations 4–5 | ✅ create/edit/duplicate/archive/delete with safeguards; seeded education workspace; migration 5 neutralized legacy branding; rehearsal on live-DB copies passed |
| Universal datasets | ✅ CSV/JSON/JSONL/XLSX/manual import, mapping, validation errors, splits, freeze, records, 4 exports; tags and a bulk-edit UI are not implemented |
| Generic evaluation engine | ✅ deterministic + judge + human review; unscored never converted to zero; code execution explicitly skipped; classification metrics |
| Generic experiments/comparison | ✅ persistent jobs, cooperative cancel/resume, immutability, duplicate/rejudge, 7 export formats, comparison dashboard, audited blind reveal |
| Platform UI | ✅ grouped navigation and new pages; `tsc` + 8 tests + build clean; exercised in Chrome CDP against the live app (workspaces, datasets, experiments, review, exports, restart persistence) |
| Device Testing | 🟡 implemented; needs a phone and companion app benchmark mode |
| Frontend build | ✅ 396.2 kB JS, 8.4 kB CSS (`index-B6xKhggh.js`) |

## Verification snapshot

- Backend: **132 passed, 1 skipped** (`pytest backend/tests`), including the new platform
  suite and legacy-database/migration-5 compatibility tests; baseline before the platform work
  was 120 passed, 1 skipped. The skip is the pre-existing real-document test (private
  documents absent).
- Frontend: **8 passed**, `tsc -b` clean, production build succeeds (396.2 kB JS / 8.4 kB CSS).
- Migration rehearsal on copies of the live DB: schema 3 → 5 and schema 4 → 5, 37 tables,
  existing tables unchanged except `schema_version` and branding-only values, one default
  education workspace, all suites/experiments back-filled, 0 foreign-key violations. The live
  DB was not touched by tests; the pre-rename database filename is adopted by copy.
- Real model: Qwen2.5-0.5B-Instruct Q4_K_M — 491,400,032 bytes, SHA-256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`, `installation_state=installed`,
  `integrity=sha256_verified`; loaded by the bundled `llama-server` and answered a prompt
  (15.18 tok/s, 2 threads, ctx 512).
- Phase 2 smoke test: experiment `exp_c475ea8ca71443389479` — **10/10 real responses**, provider
  `llamacpp_server`, real_inference=true, context 2048, temperature 0.2, max_tokens 256, seed 42,
  one repeat; **91.5/200 = 45.75%**; mean 3.7 s latency, 24.1 tok/s, 43 s wall time; survived an
  app restart with no duplicates. See `PHASE_2_ACCEPTANCE_REPORT.md` and
  `../reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md`.
- The smoke run used an **isolated data directory** (`.phase2-acceptance/data`, port 8877) because
  the already-running app instance runs pre-change code and could not be disturbed. The production
  database already contains the same published smoke benchmark; the production app needs a restart
  before the new endpoints/UI are live there.

## Recent work (Phase 2 acceptance)

Additive migration 3 (per-response timestamps, provider, context, generation settings,
`real_inference`, human review status/comment/reviewed_at), a reproducible ten-question dataset
created by `scripts/create_smoke_dataset.py`, a four-dimension deterministic marker
(`evaluation/smoke_marker.py`, 0–5 each, 20 per question), review-status API/UI, per-response
evidence in Results/exports, a Markdown report builder (`reports/markdown.py`,
`scripts/generate_smoke_report.py`), split preview and question-count gating in the Evaluation
Centre, and 11 acceptance tests. The app's resource gate refused the first load at ~763 MB free RAM
and allowed it later at ~1.47 GB; it was never bypassed.

## Recent work (download reliability)

See `MODEL_DOWNLOAD_FAILURE_AUDIT.md` (pre-fix diagnosis) and
`MODEL_DOWNLOAD_RELIABILITY_REPORT.md` (fixes, evidence, limitations). In short: validated
`Content-Range`/resume offsets, safe restarts, correct 416/429/5xx/403 handling, trusted-only
SHA-256 (`lfs.sha256`, never ETag/oid), pre-install GGUF check, Windows-safe atomic rename with
retries, registry-failure recovery via startup reconciliation, structured/redacted diagnostics,
repair action, and separate download/integrity/installation/runtime states in the UI.

## Recent work (general platform transformation)

Additive migration 4 adds workspaces, universal datasets/versions/records/imports,
generic responses/evaluations and nullable dataset/workspace columns on experiments and
suites. The backend gains workspace lifecycle and isolation, a bounded CSV/JSON/JSONL/XLSX
importer with field mapping and error reports, seeded/stratified/manual splits, a common
verdict-based evaluator set (deterministic, JSON schema, classification, lexical overlap,
judge, human), generic experiment jobs with cancel/resume/duplicate/rejudge, honest
aggregation (unscored excluded, coverage always shown), 7 experiment / 4 dataset export
formats, and Markdown/PDF reports. The frontend gains grouped navigation, a workspace
selector and Workspaces, Datasets, Experiments, Experiment Detail, Comparisons, Human
Review, Analytics and Reports pages. Specialised education routes and pages are unchanged. Full
evidence: `PLATFORM_TRANSFORMATION_REPORT.md`, `PLATFORM_ARCHITECTURE.md`,
`PLATFORM_FEATURE_MATRIX.md`, `PLATFORM_USER_GUIDE.md` and `PLATFORM_TRANSFORMATION_AUDIT.md`.

## Phase 3 stabilisation and release readiness (2026-12-11)

Full evidence: `docs/RELEASE_READINESS_REPORT.md`, `docs/PHASE_3_INITIAL_AUDIT.md`,
`docs/LIVE_MIGRATION_REPORT.md`, `docs/EDUCATIONAL_WORKSPACE_REGRESSION_REPORT.md`,
`docs/COMPATIBILITY_LIFECYCLE.md`.

- Live database backed up before any change (integrity ok, 0 FK violations), then adopted by copy;
  the legacy `nexora_eval.sqlite3` remains untouched and readable at schema 4. The migrated
  `eval_lab.sqlite3` is at schema 5 with all counts and relationships preserved.
- The live backend was restarted and now serves the current code and bundle `index-B6xKhggh.js`.
- Real browser acceptance completed over Chrome CDP: workspace create/edit, dataset
  import/preview/validation/freeze, experiment creation and result inspection, human review,
  CSV/JSON/JSONL/MD/HTML/XLSX/PDF exports, reopening, and restart persistence.
- Defects fixed: remote models were wrongly rejected for missing GGUF files; malformed provider
  responses aborted whole jobs; dataset-experiment evaluation overrides were ignored; external
  providers could be used while the global External AI switch was off.
- Backend suite **132 passed, 1 skipped**; frontend **8 passed**; TypeScript and production build
  clean. Live PDF export verified with `backend/.venv` (`reportlab` 5.1.3).

## Outstanding work / documented limitations

- Real local-model generation is currently blocked on this machine by the resource gate
  (~546 MB available RAM vs the required margin); no bypass was attempted and no model was
  downloaded. Historical Phase 2 Qwen inference remains verified.
- Real multi-model comparison with two installed models is unverified for the same reason.
- OCR is unavailable (`pytesseract` not installed); scanned pages remain explicitly partial.
- External-model runs require the global External AI switch but not the judge-style per-run
  consent checkbox; the backend now enforces the global switch on every provider path.
- Direct experiment lookup by ID is global (single-user local app) rather than workspace-scoped.
- Document scanning accepts any existing absolute directory; the user-initiated scan can walk
  large trees, so choose roots deliberately.
- Record human review judgements for the ten smoke responses (all honestly `pending`). Re-run the
  same experiment with unchanged settings before comparing models.
- Fresh internet download through the new path; real external judge calibration; Model Laboratory
  **Load / test prompt** end-to-end button; Downloads-tab pointer interactions; phone/ADB;
  Split-GGUF merging; a full Windows reboot recovery test.
- `start.bat` was used to define the environment; this session restarted the backend directly for
  controlled acceptance and left it running on 127.0.0.1:8765.
