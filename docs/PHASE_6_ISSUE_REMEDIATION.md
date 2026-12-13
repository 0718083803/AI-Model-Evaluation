# Phase 6 Issue Remediation

Date: 2026-12-12
Scope: the six Phase 5 issues selected for targeted remediation

Status key: **Fixed** means the behaviour changed and a regression test or executed check covers
it. No new feature was added beyond correcting the reported behaviour.

## PX5-01 — Fully rejected import created an empty dataset

**Original behaviour.** If every row was rejected, import still created a dataset (and a version)
with zero records.

**Root cause.** The dataset was created before rows were validated, and the zero-row case was
reported as a `completed_with_rejections` import.

**Change.** `import_version` now validates and de-duplicates every row before creating anything.
If no row is accepted it raises `DatasetError`; the API returns HTTP 400 with the rejected count,
the parsed row count and up to three row errors. No dataset or version is inserted. Existing
datasets are only reused after validation succeeds. Partial imports still create a version from the
accepted rows and report rejections.

**Evidence.** `test_fully_rejected_import_creates_no_dataset_or_version` asserts HTTP 400, the
"no dataset or version was created" detail, unchanged dataset list and unchanged version count for
an existing target. `test_partial_import_still_accepts_valid_rows` asserts 2 accepted, 1 rejected
and `completed_with_rejections`.

**Residual behaviour.** A partial import is still a valid import; rejected rows are available in
the error CSV. This is intentional and disclosed.

## PX5-02 — `normalized_match` under-credited a correct sentence

**Original behaviour.** Case and whitespace were ignored, but punctuation was not. A correct answer
ending with a full stop was scored incorrect when the reference had none.

**Root cause.** Normalisation used lowercasing and whitespace collapsing only.

**Change.** Added `normalize_answer`: NFKC Unicode normalisation, case folding, punctuation
replaced by a separator, and whitespace collapsed. Punctuation-only differences and case now match.
The explanation shown with the verdict states exactly what was ignored. Extra or substituted words
still fail, and a negation is not equivalent to the reference.

**Evidence.** The evaluator reliability suite covers `Harare` / `Harare.` / `HARARE` / extra
spaces / hyphenated place names, and rejects extra words, substitution and negation.

**Residual limitation.** This is lexical normalisation, not semantic equivalence. A paraphrase is
still incorrect. The UI hint and user guide say so; `contains`, a judge or human review remain the
options for open-ended answers.

## PX5-03 — `n_rows` unit was ambiguous

**Original behaviour.** `n_rows` counted response rows while the interface also displayed dataset
record counts, so the same screen could show two different "records" numbers without units.

**Change.** The experiment summary now returns explicit fields:

- `n_response_rows` — one row per model × dataset record × repeat;
- `n_question_rows` — distinct dataset records with at least one stored response;
- `n_scored_response_rows`, `n_failed_response_rows`, `n_unscored_response_rows`,
  `n_reviewed_response_rows`;
- a `counts` object with `dataset_records`, `selected_records`, `question_rows`, `response_rows`
  and the same derived counts.

`n_rows` is retained as an alias of `n_response_rows` for existing exports. The experiment detail
now labels "Response rows" and "Question rows" separately with their definitions.

**Evidence.** `test_summary_counts_distinguish_response_and_question_rows` runs 2 records with 2
repeats and asserts 4 response rows and 2 question rows. Live Phase 5 evidence returned 20 response
rows and 10 question rows.

**Residual behaviour.** Historical exports that read only `n_rows` retain the old meaning; the
alias is documented rather than silently changing their numbers.

## PX5-04 — Human mark and review status were separate actions

**Original behaviour.** Saving a human score did not change review status, so the item stayed in
the pending queue. The operator had to remember a second action.

**Change.** Added `review_with_mark`, an atomic operation that validates status and score, writes
the human evaluation (with reviewer, calibration flag, comment and audit entry), sets
`review_status`, `review_comment` and `reviewed_at`, and commits both or neither. The review endpoint
accepts an optional `score`; when present it uses the atomic path and returns the created
`human_evaluation`. The Human Review page now offers **Save mark + review status** for dataset
experiments alongside the separate actions, with a visible warning that a mark saved alone leaves
the item pending.

**Evidence.** `test_review_with_mark_is_atomic_and_keeps_automatic_evidence` proves an invalid score
or status leaves the response pending with no human evaluation, and that a valid combined request
sets the status and human score while preserving the original automatic evaluation IDs.

**Residual behaviour.** Legacy benchmark experiments still use separate mark and status endpoints;
the combined button explains this and does not silently do something different.

## PX5-05 — Dataset detail had no deep link

**Original behaviour.** Selecting a dataset existed only in component state. Reloading or sharing a
URL lost the selection and the selected version.

**Change.** Added `/datasets/:id` routing. The selected version is carried in `?version=…`.
Selection, creation, import, archive and delete actions navigate to the route; the record list,
version selector and detail panel derive from URL state. Unknown or workspace-mismatched IDs show the
normal not-found/error state rather than another dataset's data.

**Evidence.** Browser verification loaded
`/datasets/ds_d18047f4e30241d982d1?version=dsv_1c1373d5f54b458f8c57` and rendered the frozen version
with 10 records. A workspace mismatch remains protected by the API's workspace scoping.

**Residual behaviour.** `/datasets` without an ID shows the list and an empty detail panel, as
before.

## PX5-06 — "Experiments" and "Evaluation" labels overlapped

**Original behaviour.** Two navigation entries and page titles used generic words that did not say
whether they referred to frozen datasets or education benchmarks.

**Change.** Navigation and page headings now read **Dataset experiments** and **Benchmark
evaluation**. The dataset experiment panel is titled "Dataset experiments"; cross-links and tests
were updated. The underlying routes (`/experiments`, `/evaluate`) are unchanged, so existing links
and bookmarks keep working.

**Evidence.** The app-shell frontend test asserts the new labels; browser accessibility snapshot
shows both labels in the Platform group and no generic "Experiments"/"Evaluation" entries.

## Regression summary

| Check | Result |
|---|---|
| Backend suite | 193 passed, 1 skipped |
| Evaluator reliability suite | 32 passed |
| Frontend suite | 8 passed |
| TypeScript | clean |
| Production build | success |
| Live deep link and navigation | verified in the in-app browser |
| Pre/post backups | integrity ok, 0 foreign-key violations |
| Historical results | unchanged |

No P0/P1 defect was introduced. The remaining limitations are documented in the evaluator
reliability and release decision documents.
