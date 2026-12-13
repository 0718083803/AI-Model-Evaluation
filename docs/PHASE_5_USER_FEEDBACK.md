# Phase 5 User Feedback

Date: 2026-12-12
Feedback type: **internal operator/agent walkthrough simulation**
External participants: **none**
This document is **not** independent human validation.

## 1. Method

The operator executed the intended non-developer workflow in the live installation and inspected the
rendered pages. The workflow was:

1. select/create a workspace;
2. import a CSV dataset with explicit field mapping;
3. assign splits and freeze versions;
4. choose a model and configure an experiment;
5. run an experiment;
6. inspect responses, scores, coverage and failures;
7. compare question-level results;
8. review and override a response;
9. export a report;
10. reopen and verify the experiment.

Because the in-app browser surface had no attached viewport for pointer clicks in this session, data
operations were executed through the same HTTP API used by the UI, and the resulting screens were
verified through accessibility snapshots and route navigation. The visual layout, labels, queue
state and export links were inspected, but a full mouse-driven walkthrough by an external
non-developer was not possible.

## 2. Personas considered

| Persona | Goal | Pilot coverage |
|---|---|---|
| General evaluator | Compare models on an imported QA dataset and export evidence | Covered with a synthetic dataset and dry-run + one real model |
| Education coordinator | Run an original curriculum-style QA set under a separate workspace | Covered with original Biology questions |
| External non-developer | Complete the same workflow without developer help | **Not tested**; this is the main feedback gap |

## 3. What worked well

- **Workspace model is visible.** The selector shows the active workspace, and switching to the
  Phase 5 workspace reloaded page data consistently. Cross-workspace requests were refused, which
  matches the mental model of separate projects.
- **Explicit import.** The dataset card shows task type, latest frozen version, record count and
  split counts. The "field mapping is never guessed silently" statement matches the API behaviour:
  input/reference/metadata roles must be supplied.
- **Versioning is understandable.** The general dataset displayed v2 frozen with 11 records next to
  the v1 history; frozen versions cannot be edited, which was verified.
- **Dry-run is unmistakable.** The experiment view labels the runtime as `dry-run (not model
  performance)` and shows `Real inference: 0`. No one could mistake the dry run for a model result.
- **Blind mode is honest.** The UI shows `Candidate-1 (hidden)` and requires an explicit audited
  reveal; the reveal then showed the real model.
- **Failure handling is honest.** The failure probe displayed `completed with failures` and an
  outcome count of `runtime_failure`, with `n_scored: 0`; it did not silently show 0% as a score.
- **Exports are discoverable.** Reports lists the experiment and all seven formats, and the Markdown
  preview states scope, reproducibility limits and coverage. The JSON export matched the stored
  responses.
- **Human override is visible.** The real spot check moved from automatic `incorrect 0/1` to human
  `correct 1/1`, and the summary changed to 100% while the automatic evaluation remained in the
  response evidence.

## 4. Friction and usability observations

### F1. Strict exact matching can look wrong (P2)

The real model answered "The capital of France is Paris." The reference was "Paris".
`normalized_match` stored `incorrect`, score 0, with the explanation "Normalised text differs from
the reference." The answer is semantically correct. A first-time user may conclude the model failed.

- Impact: misleading first impression of model quality if the evaluator is not chosen carefully.
- Workaround: choose `contains`, a judge, or human review for open QA; read the evaluator explanation.
- Improvement: contextual guidance on the evaluation selector and a clearer default for QA.
- Evidence: `data/phase5-evidence/real_inference_spot_check.json`.

### F2. A fully rejected import creates an empty dataset (P2)

A one-row CSV missing the required reference returned HTTP 200 with `imported: 0, rejected: 1` and
created an empty dataset. The preview/error report is useful, but creating an empty container when
nothing was accepted is surprising.

- Impact: clutter and confusion; the user must discover and delete the empty dataset.
- Workaround: delete the empty dataset; inspect `rejected` and `errors.csv`.
- Improvement: return a distinct "nothing imported" result and do not create a dataset, or show a
  blocking warning with an explicit "create empty dataset" choice.
- Evidence: `pilot_results.json` step "education dataset imported (8 rows)" and the deleted probe.

### F3. `n_rows` is ambiguous (P2)

The summary's `n_rows` was 20 for a 10-question, 2-repeat experiment. The comparison had 10 rows.
The labels do not make the unit obvious, and the initial test harness itself misread it.

- Impact: a reviewer may report the wrong number of evaluated items.
- Workaround: use `n_responses`, `Records` and the comparison row count together.
- Improvement: label as "response rows" and show "questions" separately.
- Evidence: `PHASE_5_TEST_RESULTS.md` §7.

### F4. Human mark and review status are separate actions (P2)

The Human Review API and page expose "Save human mark" and "Save review status" separately. A human
mark alone left the item in the pending queue until a review status was saved. The UI description
says review status never changes the score by itself, which is correct, but the two-step action is
easy to miss.

- Impact: an item can appear un-reviewed even after a human score is recorded.
- Workaround: save both actions; confirm the queue count decreases.
- Improvement: combine the actions in the common case, or show a prominent "mark saved; status
  still pending" warning.
- Evidence: real spot check initially had `score 1.0` but `review_status pending` until the review
  call.

### F5. Dataset detail is not deep-linkable (P3)

The dataset list shows an **Open** button, but the selected dataset is held in client state rather
than a route. Reloading or sharing a URL does not reopen the detail. Experiments have direct URLs,
which makes the inconsistency noticeable.

- Impact: navigation and evidence sharing are less convenient.
- Workaround: reopen from the list.
- Improvement: route such as `/datasets/:id`.
- Evidence: `frontend/src/pages/Datasets.tsx`; the Phase 5 route snapshots.

### F6. Sidebar wording overlaps (P3)

"Experiments" (platform dataset experiments) and "Evaluation" (benchmark experiments) are separate
entry points, and the education tool group also has Results and Experiment History. The separation
is defensible, but a new user may not know which "run" page to choose.

- Impact: hesitation and possible entry into the legacy workflow.
- Workaround: read the page descriptions; use Experiments for imported datasets.
- Improvement: clearer labels such as "Dataset experiments" and "Benchmark evaluation".
- Evidence: dashboard navigation snapshot.

## 5. Positive qualitative findings

- The interface states limitations in place (dry-run, coverage, unscored, real inference) instead of
  hiding them.
- Workspace isolation is not just a backend claim; the data shown changes with the selector.
- The report preview is written for a reader, not only for a developer: scope, coverage, failures and
  reproducibility are visible before download.
- The failure path is visibly a failure, not a zero.

## 6. Feedback limitation

This feedback is an internal heuristic walkthrough by the operator/agent. It is **not** a usability
study, has no external participant, no task-timing data and no independent satisfaction score.
Claims about non-developer usability, accessibility or learnability remain unvalidated. The external
pilot must collect that evidence before any wider release decision.

## 7. Recommended feedback collection for the supervised pilot

- Recruit at least one evaluator and one education user who have not seen the source code.
- Observe the ten-step workflow without guiding them; record time, errors and questions.
- Ask them to explain `n_rows`, coverage, dry-run and the difference between a human mark and a
  review status.
- Test a fully rejected import and a semantically correct answer under `normalized_match`.
- Collect a short satisfaction/confidence rating and permission to quote anonymised notes.
