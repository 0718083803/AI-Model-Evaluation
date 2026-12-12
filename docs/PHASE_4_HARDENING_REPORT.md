# Phase 4 Hardening Report — Security and Operational Reliability

Date: 2026-12-12
Phase: 4 (targeted hardening, not an architectural rewrite)

## 1. Outcome

All ten findings from the Phase 4 audit are fixed with regression tests. The full backend suite
passes (**156 passed, 1 skipped**), the frontend suite passes (**8**), and the production build is
clean. Production data was preserved: the only production write was a verified consistent backup.
No commit or push was made.

**Classification: READY FOR CONTROLLED PILOT**, with the environmental limitations in §7.

## 2. Findings, severity, fix, evidence

| # | Severity | Finding | Fix | Evidence |
|---|---|---|---|---|
| 1 | High | Experiment detail/start/cancel/responses/review/human-mark/rejudge/duplicate/compare/export and leaderboards/judge-agreement accepted any exact ID across workspaces. | All routes resolve the active workspace, map legacy NULL owners to the default education workspace, and return 404 without disclosing existence on mismatch. | `test_security_isolation.py` — `test_experiment_reads_require_owning_workspace`, `test_experiment_mutations_require_owning_workspace`, `test_response_records_require_owning_workspace` |
| 2 | High | Benchmark suites/versions could be read, edited, published or borrowed into an experiment across workspaces; suite creation was unowned. | `workspace_id` on suites; ownership checked on every version/question/split/publish/retire route; cross-workspace version rejected at experiment creation. | `test_security_isolation.py` — `test_benchmark_suite_and_version_require_owning_workspace`, `test_benchmark_experiment_cannot_borrow_another_workspaces_version` |
| 3 | High | External models and `/api/models/{id}/test` could send data externally with only the global switch; consent was judge-only and not recorded per run. | Provider-level external detection; per-run consent required when the switch is on and any external endpoint is involved; snapshot of providers/data stored in `Experiment.config`; enforced at creation, start and job execution; model test requires `external_consent`; models expose `is_external`/provider/URL. | `test_external_consent.py` (3 tests: dataset, model test, benchmark) |
| 4 | Medium | Scanning accepted any existing absolute directory and auto-added it to permitted roots. | Scan requires an explicitly permitted root; roots managed via `/api/documents/roots` and Settings; invalid/inaccessible entries rejected safely. | `test_filesystem_security.py` — `test_scan_requires_an_explicitly_permitted_root`, `test_settings_reject_invalid_document_roots`, `test_removing_a_root_keeps_catalogued_documents` |
| 5 | Medium | Symlink/junction inside a root could traverse outside it; symlinked files could be catalogued. | Strict resolution; link directories not traversed; resolved paths outside the root skipped; application folder refused. | `test_filesystem_security.py` — `test_scan_does_not_catalogue_links_that_leave_the_root` |
| 6 | Medium | Original-file route trusted the DB path. | Strict resolution and 404 unless inside the document's `library_root`. | `test_document_file_serving_refuses_paths_outside_the_scanned_folder` |
| 7 | Medium | No CSP/Permissions-Policy. | Added CSP (self-only scripts/connect, no objects) and Permissions-Policy, keeping nosniff/SAMEORIGIN/no-referrer. | `test_http_security.py` |
| 8 | Low | Empty `X-Eval-Client` blocked the legacy header fallback. | Falsy values fall through to `X-Nexora-Client`. | `test_http_security.py` |
| 9 | Low | XLSX zip-bomb expansion; text import lacked a pre-encode cap. | Refuse declared expansion > 200 MB; cap `content_text` at 10 MB. | `test_import_limits.py` (3 tests: oversized expansion, invalid archive, text cap) |
| 10 | Low | No health endpoint for startup checks. | `GET /api/health` with DB probe, version, schema version. | `test_operational_reliability.py` |

Also in scope and unchanged: DNS-rebinding Host guard, CSRF requirement (no CORS), credential
redaction, resource gate, one-resident-model policy, document-permission gates, and the external
judge's `external_processing_permitted` requirement.

## 3. Workspace isolation

Ownership model and route coverage are documented in `docs/WORKSPACE_ISOLATION_REPORT.md`. In
short: every workspace-owned row carries `workspace_id` (NULL maps to the default education
workspace); every ID route resolves and verifies the owner; mismatches and unknown workspaces
return 404 without existence disclosure. Nested resources (responses, reviews, exports, judge
agreement, analytics) follow the parent's owner. Five regression tests cover reads, mutations,
responses, benchmarks and cross-workspace borrow attempts.

