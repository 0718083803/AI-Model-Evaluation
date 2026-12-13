# Release Readiness Report (updated after Phase 6)

Date: 2026-12-12 (Phase 6 external pilot preparation)
Platform: Eval Lab (local desktop installation, Windows 11, 7,400 MB RAM)
Release decision: **READY FOR SUPERVISED EXTERNAL PILOT** — external validation **not yet completed**

> **Phase 6 update.** The six Phase 5 issues were fixed and regression-tested: all-rejected imports
> create nothing; `normalized_match` ignores case, punctuation and whitespace while still rejecting
> paraphrase; summaries distinguish response rows from question rows; dataset experiments support an
> atomic human mark + review status; dataset detail has a URL deep link; and the workflows are
> labelled **Dataset experiments** and **Benchmark evaluation**. Verification: **193 backend passed
> / 1 skipped**, **32 evaluator reliability cases**, **8 frontend passed**, clean type-check and
> build, live navigation/deep-link smoke check, verified pre/post backups and an isolated restore.
> Two additive frozen pilot datasets are prepared. **No external participant was recruited,
> consented or observed**, so external validation and evaluator-human agreement remain outstanding.
> Evidence: `PHASE_6_FINAL_REPORT.md`, `PHASE_6_ISSUE_REMEDIATION.md`,
> `PHASE_6_EVALUATOR_RELIABILITY.md`, `PHASE_6_RELEASE_DECISION.md`. Phase 5 evidence remains
> historical evidence for the earlier internal pilot.

The application was stabilised, migrated in place without data loss, exercised through the real
browser, and tested from the command line. Phase 4 fixed ten security/reliability findings (workspace
IDOR, external consent, scan roots, CSP, import limits, health) with regression tests; details are in
`docs/PHASE_4_HARDENING_REPORT.md` and its companion reports. Remaining gaps are environmental or
explicitly scoped limitations; no critical workflow failed and no validation, permission or resource
gate was weakened.

## 1. Final verification counts

| Check | Result |
|---|---|
| Backend `pytest tests -q` | **193 passed, 1 skipped** (skip = private real-document test) |
| Evaluator reliability suite | **32 passed** (`tests/test_evaluator_reliability.py`) |
| Frontend `npm test -- --run` | **8 passed** |
| TypeScript `tsc -b` | clean |
| Production build | success, `assets/index-BOQw4zUv.js` 404.97 kB (113.68 kB gzip), CSS 8.41 kB |
| Served bundle | production build loaded in the browser under the CSP |
| API health | `GET /api/health` → `{"ok":true,"version":"0.1.0","schema_version":5}` |
| Live DB integrity | `integrity_check = ok`, `foreign_key_check = 0` rows |
| Phase 6 pre-backup | 11,362,304 bytes; SHA-256 `3e568523…c8b29`; integrity ok; 0 FK violations |
| Phase 6 post-preparation backup | 11,374,592 bytes; SHA-256 `4404b91a…23f6`; integrity ok; 0 FK violations |
| Isolated restore | health ok, schema 5, counts matched |
| Legacy DB integrity | `integrity_check = ok`, schema 4, untouched |
| Backend memory | ~80–110 MB RSS after clean restarts |
| Git | Phase 4 baseline committed as `ff61ec2` on `claude-generation`. Phase 5 and Phase 6 documentation/evidence remain **uncommitted and unpushed** |

## 2. Migration and preservation outcome

- Pre-change backup:
  `data/backups/phase3/eval_lab-live-schema5-20261211-174951.sqlite3`, 11,198,464 bytes,
  SHA-256 `6967ee…1230`, integrity ok, 0 foreign-key violations.
- Pre-restart backup:
  `data/backups/phase3/eval_lab-live-pre-fix-restart-20261211-204755.sqlite3`, 11,255,808 bytes,
  integrity ok, schema 5, 0 foreign-key violations.
- Phase 4 pre-change backup:
  `data/backups/phase4/eval_lab-live-before-phase4-completion-20261212-081633.sqlite3`, 11,255,808
  bytes, SHA-256 `0cb4b552…6176`, integrity ok, 0 foreign-key violations, schema 5. No Phase 4
  change altered existing rows; no migration was run against the live database in this phase.
- The live database was adopted by copy from `nexora_eval.sqlite3` at 16:31 local time. The legacy
  file remains present, readable and unmodified at schema 4; the live `eval_lab.sqlite3` is at
  schema 5. No migration was re-run against the live database.
