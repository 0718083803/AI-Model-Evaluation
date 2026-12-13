# Phase 7 Defect Register

Date: 2026-12-13
Status: **no participant-evidenced defects; no Phase 7 code changes.**

## 1. Scope

This register records only defects observed during real Phase 7 pilot sessions or verified during
the Phase 7 environment check. It does not include speculative improvements.

No Phase 7 participant session has taken place. Therefore there are no participant-observed defects
to triage, and no code was changed in this phase.

## 2. Triage outcome

| Priority | Meaning | Open from Phase 7 |
|---|---|---:|
| P0 | Security, data loss or corruption | 0 |
| P1 | Core workflow failure or materially misleading result | 0 |
| P2 | Usability or workflow problem | 0 |
| P3 | Cosmetic improvement | 0 |

The Phase 6 fixes remain in place and were regression-tested at the Phase 6 baseline: 193 backend
tests passed / 1 skipped, 32 evaluator reliability cases passed, 8 frontend tests passed, type-check
and production build clean.

## 3. Operational observations (not defects)

These are readiness notes from checking the materials, not participant findings:

| Ref | Observation | Action |
|---|---|---|
| O-1 | The dry-run model is named **Phase 3 Dry Run**, while the guides call it the labelled dry-run model | Operator lets the participant find it unless help is requested; no rename performed |
| O-2 | The observation template's task denominator is blank because general and education tasks differ | Operator fills the applicable count |
| O-3 | The database backup is a Phase 6 snapshot; a fresh pre-session backup is still required | Take and verify a new backup before each session |

No application change was made for these observations.

## 4. Known limitations carried forward

These are documented scope limits, not Phase 7 regressions:

- `normalized_match` is lexical and rejects correct paraphrases; `contains` can accept a
  contradiction elsewhere in the sentence.
- The dry-run model does not perform inference and is not evidence of model quality.
- Workspace isolation is an application boundary for one operator, not multi-user authentication.
- External AI is disabled; OCR is unavailable; real multi-model comparison is subject to the RAM
  gate; physical reboot and ADB/device testing remain unverified.
- A two-person pilot cannot establish statistical significance or general usability.

## 5. Change control

Any future fix must be tied to an observed session finding, prioritised P0–P3, authorised, and
covered by a regression test. No feature expansion is permitted based on speculation.
