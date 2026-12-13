# Phase 5 Release Decision

Date: 2026-12-12
Decision: **READY FOR LIMITED, SUPERVISED PILOT**
Not approved: public launch, multi-user deployment, or "pilot successful" claim

## 1. Decision

Eval Lab may proceed to a **limited, supervised pilot** with external participants who understand the
known limitations. It is not ready for wider release. The Phase 5 internal pilot demonstrated that
the core workflow runs honestly and safely on the current installation, but it did not provide
external human validation, real multi-model evidence, OCR/device coverage or a physical reboot test.

## 2. Evidence supporting the decision

| Criterion | Evidence | Status |
|---|---|---|
| Current build deployed and healthy | health ok, schema 5, current bundle; deployment verification | Pass |
| Core workflow end to end | workspace → dataset → freeze → experiment → results → review → export → reopen | Pass |
| Real local inference | one SmolLM2 response, `real_inference: true`, 331.8 ms | Pass, single model |
| Dry-run honesty | labelled, `Real inference: 0`, not presented as performance | Pass |
| Failure honesty | `runtime_failure`, `n_scored: 0`, no zero conversion | Pass |
| Human override mechanics | automatic 0 → human 1.0; original retained | Pass, internal simulation |
| Exports | seven formats; JSON matches 20 stored responses | Pass |
| Workspace isolation | read/write/export/list probes 404 or excluded | Pass |
| External consent | switch off; external test 400; no network call | Pass |
| Security headers/guards | 18/18 live checks; CSP/CSRF/Host/roots | Pass |
| Data integrity/preservation | integrity ok, FKs 0, counts preserved, pre/post backups | Pass |
| Automated regression | 156 backend passed/1 skipped, 8 frontend, build clean | Pass |
| External human validation | none | **Not met** |
| Real multi-model comparison | blocked by RAM; not attempted | **Not met** |
| OCR / physical reboot / ADB | unavailable or not performed | **Not met** |

## 3. Why not a stronger decision

- **"PILOT SUCCESSFUL — READY FOR EXPANDED VALIDATION" is not justified:** no external participant
  used the product. All "human" review was an internal operator simulation.
- **"READY FOR WIDER RELEASE" is not justified:** multi-model real comparison, OCR, reboot/device
  recovery and external usability are unverified; workspace isolation is an application boundary for
  one operator, not an authentication boundary between OS users.
- **"NOT READY FOR PILOT" is too strong:** the critical workflow, data preservation, security guards,
  exports, backup/restore and a real single-model inference were verified; there is no P0/P1 defect.

## 4. Conditions of the limited supervised pilot

The pilot must be run with all of the following:

1. **Supervision:** an operator is available to observe, stop and restore; participants are informed
   that this is a limited pilot, not a finished product.
2. **Authorised data only:** no uncertain-permission educational material, no student personal data,
   no confidential documents. Use the dataset register approach and record provenance.
3. **One model at a time** unless sufficient free RAM is demonstrated; never bypass the resource gate.
4. **External AI off** unless a separate consent and data-export review is completed. Any external
   call requires explicit approval.
5. **Evaluator briefing:** explain `normalized_match` strictness; use `contains`, judge or human
   review for open QA; read coverage and unscored counts.
6. **Two-step review:** save the human mark **and** the review status; confirm the pending queue
   decreases.
7. **Backups:** take a verified backup before the pilot; keep the pre/post backups; do not test
   destructive operations against the live database.
8. **Known issues disclosed:** PX5-01 to PX5-04 are explained before use.
9. **No public exposure:** loopback only (or an explicitly approved, secured network with TLS and
   authentication, which is not provided by this phase).
10. **No claim of external human validation** until independent participants complete the workflow.

## 5. Exit criteria for expanded validation

Move to "PILOT SUCCESSFUL — READY FOR EXPANDED VALIDATION" only when:

- at least two external participants (one general evaluator, one education user) complete the
  ten-step workflow without developer intervention;
- their feedback and task outcomes are recorded, including errors and time-to-complete;
- a real multi-model comparison is run with sufficient RAM, or the single-model limitation is
  formally accepted for the target use;
- OCR and physical reboot/device recovery are either verified or explicitly excluded from the
  validated scope;
- no new P0/P1 defect appears and known P2 issues are fixed or accepted with evidence;
- a new release-readiness review confirms the same security and data-integrity results on the
  participant environment.

## 6. Rollback and safety

- Pre-pilot backup: `data/backups/phase5/eval_lab-pre-phase5-20261212-201358.sqlite3`.
- Post-pilot backup: `data/backups/eval_lab-manual-20261212-183756.sqlite3` (integrity ok).
- Rollback is a restore into an isolated/new data directory, followed by health/count checks; do not
  overwrite the live database silently.
- Stop only known application processes. Do not kill unknown processes.
- No commit or push was made in Phase 5. Documentation and test scripts remain uncommitted for review.

## 7. Sign-off

| Item | Status |
|---|---|
| Internal pilot executed | Yes |
| External human validation | **No** |
| P0/P1 defects | 0 |
| P2/P3 issues | 4 P2, 2 P3, documented |
| Data loss | None |
| External transmission while off | None observed |
| Gate bypass / unapproved download | None |
| Decision | **READY FOR LIMITED, SUPERVISED PILOT** |

This decision expires if the code, schema, model inventory or security configuration changes
materially; re-run the relevant Phase 5 checks before extending the pilot.
