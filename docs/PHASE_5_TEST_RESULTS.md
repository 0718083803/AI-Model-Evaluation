# Phase 5 Test Results

Date: 2026-12-12
Pilot type: internal operator simulation
Evidence root: `data/phase5-evidence/`
Overall: **14/14 planned tests executed; 0 P0; 0 P1; 0 blocked-critical; external human validation outstanding.**

## 1. Automated regression counts

| Suite | Command | Result |
|---|---|---|
| Backend | `backend\.venv\Scripts\python.exe -m pytest tests -q` | **156 passed, 1 skipped** in 69.01 s (skip = private real-document test) |
| Frontend | `npm test -- --run` | **8 passed** (1 file, 6.90 s) |
| TypeScript | `npx tsc -b` | clean |
| Production build | `npm run build` | success; `index-_on_TXao.js` 401.84 kB (112.66 kB gzip), CSS 8.41 kB (2.53 kB gzip) |

No code was changed in Phase 5, so no new regression test was added. The Phase 4 suites remain the
regression baseline. Backend and frontend counts above are the Phase 5 re-run.

## 2. Pilot workflow evidence

The main workflow was executed through the live API with workspace IDs on every scoped call:

1. create/select two pilot workspaces;
2. import a 10-row CSV with explicit field mapping, freeze v1, freeze a v2 with 11 rows;
3. import an 8-row original Biology CSV and freeze v1;
4. run a blind, two-repeat, ten-question dry-run experiment (20 responses);
5. run an 8-row dry-run education experiment;
6. reveal the blind identity in an audited call;
7. inspect summary, comparison, responses and human-review queue;
8. apply a human review and human mark;
9. export seven formats and compare the JSON export with stored responses;
10. reopen the completed experiment;
11. run workspace-isolation probes;
12. run a provider-failure probe;
13. run a one-question real SmolLM2 inference and mark it as an internal reviewer;
14. re-run security/integrity checks and a backup restore.

IDs are listed in `data/phase5-evidence/pilot_results.json`; export sizes are in that file.

## 3. Test 1–14 results

| # | Test | Result | Evidence and notes |
|---|---|---|---|
| 1 | Deployment, health, schema, headers | **PASS** | Current backend/bundle served; health ok; schema 5; CSP, Permissions-Policy, nosniff/SAMEORIGIN/no-referrer; CSRF 403; Host guard 403. `security_checks.json` |
| 2 | Workspace create/select/isolation | **PASS** | Two pilot workspaces; direct-ID reads, exports, starts and lists from the other workspace returned 404/excluded. `pilot_results.json` |
| 3 | Dataset import/mapping/limits/rejections | **PASS with observation** | 10-row and 8-row imports mapped explicitly; invalid extension/JSON/empty file rejected. A fully rejected one-row import returned 200 with `imported:0, rejected:1` and created an empty dataset → issue PX5-01. |
| 4 | Versioning/splits/freeze/immutability | **PASS** | General v1 (10 rows) and v2 (11 rows) coexist frozen; split counts recorded; frozen record edit returned 400. `pilot_results.json` |
| 5 | Model verification and real local inference | **PASS (single model)** | SmolLM2 test prompt ok; one real response recorded, `real_inference: true`, provider `llamacpp_server`, 331.8 ms latency, TTFT 255.4 ms, tokens/s 91.8. No multi-model real run. `real_inference_spot_check.json` |
| 6 | Provider/external consent | **PASS** | Temporary external provider classified `is_external: true`; model test while switch off returned 400 "External AI processing is disabled…" with no call. Temporary provider/model deleted. `pilot_results.json` |
| 7 | Evaluation configuration | **PASS with observation** | `normalized_match`, max 1.0, recorded with each response. Correct sentence "The capital of France is Paris." scored 0 versus reference "Paris" → issue PX5-02. |
| 8 | Experiment execution (dry-run + real) | **PASS** | Dry-run general: 20 responses, 10 questions, 2 repeats, score 0.0, marked dry-run. Education: 8 responses. Real spot check: 1 response. Jobs completed. |
| 9 | Blind mode and audited reveal | **PASS** | Hidden `Candidate-1`; revealed `Phase 3 Dry Run` after audited reveal. The real spot check was non-blind by design. `pilot_results.json` |
| 10 | Results inspection | **PASS** | Summary: 20 responses, 10 records, 0 real inference for the dry run; outcome/status/method/score/timing per response; coverage 100%; failures separated. UI snapshot `experiment-dryrun.txt`. |
| 11 | Comparison | **PASS (single real model)** | Comparison returned 10 question-oriented rows with one model column; failures/unscored separated. Multi-model real comparison is unverified due RAM. |
| 12 | Human review/override | **PASS (internal simulation)** | Dry-run: review accepted + human mark 1.0. Real spot check: automatic 0 → human 1.0, review `accepted`, summary 100%. Internal reviewer label stored. No external human. |
| 13 | Exports and reopen | **PASS** | Seven formats returned: CSV 7,222 B; JSON 33,083 B; JSONL 15,867 B; MD 16,825 B; HTML 17,515 B; XLSX 10,801 B; PDF 3,721 B. JSON matched 20 stored responses and score multiset. Reopened status `completed`, 20 responses. |
| 14 | Failure/recovery/integrity/security | **PASS with environment limits** | Unreachable local provider produced `runtime_failure: 1`, `n_scored: 0` (not zero); restore on 8799 passed; DB integrity ok, FKs 0, schema 5; 18/18 live security checks. Physical reboot and external human validation not performed. |

