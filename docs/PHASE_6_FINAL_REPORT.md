# Phase 6 Final Report

Date: 2026-12-12
Phase: external pilot preparation and targeted remediation
Baseline commit: `ff61ec2df192595459328904738d1f088c4359ff`
Working branch: `claude-generation`

## 1. Executive summary

Phase 6 prepared everything needed for a small supervised external pilot and fixed the six issues
carried forward from Phase 5. The external pilot itself was **not executed** because no real
participants and no guardian/school approvals were available to the operator. No participation was
simulated and no feedback was manufactured.

The application now:

- rejects an import that accepts zero rows instead of creating an empty dataset;
- normalises case, punctuation and whitespace in `normalized_match` while still rejecting
  paraphrases and extra words;
- reports response rows and question rows explicitly;
- can save a human mark and review status atomically;
- supports `/datasets/:id?version=…` deep links;
- labels the two workflows **Dataset experiments** and **Benchmark evaluation**.

Verification: **193 backend tests passed / 1 skipped**, including a new 32-case evaluator
reliability suite; **8 frontend tests passed**; TypeScript clean; production build successful; live
navigation, workspace selector and dataset deep link verified in the browser; pre- and
post-preparation backups verified; backup restored into an isolated directory and served healthily.

Decision: **READY FOR SUPERVISED EXTERNAL PILOT**. External validation remains
**NOT YET COMPLETED**. This is not a public or multi-user release.

## 2. Stage outcomes

| Stage | Outcome |
|---|---|
| A — baseline audit | Commit, working tree, database, backups, processes and test baseline recorded without resetting or cleaning existing work |
| B — issue investigation | All six Phase 5 issues reproduced and addressed |
| C — evaluator reliability | Normalisation rule documented; 32 independently authored cases added and passing |
| D — pilot protocols | General and education protocols prepared |
| E — onboarding and templates | Two participant guides, feedback template and observation template prepared |
| F — safety and protection | Consent, minors/school approval, data minimisation, loopback-only operation, stop/restore and claim limits documented |
| G — pilot execution | **Not executed** — no real participants or approvals |
| H — regression and data integrity | Full suites, build, live smoke checks, pre/post backups, isolated restore rehearsal |
| I — reports and decision | This report and the release decision |

## 3. Remediation delivered

| Issue | Result |
|---|---|
| PX5-01 fully rejected import | HTTP 400; no dataset or version created; partial imports still work |
| PX5-02 normalised matching | Punctuation/case/whitespace ignored; paraphrase, extra words and negation still fail |
| PX5-03 row-count units | `n_response_rows`, `n_question_rows`, scored/failed/unscored/reviewed counts and a `counts` object; UI labels both units |
| PX5-04 review consistency | Atomic mark + status endpoint and a combined UI action; separate actions retained with a warning |
| PX5-05 dataset deep link | `/datasets/:id?version=…` route; URL carries selection and version |
| PX5-06 overlapping labels | Sidebar, headings and tests use **Dataset experiments** and **Benchmark evaluation** |

Details, root causes and residual behaviour: [PHASE_6_ISSUE_REMEDIATION.md](PHASE_6_ISSUE_REMEDIATION.md).

## 4. Verification evidence

| Check | Result |
|---|---|
| Backend suite | 193 passed, 1 skipped (77.59 s) |
| Evaluator reliability suite | 32 passed |
| Frontend suite | 8 passed |
| TypeScript `tsc -b` | clean |
| Production build | `assets/index-BOQw4zUv.js` 404.97 kB (113.68 kB gzip), CSS 8.41 kB |
| Live health | `{"ok":true,"version":"0.1.0","schema_version":5}` |
| Nav labels and workspace selector | rendered in the in-app browser; Phase 6 workspaces selectable |
| Datasets page | loaded; frozen dataset visible |
| Dataset deep link | `/datasets/ds_d18047f4e30241d982d1?version=dsv_1c1373d5f54b458f8c57` rendered 10 records |
| Cross-workspace dataset access | HTTP 404 for the General dataset requested under the Education workspace |
| Row-count semantics | live Phase 5 experiment returned 20 response rows and 10 question rows |
| Models loaded during tests | none; no model process remained after unload |
| Pre-Phase-6 backup | 11,362,304 bytes; SHA-256 `3e568523…c8b29`; integrity ok; 0 FK violations |
| Post-preparation backup | 11,374,592 bytes; SHA-256 `4404b91a…23f6`; integrity ok; 0 FK violations |
| Isolated restore | health ok, schema 5, counts matched; isolated directory removed afterwards |

The full backend run includes the new import, atomic-review, count and evaluator tests. No
historical experiment result was edited.

