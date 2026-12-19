# Dataset Quality and Provenance

Date: 2026-12-13
Version: 1.0.0

## 1. Provenance statement

Every question carries this provenance note:

> Original question written for the Nexora five-subject evaluation, 2026-12-13. No ZIMSEC paper,
> textbook or third-party question bank was copied.

The datasets are **ZIMSEC-aligned by topic**, not reproductions of ZIMSEC papers. They were authored
for this benchmark and checked structurally by script. No external question bank, textbook or past
paper was downloaded, quoted or adapted.

No claim of independent educational verification is made. Every record is marked:

- `verification_status: automatically_checked`
- `review_status: pending_human_review`
- `verification_note: Automatically checked for structure only; educational accuracy and rubric
  alignment await independent human review.`

## 2. Automated checks performed at build time

`scripts/build_five_subject_datasets.py` refuses to write the dataset unless all checks pass:

1. Exactly 50 questions per subject.
2. Non-empty question, reference answer, topic, difficulty and question type for every item.
3. Reference answers are not blank and questions are not duplicated.
4. Duplicate question-and-answer pairs are rejected (answer-only repetition such as two arithmetic
   questions both answering `4` is allowed only when the questions differ).
5. Every item has a rubric and the rubric marks sum exactly to `max_marks`.
6. Evaluation method is one of `normalized_match`, `numeric`, `contains`, `reference_tokens`,
   `human`, `none`.
7. Splits are assigned exactly 30/10/10 from a fixed seed with no replacement.
8. The generated files contain a per-subject card and a manifest with counts and hashes.

The build prints the canonical hash for each subject; the seed script verifies the source SHA-256
before import and uses the canonical content hash to detect duplicate versions.

## 3. Verification status model

| Status | Meaning |
| --- | --- |
| `draft` | Authored, not checked. |
| `automatically_checked` | Passed structural checks only (current state of all 250 questions). |
| `independently_verified` | A human other than the author checked content and marking. |
| `approved_for_benchmarking` | Explicitly approved for official benchmark use. |
| `rejected` | Excluded. |

Only `approved_for_benchmarking` records satisfy the freeze gate. The gate reports counts per status
and refuses to freeze when any declared status differs. A human can change status through the subject
page or `POST /api/dataset-versions/{version_id}/review`; each change is audited and recomputes the
record content hash.

## 4. Evaluation-method quality

| Method | What it measures | Limitation |
| --- | --- | --- |
| `numeric` | Final number with tolerance/unit handling | Cannot judge reasoning or method. |
| `normalized_match` | Case/punctuation/whitespace-insensitive text equality | Not semantic; paraphrases fail. |
| `reference_tokens` | Lexical token F1 against the reference | Explicitly not a semantic judgement; human review flagged for partial scores. |
| `contains` | Reference substring present | Weak; not used in v1.0.0. |
| `human` | Explicit human review | Produces `pending_review`, never a fabricated score. |
| `none` | No automatic evaluator | Produces `pending_review`. |

No evaluator silently converts a missing reference, empty output, timeout or provider failure into
zero. Those states are recorded as `skipped`, `unanswered`, `evaluation_failure` or `pending_review`
with no score.

## 5. Hash and integrity model

- **Source artifact hash** — SHA-256 of the `.json` file as imported (`source` on the version). This
  proves the exact bytes of the authored artifact.
- **Canonical dataset hash** — SHA-256 over ordered records `{id, input, reference, metadata, split}`
  as stored; reported by the subject API and used in cards. Verified equal to the live API for all
  five subjects.
- **Record content hash** — recomputed on review status changes, so approval history is auditable.
- **Freeze immutability** — once frozen, records and metadata cannot change without creating a new
  version.

## 6. What remains unverified

- Educational correctness of every reference answer and rubric.
- Curriculum alignment against the current ZIMSEC syllabus.
- Difficulty calibration by real learners.
- Fairness, bias and language accessibility review.
- Android rendering of the review and benchmark screens.

These are prerequisites for `approved_for_benchmarking`. Until they are completed by a human, the
datasets must not be described as validated or official.