- Counts after migration and after the final restart are identical:
  documents 32 (30 pending, 2 approved), questions 1,215 (10 approved), benchmark suites 4
  (4 published versions), models 3 registered / 2 installed / 2 verified, 5 completed experiments,
  0 running experiments, 0 active jobs.
- The educational workspace, its documents, questions, published benchmarks and experiment
  history remained accessible. No historical record was edited.

## 3. Browser acceptance results

Browser automation used headless Chrome over CDP (port 9223) against the live installation and
against an isolated instance for fault injection. Evidence images and scripts are in
`data/phase3-evidence/`.

Verified through the UI:

- workspace creation, editing and selection; navigation and workspace selector reload;
- dataset import, field mapping, validation error report, freeze, split display;
- experiment creation, run settings, dry-run labelling, response inspection, human review,
  reopen after restart;
- CSV, JSON, JSONL, Markdown, HTML, XLSX and PDF exports (PDF verified on the live `.venv`);
- educational workspace pages: Document Library, classification/history/permissions,
  Dataset Studio approved-question detail and rubric, Benchmark Studio publish/freeze and
  formal-only rule, Results and Experiment History;
- neutral title `Eval Lab`, new bundle, loopback indicator and grouped navigation.

Multi-model acceptance: only mock and resource-blocked local models were available. Two distinct
provider-backed models were exercised in the isolated instance with equivalent settings (one
successful, one failure path), but a **real multi-model comparison on installed local models is
unverified** and is listed as a limitation.

## 4. Defects found and fixed

| Defect | Impact | Fix |
|---|---|---|
| Remote (`openai_compat`) models were rejected at experiment creation because they had no GGUF file | Real provider experiments could not start | Runtime-aware readiness check in both benchmark and dataset runners; configured remote models are accepted, and unconfigured legacy models still require a present file |
| A malformed provider response escaped as a JSON exception | Entire experiment job failed with zero responses | Parse/shape errors are converted to `ProviderError`; responses are stored as `runtime_failure` with a redacted message |
| Dataset-experiment evaluation override was ignored | Workflow ran the dataset's evaluator instead of the configured one | Experiment evaluation config is merged over the dataset schema at evaluation time |
| External AI master switch was bypassed by experiments and model test prompts | Content could be sent to an external provider while “External AI processing” was off | Central guard in `provider_for_model`; verified in isolation that no request is made and the model is marked `load_failed` with the setting message |

All four were retested after the fix. The backend suite was then re-run in full: 132 passed.

**Phase 4 (2026-12-12)** fixed ten further findings with regression tests: cross-workspace access to
experiments/responses/benchmarks (High), external-model per-run consent (High), scan-root
allow-list, symlink/junction containment, original-file serving, CSP/Permissions-Policy, CSRF header
fallback, XLSX expansion and text-upload caps, and a health endpoint. See
`docs/PHASE_4_HARDENING_REPORT.md`. The ledger moved from 132 to **156 passed, 1 skipped**.

## 5. Failure recovery and data reliability

Verified in an isolated data directory with synthetic records:

- malformed JSON/JSONL, non-object rows, empty files and missing input fields are rejected with 400
  and create no dataset;
- unavailable server, connection refusal, timeout, HTTP 500 and malformed response produce explicit
  `runtime_failure`/`timeout` responses, never silent zeros;
- failed evaluator configuration produces `evaluation_failure` with no score;
- cancelling a job is cooperative and leaves status `cancelled`, with partial progress retained;
- restart during a slow job re-queues it, completes it without duplicate responses, and the
  experiment reaches `completed`;
- an accidental recursive scan was cancelled immediately; no documents were imported and no jobs
  remained active.

## 6. Security, privacy and resource review

Passing checks:

- DNS-rebinding host guard rejects non-loopback `Host` headers with 403; CSRF guard requires the
  custom client header for state-changing API calls (legacy header still accepted); security headers
  include CSP (`self`-only scripts/connections, no objects), Permissions-Policy, `nosniff`,
  `SAMEORIGIN` and `no-referrer`.
- Static-file serving is path-traversal guarded.
- Unknown document provenance blocks textbook generation with an explicit permission error.
- Provider output never echoes API keys; only `api_key_configured` is exposed.
- Any external endpoint (model, judge or model test) requires the global switch **and** per-run
  consent; the provider/data snapshot is recorded with the experiment. External judges additionally
  require the source document's external-processing permission.
- Document scanning is restricted to explicitly permitted roots; symlinks/junctions cannot escape
  them and the original-file route verifies containment.
