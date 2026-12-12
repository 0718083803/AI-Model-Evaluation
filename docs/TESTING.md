# Testing

Full historical results and coverage detail: [TESTING_REPORT.md](TESTING_REPORT.md).
Download-specific evidence: [MODEL_DOWNLOAD_RELIABILITY_REPORT.md](MODEL_DOWNLOAD_RELIABILITY_REPORT.md).
Phase 2 real-run evidence: [PHASE_2_ACCEPTANCE_REPORT.md](PHASE_2_ACCEPTANCE_REPORT.md).

## Run everything

```bat
run_tests.bat
```

or manually, from the project root:

```bat
cd backend
.venv\Scripts\python.exe -m pytest tests -q

cd ..\frontend
npm test -- --run
npx tsc -b
npm run build
```

The backend suite is offline: download tests use a deterministic local HTTP server and simulated
Windows/sqlite failures; acceptance tests use scripted providers. No internet, real Hugging Face
API, paid service or model load is required for the automated suite.

## Current results (Windows 11, 2026-12-11)

| Suite | Result |
|---|---|
| Backend `pytest tests` | **132 passed, 1 skipped** (Phase 3 release run; baseline before the platform work: 120 passed, 1 skipped) |
| `tests/test_platform.py` (new) | **10 passed** |
| `tests/test_downloads.py` | **31 passed** |
| `tests/test_acceptance.py` (Phase 2) | **11 passed** |
| Frontend `npm test -- --run` | **8 passed** |
| `tsc -b` | clean |
| `npm run build` | 396.2 kB JS, 8.4 kB CSS (`index-B6xKhggh.js`) |

The single skip is the pre-existing real-document extraction test, because the private
source documents are not in the repository.

Real model acceptance (not part of the offline suite): Qwen2.5-0.5B Q4_K_M, 10 questions, 10/10
genuine `llamacpp_server` responses, 91.5/200, survived an app restart with no duplicates. See
`PHASE_2_ACCEPTANCE_REPORT.md` and `../reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md`.

## What the download suite covers

Normal download; resume after a dropped connection; server ignoring `Range`; `416` with a
complete/invalid partial; wrong expected size; checksum mismatch (quarantine); no checksum
(`size_only`); persistent network failure keeps the partial; expired signed URL refreshed after
`403`; persistent `403`; `404`; `429` + `Retry-After`; `5xx` retry/success/failure; insufficient
disk space; Windows file-lock retry and persistent lock; database failure then startup recovery;
restart requeue/interrupt; restart after move before metadata; complete `.part` without network;
duplicate refusal (API + in-process lock); runtime discovery; `206` without `Content-Range`;
wrong resume offset; invalid GGUF; HF `lfs.sha256` rules; cross-host redirect auth stripping;
diagnostics URL redaction.

## What the acceptance suite covers

Deterministic smoke-marker scoring and its four dimensions (including the two-sentence rule and
numeric parsing); rejection of models with no file, an unsupported format or a file missing from
disk; genuine-vs-mock `real_inference` evidence; timeout, unavailable-runtime and malformed-answer
recording without false success; persistence across two app instances; interrupted job recovery
(including experiment status); resume filling only missing responses without duplicates; human
review kept separate from scores (filter, invalid status, no new evaluation result); report
content; and progress totals.

## What the platform suite covers

Workspace isolation, lifecycle safeguards (default workspace protected, non-empty delete
refused, duplicate provenance, archive); CSV import preview, mapping, rejected rows,
content-hash duplicates, freeze/immutability and dataset CSV/JSON export; JSON/JSONL/XLSX
previews (XLSX skipped only if `openpyxl` is absent); seeded random, stratified and manual
splits; deterministic evaluators including exact/normalised/numeric/JSON-schema/
classification/token-F1 and explicit missing-reference and code-test skips; exclusion of
unscored outcomes from score denominators; a mock end-to-end generic experiment (responses,
`real_inference=false`, blind reveal, completed-result immutability, duplicate, human
review/mark, comparison, all 7 export formats); judge self-verification refusal; workspace
analytics/overview; idempotent migration with exactly one default education workspace;
legacy database-filename adoption (copy, original retained); and migration 5 neutralization
of legacy workspace, template and mode branding.

## Not covered automatically

A fresh internet download; the app-managed llama-server **Load** button (the Phase 2 smoke run used
the experiment provider path, not that button); OCR on a scanned page (OCR is unavailable in this
environment); real external judge quality; a real multi-model run on locally installed models
(the resource gate blocks a second resident model on 7.4 GB RAM); phone/ADB testing; and a Windows
reboot. The real smoke run was executed once through the app API against an isolated data directory;
it is documented, not replayed by the offline test suite.

Phase 3 added browser acceptance over headless Chrome (CDP): workspace creation/editing, dataset
import and validation, experiment creation, response inspection, human review, exports, reopening
after restart, the educational workspace regression, and the migrated live database were all
exercised through the real UI. Evidence is in `data/phase3-evidence/`. The former in-app-browser
blocker is resolved for testing by using Chrome CDP; details and remaining gaps are in
`docs/RELEASE_READINESS_REPORT.md`.

## Free-model dataset generation (real local inference)

```bat
backend\.venv\Scripts\python.exe scripts\real_inference_check.py --use-running-server http://127.0.0.1:<port>
```

Omit `--use-running-server` to let the script start Qwen itself, which happens only if the resource gate allows it. With the flag, it reuses the app's already-running llama-server, but only if that server is serving the same verified model file. Results: `docs/real_inference_results.json`.

2026-12-11 09:46, Qwen2.5-0.5B-Instruct Q4_K_M: **runtime and pipeline passed** (prompt, JSON mode, cancellation, textbook batch, exam-answer batch; 25–40 tok/s; server RSS ≤515 MB). **Content quality failed**: 0 accepted textbook questions and 0/4 validation-clean exam answers. Details are in FREE_MODEL_INTEGRATION_REPORT.md. Mock suite at that time: 114 passed, 1 skipped.
