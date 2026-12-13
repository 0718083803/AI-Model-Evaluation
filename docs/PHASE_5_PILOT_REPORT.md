# Phase 5 Controlled Pilot Report

Date: 2026-12-12
Pilot type: **internal operator simulation**
Release decision: **READY FOR LIMITED, SUPERVISED PILOT** (see `PHASE_5_RELEASE_DECISION.md`)

## 1. Executive summary

Eval Lab was exercised end to end on a live local installation with two new workspaces, four
synthetic datasets, four experiments and seven export formats. Existing data was preserved, the
application was restarted onto the hardened build with a verified backup, and the database remained
consistent. Local SmolLM2 inference produced a real response; external AI stayed disabled; the
resource, consent and workspace boundaries were not bypassed.

The workflow is technically coherent and the evidence is honest: dry runs are labelled, failures are
not converted to zeros, coverage is shown, human marks take precedence while automatic scores remain,
and exports match stored responses. No P0 or P1 defect was found.

The pilot was **not** an external human pilot. The "reviewer" was an internal operator simulation,
only one real model was run, OCR is unavailable, and no physical reboot or ADB test occurred. Those
limits determine the release decision.

## 2. What was inspected and executed

- The running installation was verified as current code and current production bundle, not just a
  source tree.
- A pre-change backup and a post-pilot backup were integrity-checked.
- The backend was restarted using only the known application processes.
- Two workspaces were created; existing workspaces and the 32 documents were left untouched.
- Four synthetic datasets were imported, split and frozen; one empty rejected-row dataset was
  created by a probe and removed because it had no records.
- Four experiments ran: general QA dry run (20 responses), education Biology dry run (8), provider
  failure probe (1 failure), and a one-question real SmolLM2 check (1 real response).
- The general experiment was made blind, revealed with an audited call, reviewed, exported in seven
  formats and reopened.
- Workspace isolation, CSRF, Host guard, CSP, document roots, external consent, provider failure,
  database integrity and restore were rechecked.
- Full backend and frontend regressions were re-run.

## 3. Use cases

### UC1 — General evaluator

A user imports a small QA set, freezes a version, runs a blind experiment with two repeats, inspects
the comparison, reviews an item, exports a report and reopens the experiment.

- Dataset: General Knowledge QA — Synthetic v1, v1 (10 rows) and v2 (11 rows), frozen.
- Experiment: `exp_4c716ca3f4464ccfaa0a`, 10 records × 2 repeats = 20 responses, dry-run model.
- Result: completed, 100% coverage, score 0.0, all 20 outcomes `incorrect`, explicitly labelled dry
  run. Blind label `Candidate-1`; audited reveal showed `Phase 3 Dry Run`.
- Human review: one response accepted and marked 1.0; 19 general dry-run items remain pending.
- Exports: all seven formats; JSON matched the 20 stored responses.

### UC2 — Education coordinator

A user keeps curriculum-style work in a separate education workspace, imports original Biology
questions and runs an experiment without mixing it with the seeded education records.

- Dataset: Biology QA — Original Synthetic v1, 8 rows, frozen.
- Experiment: `exp_9b22fb63e92f43c79ac4`, 8 responses, dry-run.
- Result: completed, 8 outcomes `incorrect`, score 0.0, dry-run labelled.
- Isolation: the dataset and experiment were not visible from the general workspace and vice versa.

### UC3 — Failure and consent path

- An unreachable local provider (`http://127.0.0.1:9/v1`) produced a `runtime_failure` response and
  `n_scored: 0`; it was not scored as zero.
- A temporary external provider was classified `is_external: true`; testing it while the master
  switch was off returned 400 and made no network call. The temporary provider/model was deleted.

### UC4 — Real local inference spot check

- Model: SmolLM2 135M Instruct Q4_K_M, already installed and verified.
- One question, one repeat, no external AI, normal resource gate.
- Response: "The capital of France is Paris." in 331.8 ms (TTFT 255.4 ms, 8 tokens,
  91.8 tokens/s), `real_inference: true`.
- Automatic `normalized_match`: incorrect, 0/1 (reference "Paris").
- Internal reviewer simulation: 1.0, review `accepted`; summary became 100% while the automatic
  evaluation remained stored. This demonstrates precedence mechanics, not external human validation.

## 4. Results summary

| Area | Result |
|---|---|
| Deployment | Current backend/bundle, health ok, schema 5 |
| Data preservation | 32 documents, 1,215 questions, 4 suites unchanged; 9 experiments / 20 jobs after pilot |
| Workspace isolation | Read/write/export/list probes returned 404 or were excluded |
| Dataset workflow | Import, mapping, rejection, splits, freeze, immutability, v2 |
| Experiment workflow | Dry-run and real; blind/reveal; comparison; inspect; reopen |
| Human review | Mechanically verified; internal simulation only |
| Exports | CSV/JSON/JSONL/MD/HTML/XLSX/PDF all returned; JSON matched stored responses |
| Failure handling | `runtime_failure` recorded, `n_scored 0`, not a zero |
| Security | 18/18 live checks; CSRF 403, Host 403, CSP present, external off |
| Database | integrity ok, 0 FK violations, schema 5; restore rehearsal on port 8799 passed |
| Automated tests | 156 backend passed / 1 skipped; 8 frontend passed; build clean |
| UI | Seven route snapshots; workspace switch reflected; no console errors; only local requests |