- Workspace isolation is enforced on direct-ID routes, including nested responses, reviews, exports
  and benchmarks; cross-workspace attempts return 404.
- Resource gate is enforced; no bypass was used. At the time of testing only ~546 MB RAM was
  available, so local model start was correctly refused.
- No unrelated processes were terminated; only the known live app process was restarted, after a
  verified backup and with no active jobs.

Documented limitations (updated after Phase 4):

- Workspace isolation is an application boundary for one operator, not an authentication boundary
  between OS users sharing the data directory.
- `allow_lan` (opt-in) broadens Host acceptance without TLS.
- Malicious files inside an explicitly permitted root remain a parser-bounded risk; decoder
  sandboxing is out of scope.
- The API key store on this test environment is in-memory unless environment secrets are used; that
  is a configuration property, not a code regression.

## 7. Compatibility lifecycle

Fifteen pre-rename references remain in source (data-directory fallback, legacy DB filename,
keyring service, secret environment prefix, CSRF header, localStorage key, migration SQL, legacy
workspace kind/mode, Android log tag). Each is required by an existing installation, an
append-only migration or an external companion package. None is user-visible branding. Full
classification: `docs/COMPATIBILITY_LIFECYCLE.md`.

## 8. Performance observations

Measured on an isolated copy unless stated:

| Operation | Result |
|---|---|
| Startup to healthy API (warm existing data) | 4.98 s |
| `GET /api/system/status` | 32.5 ms median |
| Workspaces / datasets / experiments / providers | 9.7–26.7 ms median |
| Resource snapshot (`/api/generation/resources`) | ~1.28 s (enumerates all OS processes; on-demand UI use) |
| Import 500 JSONL records | 0.29 s |
| Freeze 500-record version | 0.40 s |
| Evaluate 500 records, local fake provider | 43.0 s end to end, 0 failures (~11.6 records/s) |
| Export 500 responses | CSV 1.06 s, JSON 1.01 s, JSONL 1.95 s, Markdown 3.46 s, HTML 1.16 s, XLSX 7.32 s |
| Live small dataset export | CSV 46 ms, JSON 10 ms, JSONL 8 ms, XLSX 291 ms, PDF 169 ms |
| Backend RSS | ~80 MB idle after acceptance; ~109 MB after the final detached restart |

No material performance defect was found at these sizes. The resource endpoint is the only
noticeably slow call; it is used on demand rather than on every page.

## 9. Limitations carried forward

1. Local model inference is currently blocked by the RAM safety gate (~546 MB available).
   Real multi-model comparison on installed models is therefore unverified. Identity attribution is
   verified with two mock models; no model was downloaded and no gate was bypassed.
2. OCR is unavailable (Tesseract binary absent); scanned pages are explicitly `needs_ocr`/partial.
3. Phone/ADB companion testing, a fresh internet model download and a full physical Windows reboot
   remain unverified in this phase. Restart and job recovery were verified by controlled restarts.
4. Workspace isolation is a data boundary for a single operator, not an OS-user authentication
   boundary; `allow_lan` remains opt-in and has no TLS.
5. A malicious file inside an explicitly permitted root is bounded by parser limits but not sandboxed.
6. External consent is an operator confirmation stored with the run; it is not a signed audit of a
   person, and provider edits after creation are re-evaluated at start.

Phase 4 resolved the earlier limitations: external-model per-run consent is now implemented,
direct experiment/response/benchmark IDs are workspace-scoped, and scan roots are an explicit
allow-list.

## 10. Phase 4 release decision (historical)

**READY FOR CONTROLLED PILOT** for the Phase 4 scope. The Phase 6 decision at the top supersedes
this line: **READY FOR SUPERVISED EXTERNAL PILOT**, with external human validation still
**not yet completed** and no participant observed.

The database was preserved and migrated correctly, the live application runs the current code and
bundle, the general and educational workflows were exercised in a real browser, exports and restart
persistence work, failure paths are honest, and the automated suites pass (Phase 6: 193 backend,
32 evaluator reliability, 8 frontend). Phase 6 fixed the six Phase 5 issues and prepared the pilot
protocols and data; Phase 4 closed the workspace-IDOR, external-consent, scan-root, CSP and
import-limit findings with regression tests and added health/recovery documentation. The remaining
gaps are environmental (no OCR, insufficient free RAM for a real multi-model run, no physical reboot
test) or explicitly documented scoping decisions. No commit or push was performed; all work remains
in the working tree for review.
