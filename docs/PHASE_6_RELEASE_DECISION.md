# Phase 6 Release Decision

Date: 2026-12-12
Decision: **READY FOR SUPERVISED EXTERNAL PILOT**
External validation: **NOT YET COMPLETED**
Not approved: public release, LAN/internet exposure, multi-user deployment, or a claim that the
pilot succeeded

## 1. Decision

Eval Lab may proceed to the prepared **supervised external pilot** with one general participant and
one education participant, subject to the protocols and safety controls in this phase. The
application is not ready for public, shared or production use.

The six Phase 5 issues were remediated and regression-tested. The pilot protocols, participant
guides, feedback and observation templates, prepared datasets and safety controls are ready. No real
participant has used the application, so external human validation is outstanding.

## 2. Evidence supporting the decision

| Criterion | Evidence | Status |
|---|---|---|
| Six Phase 5 issues addressed | Import rejection, punctuation-normalised matching, explicit counts, atomic review, deep link, clearer labels | Pass |
| Automated regression | 193 backend passed / 1 skipped; 32 evaluator reliability cases; 8 frontend passed | Pass |
| Build and type-check | `tsc -b` clean; production build successful | Pass |
| Live smoke checks | Health schema 5; nav labels, workspace selector, Datasets page and deep link rendered | Pass |
| Data preservation | Existing counts preserved; no historical result edited; no existing dataset deleted | Pass |
| Backups and restore | Pre and post backups integrity ok, 0 FK violations; isolated restore served healthily | Pass |
| Prepared pilot data | Two new isolated workspaces with frozen versions, hashes and permission notes | Pass |
| Participant protection | Consent, minors/school approval, data minimisation, stop/restore and loopback-only rules documented | Pass |
| External human validation | No participant recruited, consented or observed | **Not met** |
| Evaluator-human agreement | No independent agreement study | **Not met** |
| Real multi-model comparison | RAM-gated; not attempted | **Not met** |
| OCR / reboot / ADB | Unverified | **Not met** |

## 3. Why the stronger decisions do not apply

- **EXTERNAL PILOT COMPLETED — FURTHER VALIDATION REQUIRED** is not justified: no external
  participant has used the application, and no feedback or observation record exists.
- **READY FOR EXPANDED VALIDATION** is not justified: one or two participants would not establish
  usability or safety in general, and the multi-model, OCR, reboot and device paths remain
  unverified.
- **NOT READY FOR EXTERNAL PILOT** is too strong: the workflow is healthy, the issues are fixed,
  regression and backup/restore checks pass, and the protocols and safety controls are complete.

## 4. Conditions of the supervised pilot

All of the following are mandatory:

1. **Supervision.** One operator is present, can pause/stop, and can restore a verified backup.
2. **Participants.** One general user and one education user; informed consent. If either is a
   minor, parent/guardian and the relevant school representative approve and a supervising adult is
   present. Adult staff follow their school's normal permission rules.
3. **Data.** Only the prepared synthetic datasets. No student data, confidential school material,
   third-party question banks or personal information.
4. **Location.** Loopback only at `127.0.0.1:8765`. No LAN, internet, tunnel or remote-desktop
   exposure. Do not weaken the Host guard, CSRF header or CSP.
5. **External AI off.** No external provider, judge or transmission unless a separate approval and
   data-export review is completed first.
6. **Models.** Use the labelled dry-run model. If a real model is used for a separate check, obey the
   RAM gate and never load models concurrently; do not download a new model.
7. **Evaluation briefing.** Explain `normalized_match` limitations, `contains` over-credit, dry-run
   labelling, coverage and unscored evidence.
8. **Review.** Use **Save mark + review status** so the pending queue actually changes.
9. **Backups.** Take a verified pre-session backup and a post-session backup; never run destructive
   tests against the live database.
10. **Claims.** Do not describe one or two sessions as external validation of the product, and do not
    describe dry-run output as model performance.

## 5. Exit criteria for the next decision

Move beyond "external pilot prepared" only when:

- one general and one education participant complete the workflow under the protocols;
- their task outcomes, times, errors, assistance and comprehension are recorded;
- feedback is collected with permission and personal data is minimised;
- any new P0/P1 defect is fixed and retested;
- the evaluator results are compared with the participants' own judgements and disagreements are
  reported honestly;
- a real multi-model comparison is completed with sufficient RAM, or the single-model limitation is
  formally accepted for the target use;
- OCR, reboot and ADB are either verified or explicitly excluded from the validated scope;
- a new release-readiness review repeats the security, data-integrity and backup checks on the
  participant environment.

Completing two sessions still would not justify a public production release.

## 6. Rollback and safety

- Pre-Phase-6 backup:
  `data/backups/phase6/eval_lab-pre-phase6-20261212-214637.sqlite3`, SHA-256
  `3e5685234c7a10264a3f721cc336506b121400e4b8c99e1a5c4b2a821f9c5d98`.
- Post-preparation backup:
  `data/backups/phase6/eval_lab-post-preparation-20261212-215649.sqlite3`, SHA-256
  `4404b91a763fb368619cf12fb371ede870e1233e9b3d7728d913ee7f39a223f6`.
- Restore into an isolated `EVAL_DATA_DIR`, verify health/counts, then decide whether a live restore
  is necessary. Do not silently overwrite the live database.
- Stop only known application processes. Do not kill unrelated processes.
- No commit or push was made in Phase 6.

## 7. Sign-off

| Item | Status |
|---|---|
| Phase 5 issues remediated | 6 of 6 |
| Automated regression | Pass |
| Live UI smoke check | Pass |
| Backup/restore rehearsal | Pass |
| Pilot protocols and templates | Complete |
| Prepared datasets | 2 frozen versions |
| External participants | **0** |
| External validation | **NOT YET COMPLETED** |
| P0/P1 defects | 0 known |
| Decision | **READY FOR SUPERVISED EXTERNAL PILOT** |

This decision expires if the code, schema, model inventory, dataset or security configuration
changes materially. Re-run the relevant checks before extending the pilot.