## 5. Prepared Phase 6 pilot data

Both workspaces and datasets are additive. Source files and hashes are in
`data/phase6-evidence/` (git-ignored).

| Item | General pilot | Education pilot |
|---|---|---|
| Workspace | `ws_63ef844f4cc847dea424` | `ws_a8e0edc5e7a1454f8d76` |
| Dataset | `ds_d18047f4e30241d982d1` | `ds_c9f6697201b94ca0b806` |
| Frozen version | `dsv_1c1373d5f54b458f8c57` | `dsv_e2876c7cc727472fa230` |
| Records | 10 | 8 |
| Splits | train 6 / dev 2 / test 2 | train 5 / dev 1 / test 2 |
| Source | `general_pilot.csv` | `education_pilot.csv` |
| Source SHA-256 | `a9c125a315d29749b223929ebd225af7bfd2ab4a5fd6769bdeb22384461490a5` | `fa97fd80dd73b5935f30539358f704370949488fa3294c5bf5f4e2649fa0d8e4` |
| Content | Ten original/common-knowledge QA items | Eight original lower-secondary science/maths items |
| Permission position | Authored for this phase; no third-party or personal data | Authored for this phase; no textbook, past-paper or student data |

No existing dataset was modified or deleted. The live database after preparation has 6 workspaces,
8 datasets, 9 dataset versions, 55 dataset records, 9 experiments, 39 generic responses, 32 documents,
1,215 questions, 4 benchmark suites and 20 jobs.

## 6. What was not completed

- No external general participant was recruited, consented or observed.
- No education participant or guardian/school approval was obtained.
- No feedback or observation record exists.
- No external human vs evaluator agreement study was run.
- Real multi-model comparison remains RAM-gated and unverified.
- OCR, physical reboot/device recovery and ADB testing remain unverified.
- The judge was not enabled or validated against independent humans.
- No public, LAN or multi-user deployment was attempted.

These are recorded as outstanding validation work, not as successful results.

## 7. Risks and limitations

1. **Single-operator architecture.** Workspaces are not authentication. A pilot must stay loopback
   and supervised.
2. **Lexical evaluators.** Paraphrases can be under-credited; `contains` can over-credit
   contradictions. Human review is required where meaning matters.
3. **Dry-run evidence.** The prepared pilot workflow uses a labelled dry-run model. Its output is not
   model performance.
4. **Small datasets.** Ten and eight records are workflow fixtures, not representative benchmarks.
5. **No external validation.** Usability, comprehension and trust with independent users are still
   hypotheses.
6. **Environment gaps.** OCR, reboot, ADB and real multi-model comparison are outside the verified
   scope.
7. **Retention.** Participant notes must stay outside the repository and be removed on request.

## 8. Recommendation

Proceed only to a **supervised external pilot** under the prepared protocols, with external AI off,
one model at a time (or the dry-run model), verified backups, and no public exposure. Do not
describe the pilot as successful or the product as production-ready until real participants complete
the workflow and their feedback is recorded. Do not commit or push this work without explicit
authorisation.

## 9. Evidence index

- [PHASE_6_BASELINE_AUDIT.md](PHASE_6_BASELINE_AUDIT.md)
- [PHASE_6_ISSUE_REMEDIATION.md](PHASE_6_ISSUE_REMEDIATION.md)
- [PHASE_6_EVALUATOR_RELIABILITY.md](PHASE_6_EVALUATOR_RELIABILITY.md)
- [PHASE_6_GENERAL_PILOT_PROTOCOL.md](PHASE_6_GENERAL_PILOT_PROTOCOL.md)
- [PHASE_6_EDUCATION_PILOT_PROTOCOL.md](PHASE_6_EDUCATION_PILOT_PROTOCOL.md)
- [PHASE_6_PARTICIPANT_GUIDE_GENERAL.md](PHASE_6_PARTICIPANT_GUIDE_GENERAL.md)
- [PHASE_6_PARTICIPANT_GUIDE_EDUCATION.md](PHASE_6_PARTICIPANT_GUIDE_EDUCATION.md)
- [PHASE_6_FEEDBACK_TEMPLATE.md](PHASE_6_FEEDBACK_TEMPLATE.md)
- [PHASE_6_OBSERVATION_TEMPLATE.md](PHASE_6_OBSERVATION_TEMPLATE.md)
- [PHASE_6_PILOT_SAFETY_AND_PARTICIPANT_PROTECTION.md](PHASE_6_PILOT_SAFETY_AND_PARTICIPANT_PROTECTION.md)
- [PHASE_6_RELEASE_DECISION.md](PHASE_6_RELEASE_DECISION.md)
