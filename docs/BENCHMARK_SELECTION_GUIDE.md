# Benchmark Selection Guide

Date: 2026-12-13
Page: **Subject benchmarks** (`/subject-benchmarks`)

## 1. What the screen shows

Five subject cards: Mathematics, English, Geography, History and Chemistry. Each card shows the
latest dataset version, question count, approved count and canonical hash prefix. Selecting a card
shows:

- approved, pending-review and rejected counts;
- difficulty, topic, split and evaluator distributions;
- split seed and full canonical hash;
- the source artifact SHA-256;
- the question review table;
- model selection, repeats and the start-benchmark action;
- previous experiments for that dataset version.

The workspace badge in the page header is authoritative. Datasets and experiments are
workspace-scoped. If the current workspace has no benchmark datasets, the page offers a
**Switch to benchmark workspace** button; it never silently reads another workspace.

## 2. Review and approval workflow

1. Open **Subject benchmarks** and select a subject.
2. Filter by **Pending**, open each question to inspect the question, reference answer, explanation,
   rubric and provenance.
3. Select the questions you actually reviewed and choose **Approve selected**. Confirming the dialog
   records that you reviewed the content; it does not claim external validation.
4. To exclude a question, select it and choose **Reject selected**.
5. Repeat until **Approved** equals **Questions** and **Rejected** is 0. Freeze remains blocked while
   any record is `automatically_checked`, `draft`, `independently_verified`, or `rejected`.
6. Choose **Freeze approved version**. Freezing is immutable and enables experiments.

The API equivalent is:

```http
POST /api/dataset-versions/{version_id}/review?workspace_id={ws}
{"record_ids": ["MATH-001", "..."], "status": "approved_for_benchmarking", "note": "reviewed ..."}

POST /api/dataset-versions/{version_id}/freeze?workspace_id={ws}
```

The server re-checks the gate; the UI cannot bypass it.

## 3. Selecting models

Model choices come from the Model Laboratory registry. A model is marked ready only when its file is
present and its verification status is `load_ok` or `test_prompt_ok`. Selecting one, several or all
ready models is supported. A model that is not installed cannot be silently substituted.

The same frozen version, split and generation settings are applied to every selected model. Repeats
run the identical test records again to expose variance; they do not change the record set.

## 4. Running a benchmark

- **Dataset version** — one frozen version, one subject.
- **Split** — always `test` (10 questions in v1.0.0).
- **Repeats** — at least 1; use >1 for latency variance.
- **Hardware measurement** — enabled; results record TTFT, latency, tokens/s and peak RSS.
- **Start** — the experiment runs as a persistent job and opens its result page.

No subject mixing is possible: the experiment references exactly one dataset version, and the engine
loads only that version's records.

## 5. Results and exports

Completed experiments expose per-record outcomes plus aggregate educational and performance metrics.
CSV and JSON exports are available from the experiment view. Export fields include model, record ID,
outcome, score, method, response text, review status, latency, TTFT, tokens/s and peak RSS.

## 6. Before a real comparison

- Approve questions only after genuine review.
- Freeze the version.
- Confirm all selected models are `test_prompt_ok`.
- Use the same split, repeats, temperature and token limits for every model.
- Do not edit a frozen version; create a new version instead.