## 5. Metrics interpretation

The pilot score is **not a model-quality result**:

- The dry runs use a mock model and must be read as workflow evidence only.
- The real spot check is one question; 0% automatic and 100% after human override illustrate the
  evaluator/reviewer mechanics, not capability.
- `normalized_match` is strict. A semantically correct sentence can be stored as incorrect. Users
  must choose the evaluator deliberately and review open-ended answers.
- Summary `n_rows` counts response rows (20), while comparison rows count questions (10). This is
  documented as an ambiguity.

Coverage, failures, unscored items, latency and tokens/s are stored and shown; missing metrics are
reported as unavailable. No timeout or failure was converted to a zero.

## 6. Security and data integrity

- The external AI master switch was off; the model-test endpoint refused external models with 400
  and no network call.
- Workspace isolation held for experiment detail, dataset detail, exports, starts and lists.
- CSRF without `X-Eval-Client` returned 403 and created nothing; a non-loopback Host returned 403.
- CSP, Permissions-Policy, nosniff, SAMEORIGIN and no-referrer were present.
- Document-root probes rejected relative, missing and application roots; no root was widened.
- The database had `integrity_check = ok`, 0 foreign-key violations and schema 5 before and after the
  pilot. The post-pilot backup is consistent and checksummed.
- No model download, system dependency install, external API call or unknown-process termination
  occurred.

## 7. Problems found

No P0/P1. Four P2 usability/metrics issues and two P3 navigation issues are recorded:

1. fully rejected import creates an empty dataset;
2. strict normalized matching can under-credit a correct answer;
3. `n_rows` is ambiguous (responses vs questions);
4. human mark and review status are separate actions;
5. dataset detail has no deep link;
6. overlapping "Experiments"/"Evaluation" labels.

Details, evidence and proposed fixes: `PHASE_5_ISSUE_REGISTER.md`.

## 8. What is implemented, tested, verified, simulated, unverified

| Status | Items |
|---|---|
| Implemented and tested | All Phase 4 capabilities; backend 156/1 and frontend 8 suites |
| Verified in the live pilot | Workspace isolation, import/freeze/versions, dry-run workflow, blind reveal, comparison, human override mechanics, seven exports, reopen, failure recording, security headers/guards, backup/restore, one real local inference |
| Simulated | Human reviewer (internal operator simulation); external non-developer usage |
| Unverified | External independent human validation; real multi-model comparison; OCR; physical reboot; ADB/device testing; external AI transmission |
| Not changed | Existing documents, questions, benchmarks, historical experiments, code, settings, model files |

## 9. Limitations

- The pilot used tiny synthetic datasets; it says nothing about benchmark validity or model quality.
- Only one real model was run, with one question; multi-model comparison is unverified.
- Free RAM is below the estimate for two resident models; the resource gate was respected.
- The in-app browser had no pointer viewport, so click-driven dialogs were not re-exercised; API and
  rendered-state verification were used instead.
- No external participant, no usability timing, no independent satisfaction score.
- No OCR and no physical reboot/ADB test.

## 10. Recommendation

Proceed to a **limited, supervised pilot** with external participants, using authorised data, one
model at a time unless RAM allows more, explicit evaluator guidance and human review of open answers.
Do not claim pilot success, public readiness or multi-user readiness. The exact decision and exit
criteria are in `PHASE_5_RELEASE_DECISION.md`.

## 11. Evidence index

| Evidence | Location |
|---|---|
| Deployment and restore | `PHASE_5_DEPLOYMENT_VERIFICATION.md`, `restore_check.json` |
| Safety and environment | `PHASE_5_PILOT_SAFETY_PLAN.md`, `PHASE_5_PILOT_ENVIRONMENT.md` |
| Datasets and hashes | `PHASE_5_DATASET_REGISTER.md` |
| Metrics protocol | `PHASE_5_METRICS_AND_EVALUATION_PROTOCOL.md` |
| Test detail | `PHASE_5_TEST_RESULTS.md`, `pilot_results.json`, `security_checks.json` |
| Real inference | `real_inference_spot_check.json` |
| Exports | `data/phase5-evidence/exports/` |
| UI snapshots | `data/phase5-evidence/ui-ax/` |
| Issues and feedback | `PHASE_5_ISSUE_REGISTER.md`, `PHASE_5_USER_FEEDBACK.md` |
