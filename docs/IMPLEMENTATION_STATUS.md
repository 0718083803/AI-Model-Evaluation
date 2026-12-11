# Implementation status

Last updated: 2026-12-11 (Windows 11 verification, model-download reliability and Phase 2 smoke-test acceptance).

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
| Device Testing | 🟡 implemented; needs a phone and Nexora benchmark mode |
| Frontend build | ✅ 317.35 kB JS, 7.86 kB CSS |

## Verification snapshot

- Backend: **113 passed, 1 skipped** (`pytest backend/tests`, 68 s on the last run), including 31
  deterministic download tests and 11 new Phase 2 acceptance tests.
- Frontend: **8 passed**, `tsc -b` clean, production build succeeds (317.35 kB JS / 7.86 kB CSS).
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

## Outstanding work

- **Restart the running production app instance** so it loads the Phase 2 backend, then repeat the
  ten-question smoke experiment through the Evaluation Centre and click through the new split
  preview, review-status controls and acceptance columns in a browser. The production database
  already has the published smoke suite.
- Record human review judgements for the ten smoke responses (all are honestly `pending`).
  Re-run the same experiment with unchanged settings before comparing models; one repeat of ten
  questions is not a stable estimate.
- Fresh internet download through the new path (by instruction, only the existing Qwen file was used).
- Exercise the Model Laboratory **Load / test prompt** button end-to-end (the real run went through
  the experiment provider path, not that button; the direct runtime check earlier used a private port).
- Downloads-tab pointer interactions in the in-app Browser (panel viewport was unavailable).
- Real external judge calibration; real multi-model benchmark with llama-server.
- Split-GGUF merging; phone/ADB verification; performance at very large library sizes.
- `start.bat` and a full Windows reboot recovery test.
