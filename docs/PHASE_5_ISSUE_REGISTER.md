# Phase 5 Issue Register

Date: 2026-12-12
Scope: issues found during the internal Phase 5 pilot
Code changes in Phase 5: none. No P0/P1 defect was found; the issues below are documented, not fixed,
to avoid feature expansion during a stabilisation phase.

## 1. Severity summary

| Severity | Count | Meaning |
|---|---|---|
| P0 | 0 | Data loss, security breach, unusable platform |
| P1 | 0 | Critical workflow blocked or evidence untrustworthy |
| P2 | 4 | Misleading result or significant friction with a workaround |
| P3 | 2 | Minor usability/navigation friction |
| Environmental / out-of-scope | 4 | Not code defects; block broader claims |

## 2. Issues

### PX5-01 — Fully rejected import creates an empty dataset (P2, open)

- **Observed:** one-row CSV missing the required reference; `POST /api/datasets/import` returned
  HTTP 200 `{imported: 0, rejected: 1}` and created dataset `ds_fa5544c89c8b4a818656` with zero
  records. The empty dataset was deleted after the probe.
- **Impact:** clutter and a misleading "import succeeded" impression; the user must notice and
  delete the container.
- **Evidence:** `data/phase5-evidence/pilot_results.json`, step "education dataset imported (8 rows)".
- **Workaround:** inspect `rejected`/`errors.csv`; delete the empty dataset.
- **Proposed fix:** if zero rows are accepted, do not create the dataset/version (or require an
  explicit "create empty dataset" confirmation); return a result that distinguishes "nothing
  imported" from success. Add a regression test.
- **Status:** documented; not fixed in Phase 5.

### PX5-02 — Strict normalized match under-credits a correct answer (P2, open)

- **Observed:** SmolLM2 answered "The capital of France is Paris."; reference "Paris";
  `normalized_match` stored `incorrect`, score 0, explanation "Normalised text differs from the
  reference." The answer is semantically correct.
- **Impact:** a user may conclude the model failed when the evaluator is simply exact. This is the
  most important interpretation risk found in the pilot.
- **Evidence:** `data/phase5-evidence/real_inference_spot_check.json` (automatic 0; human 1.0).
- **Workaround:** use `contains`, a judge, or human review for open QA; read the evaluator explanation.
- **Proposed fix:** add guidance at evaluation selection, show the comparison rule next to the
  score, and consider `contains`/judge as the documented default for open QA. Do not silently
  reinterpret scores.
- **Status:** documented; not fixed in Phase 5. Recorded as a documentation/UX condition of the
  limited pilot.

### PX5-03 — `n_rows` unit is ambiguous (P2, open)

- **Observed:** summary `n_rows = 20` for 10 questions × 2 repeats; comparison has 10
  question-oriented rows. The initial harness expected the opposite and had to be corrected.
- **Impact:** risk of reporting the wrong count; comparison and summary appear inconsistent.
- **Evidence:** `pilot_results.json` `harness_expectation_corrections`; `PHASE_5_TEST_RESULTS.md` §7.
- **Workaround:** use `n_responses`, `Records` and comparison rows together.
- **Proposed fix:** label `n_rows` as "response rows" and display question count separately; update
  report wording.
- **Status:** documented; not fixed in Phase 5.

### PX5-04 — Human mark and review status are separate actions (P2, open)

- **Observed:** after a human mark of 1.0, the response still had `review_status: pending` until a
  separate `/review` call set `accepted`. The UI exposes two buttons for the two concepts.
- **Impact:** a reviewer can believe the item is finished while it remains in the queue.
- **Evidence:** `real_inference_spot_check.json` `reviewed_response`; `HumanReview.tsx`.
- **Workaround:** save both mark and status; confirm the queue count.
- **Proposed fix:** combine the common action or show a prominent "status still pending" warning.
  Keep the concepts separate in the data model.
- **Status:** documented; not fixed in Phase 5.

### PX5-05 — Dataset detail has no deep link (P3, open)

- **Observed:** the dataset list uses client state (`sel`) for the detail panel; there is no
  `/datasets/:id` route, unlike experiments.
- **Impact:** reload/share cannot reopen a dataset; evidence navigation is less convenient.
- **Evidence:** `frontend/src/pages/Datasets.tsx`; Phase 5 route snapshots.
- **Workaround:** reselect the dataset from the list.
- **Proposed fix:** add a route and preserve the selected version in the URL.
- **Status:** documented; not fixed in Phase 5.

### PX5-06 — Overlapping navigation labels (P3, open)

- **Observed:** "Experiments" (dataset) and "Evaluation" (benchmark) are separate; the education
  group also exposes Results and Experiment History.
- **Impact:** hesitation about which page starts which workflow.
- **Evidence:** dashboard navigation snapshot.
- **Workaround:** use Experiments for imported datasets; Evaluation for education benchmarks.
- **Proposed fix:** clearer labels ("Dataset experiments", "Benchmark evaluation") and cross-links.
- **Status:** documented; not fixed in Phase 5.

## 3. Environmental / out-of-scope limitations

These are not code defects but block broader claims:

1. **No external human validation.** All human review in Phase 5 was an internal simulation.
2. **No real multi-model comparison.** Free RAM (~0.7 GB) is below the estimated requirement for two
   resident local models; only one real model was run. The gate was not bypassed.
3. **OCR unavailable.** Tesseract binary absent; scanned document paths were not tested.
4. **No physical reboot or ADB/device test.** Controlled restart and isolated restore were used.

## 4. Triage for the supervised pilot

Entry conditions for the limited pilot:

- PX5-02 and PX5-04 must be explained in the pilot briefing; reviewers must use the documented
  evaluator and save both review actions.
- PX5-01 and PX5-03 should be documented in the training material; they do not block the workflow.
- PX5-05/PX5-06 are cosmetic/navigation.
- The four environmental limitations must be stated in the pilot consent and report.

No P0/P1 issue requires a code fix before a limited supervised pilot. A wider release requires the
external evidence and the multi-model/OCR gaps to be addressed or explicitly accepted.