## 4. Security and data-integrity results

`data/phase5-evidence/security_checks.json` — **18 checks, 0 failed** (re-run after the real
inference):

- health ok, schema 5;
- CSP, Permissions-Policy, nosniff/SAMEORIGIN/no-referrer;
- CSRF missing header → 403, and the probe created nothing;
- non-loopback Host → 403;
- document roots reported; relative, missing and application roots rejected;
- cross-workspace benchmark version → 404;
- external AI switch off;
- database `integrity_check = ok`, 0 foreign-key violations, schema 5;
- counts readable: documents 32, questions 1,215, benchmark suites 4, experiments 9, jobs 20.

The isolated restore (`restore_check.json`) confirmed health/schema and counts on port 8799 and was
stopped without touching the live database. The post-pilot backup is 11,362,304 bytes, SHA-256
`f6055dba1e0f810cbf3b09f5df6c51f214b363aa8e038cdc7f0d4a0cf62c8b29`, integrity ok, FKs 0.

## 5. UI verification

Accessibility snapshots of seven routes were saved under `data/phase5-evidence/ui-ax/`:
dashboard, datasets, dry-run experiment, real experiment, human review, reports and settings.
The workspace selector changed to `Phase 5 General QA Pilot` and dependent pages reflected that
workspace. Browser console errors/warnings: none. Page resource hosts: only `127.0.0.1:8765`.

Limitation: the in-app browser did not expose an attached viewport for pointer clicks
(`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`). Route navigation, selection by accessibility value,
snapshots and API execution were used. Click-driven dialogs (for example the dataset detail panel)
were not independently re-exercised in Phase 5. This is a test-surface limitation, not a code
failure; the equivalent data and route behaviour were verified.

## 6. Failure-path result

The unreachable local provider experiment (`exp_77a17953169d434f87f3`) finished
`completed_with_failures` with one `runtime_failure` response and `n_scored: 0`. The response was
not converted to a zero score; the error is stored in the response and the experiment. Separately,
the real spot-check job (`job_a3c700ad21c84b94a637`) completed with 1 response and 0 runtime
failures.

## 7. Harness expectation corrections (not platform defects)

Two initial assertions in the pilot script were wrong:

1. The general experiment summary was expected to have `n_rows == 10`; it returned **20**, because
   `n_rows` counts response rows (10 questions × 2 repeats).
2. The comparison view was expected to have 20 rows; it returned **10**, because comparison is
   question-oriented with model columns.

These are documented as corrections, not defects, and motivate issue PX5-03 (label clarity).

## 8. What is verified, simulated and unverified

| Category | Status |
|---|---|
| Implemented and verified | workspace isolation; import/mapping/rejections; freeze/splits; dry-run workflow; blind reveal; comparison; human override mechanics; seven exports; reopen; failure recording; CSRF/Host/CSP; backup/restore; 156 backend + 8 frontend tests |
| Verified in a limited scope | one-question real local inference with SmolLM2; one human-review simulation; single-model comparison |
| Simulated | the "human reviewer" (internal operator simulation, not an independent person) |
| Unverified | external non-developer usability; real multi-model comparison; OCR; physical reboot; ADB/device testing; external AI transmission (intentionally disabled) |

## 9. Conclusion

All planned Phase 5 tests executed. No P0 or P1 defect was found. The four P2/P3 usability and
metrics observations are in `PHASE_5_ISSUE_REGISTER.md`; none blocks a limited supervised pilot.
External human validation and real multi-model comparison remain outstanding and are explicit
conditions of the release decision.