## 4. File access

Document roots, resolution, links, serving and import limits are documented in
`docs/FILE_ACCESS_SECURITY_REPORT.md`, with six filesystem tests plus the three import-limit tests.

## 5. External AI consent

Design, snapshot contents, UI and tests are documented in `docs/EXTERNAL_AI_CONSENT_REPORT.md`.
The global switch remains authoritative: off means nothing leaves the machine and existing
workflows (e.g. answers pending review) are unchanged; on means each run requires explicit consent
that is stored with that experiment only and re-checked before execution.

## 6. Operational reliability

Documented in `docs/OPERATIONAL_RECOVERY_GUIDE.md`. Verified in this phase:

- new `/api/health` returns `{"ok":true,"version":"0.1.0","schema_version":5}`;
- an isolated backend started detached on port 8799 with a scratch data directory survived the
  launcher shell exit and answered health; only its own PID was then stopped;
- startup recovery re-queues resumable interrupted jobs and marks others `interrupted`;
- backup via the SQLite backup API produces a consistent file while the app runs; integrity and
  foreign-key checks pass; migration still takes a pre-migration copy.

A physical Windows reboot was not performed (it would interrupt the operator). The controlled
stop/start and job-recovery path was exercised instead, and the reboot checklist is documented.

## 7. Multi-model and OCR investigations

**Multi-model.** Two usable installed models were identified. A real comparison run was attempted
in an isolated data directory, but both models were refused by the RAM safety gate (each run needed
more memory than was free at the time; e.g. ~867 MB requested with ~345 MB available). The gate was
not bypassed and no model was downloaded. To validate identity plumbing independently of RAM, a
regression test runs two mock models and asserts that every stored response is attributed to the
correct model and that the experiment/model snapshots match. Real multi-model inference remains a
documented environmental limitation.

**OCR.** The pipeline already routes through `pytesseract`; `pytesseract` is installed but the
Tesseract binary is not on PATH here, so OCR is unavailable and scanned documents stay
`needs_ocr`/`partial` rather than being presented as complete. Lightweight alternatives and their
trade-offs are documented in the file-access report; no installation or model download was
performed.

## 8. Verification

| Check | Result |
|---|---|
| Backend `pytest tests -q` | **156 passed, 1 skipped** (private real-document fixture) |
| Frontend `npm test -- --run` | **8 passed** |
| `tsc -b && vite build` | clean; `assets/index-_on_TXao.js` 401.84 kB (112.66 kB gzip) |
| Browser (production build, isolated) | dashboard, navigation, workspace selector, Datasets empty state, Settings with permitted folders rendered under CSP; no console errors |
| Isolated detached server | survived launcher exit; `/api/health` ok on port 8799 |
| Production backup | 11,255,808 bytes, SHA-256 `0cb4b552…6176`, integrity ok, 0 FK violations, schema 5; counts documents 32, questions 1215, suites 4, models 3, experiments 5 |

## 9. Restrictions respected

- No architectural rewrite; changes are localized guards and routes.
- No unrelated feature development.
- No model downloads; no RAM/resource gate bypass.
- No destructive database operations; production DB untouched except the verified backup.
- No weakened permissions or security controls.
- No commits or pushes.
- Existing educational workflows preserved; the full pipeline regression still passes unchanged
  apart from the now-required explicit scan-root permission.

## 10. Residual limitations

1. Single-user local app: workspace isolation is an application data boundary, not an OS-user
   authentication boundary.
2. `allow_lan` (opt-in) accepts non-loopback Hosts without TLS.
3. Real local multi-model inference is blocked by available RAM; identity plumbing is verified with
   mocks.
4. OCR requires a Tesseract installation not present on this machine.
5. No physical reboot was performed; restart/recovery was verified by controlled restarts.
6. A malicious file inside an explicitly permitted root remains a parser-bounded risk; decoder
   sandboxing is out of scope.

## 11. Decision

**READY FOR CONTROLLED PILOT.** The identified cross-workspace, external-transmission, filesystem
and upload issues are fixed and covered by regression tests; operational recovery, backup and health
checks are documented and exercised; the remaining gaps are environmental and clearly labelled.
