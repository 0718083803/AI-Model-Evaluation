# User guide — general evaluation platform

This guide covers the general-purpose workspace/dataset/experiment workflow. The original
Education (ZIMSEC) workflow is unchanged and remains under **Education tools** in the sidebar;
its guide is the original README workflow and [ARCHITECTURE.md](ARCHITECTURE.md).

## Pilot notes (2026-12-12, Phase 6)

Eval Lab is **ready for a supervised external pilot**, not a public or multi-user release. No
external participant has used it yet, so external human validation is **not yet completed**. Read
these points before using it with real participants:

- **Evaluator choice matters.** `normalized_match` now ignores case, punctuation and extra spaces,
  but it still requires the same words. "The capital of France is Paris." is stored as incorrect
  when the reference is "Paris". Use `contains`, a judge, or human review for open QA, and read the
  evaluator explanation next to the score.
- **Two review actions, with a combined option.** A human mark is separate from review status.
  For dataset experiments, **Save mark + review status** applies both atomically; the separate
  actions remain, and a mark saved alone leaves the item pending.
- **Counts have units.** **Response rows** count model × question × repeat; **question rows** count
  distinct questions answered. Read coverage and both counts together.
- **A fully rejected import creates nothing.** If every row is rejected, the import returns an error
  and no dataset or version is created. Partial imports keep the accepted rows and list the
  rejected ones in the error report.
- **Known limits:** external AI is off by default; OCR is unavailable; real multi-model comparison
  is RAM-gated; physical reboot and ADB/device testing are not verified.
- **Data safety:** take a verified backup before a pilot, keep external AI off unless separately
  approved, and never test destructive operations against the live database.

Evidence and limitations: [PHASE_6_FINAL_REPORT.md](PHASE_6_FINAL_REPORT.md),
[PHASE_6_ISSUE_REMEDIATION.md](PHASE_6_ISSUE_REMEDIATION.md) and
[PHASE_6_RELEASE_DECISION.md](PHASE_6_RELEASE_DECISION.md). Phase 5 evidence remains in
[PHASE_5_PILOT_REPORT.md](PHASE_5_PILOT_REPORT.md).

## 1. Start the app

Windows: double-click `start.bat`. The app opens at `http://127.0.0.1:8765`.
Other platforms: install `backend/requirements.txt` in a virtual environment and run
`python -m eval_lab`. Data lives in `data/` (SQLite, logs, models) and is not uploaded.

The first start applies any pending additive migrations and writes a database backup first. On
upgrade, an existing `data/nexora_eval.sqlite3` is copied once to `data/eval_lab.sqlite3`
(the original file is left untouched). Migration 5 renames the seeded workspace, built-in
tutor template and legacy mode values to neutral education names; datasets, experiments,
responses, reviews and audit history are preserved. Existing records are placed in the
default **education** workspace.

## 2. Pick a workspace

The selector at the top-left lists active workspaces. The seeded **education** workspace owns
the original documents, benchmarks, experiments and history. Create a general workspace for
unrelated evaluation work:

1. **Workspaces → New workspace** — name, description, kind.
2. **Duplicate** copies datasets and versions (not experiments or reviews).
3. **Archive** hides a workspace from the selector without deleting data.
4. **Delete** is only allowed for an empty, non-education workspace. Archive instead when in
   doubt.

Datasets, experiments, reviews and analytics are scoped to the selected workspace.
Switching workspace reloads dependent pages.

## 2a. Subject benchmarks (Phase 8)

The **Subject benchmarks** page holds five independent datasets (Mathematics, English, Geography,
History, Chemistry), 50 original questions each. They live in the **Nexora Five-Subject Benchmarks**
workspace; the page offers to switch there if the current workspace has none, and never reads across
workspaces.

1. Select a subject and open questions to inspect the reference answer, explanation and rubric.
2. Approve or reject selected questions. Approval is recorded and audited; it is not automatic.
3. Freeze only when all 50 records are approved.
4. Choose one or more ready models, set repeats and start the `test`-split benchmark.

The canonical dataset hash on the page matches the API. The separately shown source-artifact hash
identifies the imported JSON file. All questions are **pending human review** until someone approves
them; no model may be described as benchmarked before that.

## 2b. Remote cloud benchmark (optional)

When local RAM cannot load a model, you can run 1–4 pinned models sequentially, one at a time, in
a private Kaggle GPU notebook. Nexora stays local, never downloads or loads these models, and does
not expose an endpoint. The Remote cloud page states: **“Models run remotely on Kaggle. They are
not installed on this computer.”**

1. Approve every record in the version you want to use and freeze it. Prepare one remote run
   (bundle) per subject.
2. Open **Remote cloud** in the sidebar. It lists the four configured models (Qwen3-0.6B,
   Gemma 3 1B IT, Qwen2.5-1.5B-Instruct, SmolLM2-1.7B-Instruct; Llama 3.2 1B is excluded), remote
   execution status, prepared bundles and imported experiments with completed/failed/pending model
   counts. Use **Prepare a remote run** (or `POST /api/remote/runs`) with the workspace, frozen
   version, split, 1–4 model keys, repeats and an optional question filter for a small smoke test.
3. Download each bundle, upload the bundle JSONL file(s) privately to Kaggle with a GPU accelerator
   and Internet enabled, and open `remote/kaggle/nexora_remote_benchmark.ipynb`. In the config
   cell set `MODEL_KEYS` (1–4 models, or leave empty for all four) and `BUNDLE_PATHS` (one or more
   subject bundles, or leave empty for auto-discovery). The notebook preflights GPU/RAM/disk per
   model, verifies the pinned revision and file hashes, runs one model at a time, releases memory
   between models, and resumes without duplicating finished responses. Run the finalise cell to
   write `nexora_results_<subject>_<experiment>_<model>.jsonl` (+ `.zip`).
4. Download each final result JSONL and import it with **Import results** on the Remote cloud page,
   or `scripts/import_remote_results.py --experiment-id … --file …`. Repeat for each model/subject
   file. The run becomes complete only when every selected model has been imported; a model with
   timeouts/runtime failures is shown as failed and the run as `completed_with_failures`.
5. The imported run appears under Dataset experiments; scores are computed locally, and cloud
   latency, tokens/s, input/output token counts, GPU/RAM metrics and hardware metadata are shown
   separately in the model comparison.

Only approved questions are exported. Import refuses changed bundles, wrong revisions, missing
rows, duplicate imports, duplicate/unknown question IDs and mock results. A partial model file
(`*.partial.jsonl`) must be resumed in Kaggle, not imported. Do not compare Kaggle GPU timings with
Android phone performance. See [REMOTE_CLOUD_BENCHMARKING.md](REMOTE_CLOUD_BENCHMARKING.md) for the
full procedure, validation rules, stop/resume behaviour and limitations. No real remote smoke test
has been performed yet.

## 3. Build a dataset

**Datasets → New dataset** (or **Import**). Steps:

1. Choose a task type: QA, text generation, classification, structured output,
   translation, summarisation, code generation or custom.
2. Upload CSV, JSON, JSONL or XLSX (≤ 10 MB, ≤ 50 000 rows, ≤ 100 000 characters per cell),
   or paste JSON/JSONL manually.
3. **Preview** shows parsed rows, detected columns, rejected rows and duplicates. Nothing is
   stored until you confirm.
4. **Map fields** — mark input, reference and metadata columns. Input is required.
   Classification datasets need a label column; structured output can carry a schema.
5. Choose evaluation defaults (method, max score, human review) and an initial split.
6. Import. The draft version stores the records plus an import history entry.

Then:

- Browse/search records by text and split, edit a record, change its split.
- **Assign splits** — random with a seed (default 1234), stratified by a field, or manual.
  Re-running the same seed on the same records gives the same assignment.
- **Freeze** a version when it is ready. Frozen versions cannot be edited or deleted;
  create a new version for changes (archive the dataset when it is no longer needed).
  Experiments require a frozen version.
- **Export** CSV/JSON/JSONL/XLSX; **Errors** downloads rejected rows.
- **Archive** a dataset you no longer need. Delete is refused if any experiment references it.

## 4. Configure evaluation

Evaluation settings live with the dataset version/schema:

| Method | Use | What it reports |
|---|---|---|
| `exact_match` | fixed strings | correct/incorrect |
| `normalized_match` | casing, punctuation and whitespace ignored | correct/incorrect (paraphrases still fail) |
| `contains` | key phrase expected | correct/incorrect |
| `numeric` | numeric answer with tolerance | score |
| `json_schema` | structured output | valid/invalid with errors |
| `classification` | one label | accuracy + confusion matrix |
| `reference_tokens` | lexical overlap | token F1 (lexical, not semantic) |
| `judge` | open text | score + explanation + confidence, flagged for review |
| `human` / `none` | manual / no automatic score | reviewed later / unscored |

If a reference is missing, the output is invalid, or a provider fails, the response is
`skipped`/`evaluation_failure` — **not zero**. Scores always show coverage beside them.
Programmatic code tests are not executed on your computer; they are recorded as skipped.

A judge cannot score its own model's responses. Configure the judge under **Settings → AI
providers** (local model or OpenAI-compatible endpoint). External transmission requires
explicit consent.

## 5. Run an experiment

**Experiments → New experiment**:

1. Select a workspace, dataset and frozen version.
2. Select the split and records, and one or more models. Models must already be imported
   or registered in **Models**.
3. Set generation defaults (temperature, top-p/top-k, max tokens, context, seed), repeats
   and timeout.
4. Choose live or dry-run/mock. A dry run does not load a model and is marked as such.
5. Start. The job is persistent; you can leave the page.

While running you can **Pause / cancel**; completed responses are kept. **Resume** on a
paused/cancelled/failed experiment fills only missing work. Completed results are
immutable: to run again, duplicate the experiment (configuration only) or re-evaluate stored
responses with `Re-evaluate`.

The llama.cpp runtime keeps one model resident; a run that needs a different model waits
for a safe unload. Memory/disk gates are not bypassed.

## 6. Read the results

**Experiment detail** shows:

- **Response rows** (one per model × question × repeat), **question rows** (distinct questions
  answered), models and real-inference counts.
- A model comparison table: scored/total, coverage, score, failures, unscored, median
  latency, tokens/s, peak RAM, review status.
- Category and difficulty breakdowns from record metadata.
- Classification metrics when that method was used.
- A filterable response list with **Inspect** (prompt, reference, model output, all
  evaluations, raw judge payload).
- **Reveal identities** only if the experiment is blind; the reveal is audited.

Interpretation rules used by the platform:

- `score_pct = marks_awarded / marks_available` over **scored** responses only.
- Coverage = scored / all responses. Low coverage means the comparison is incomplete.
- Timeouts, runtime failures, skipped items and pending reviews are listed separately and
  are never converted to zero.
- Dry-run/mock models are not model performance.
- Cross-provider comparisons show runtime, quantization and settings; if they differ, treat
  the comparison as non-equivalent. GPU/VRAM and CPU utilisation are not measured here.

**Human Review** lists responses needing attention. For dataset experiments, **Save mark + review
status** applies the human score and the review decision together; a mark saved alone leaves the
item pending. The human verdict is shown in preference to the primary evaluation, and the original
verdict is retained.

**Comparisons** shows per-record cells across models, wins/ties and unscored counts.
**Analytics** summarises the active workspace (datasets, records, experiments, responses).
**Reports** links to each experiment’s exports.

## 7. Export and report

Experiment: CSV, JSON, JSONL, XLSX, Markdown, HTML, PDF.
Dataset: CSV, JSON, JSONL, XLSX.

XLSX needs `openpyxl`; PDF needs `reportlab` (both optional, both installed by
`backend/requirements.txt`). If missing, the app tells you exactly what to install instead
of producing a broken file. Exports redact credentials and signed URL query strings.
Markdown/PDF state scope, reproducibility settings, failures, coverage and limitations,
and separate measured facts from interpretation.

## 8. Backups and housekeeping

- Close the app before copying `data/eval_lab.sqlite3` for a manual backup; SQLite runs in WAL mode.
- Migrations create a backup automatically before applying.
- Archived workspaces/datasets remain on disk and can be restored by editing the archive
  timestamp only through a deliberate database action; prefer archiving to deleting.
- Deleting a workspace is blocked while it contains datasets or experiments.

## 9. Troubleshooting

| Symptom | Action |
|---|---|
| “XLSX export needs openpyxl” | `backend\.venv\Scripts\pip.exe install openpyxl` and restart |
| “PDF export needs reportlab” | `backend\.venv\Scripts\pip.exe install reportlab` and restart |
| Import preview rejects rows | Download `errors.csv`; check required input, split names and duplicate content |
| Experiment refuses to start | Dataset version must be frozen and non-empty; model must be installed and the resource gate satisfied |
| “Completed results are immutable” | Duplicate the experiment or use Re-evaluate |
| Workspace not listed | It may be archived; switch kind/filter in Workspaces, or unarchive deliberately |
| Judge not usable for a model | The judge cannot evaluate its own model; choose another judge |
| Correct answer stored as `incorrect` | `normalized_match` ignores case/punctuation/whitespace but still rejects paraphrases; use `contains`, a judge, or human review, and read the evaluator explanation |
| Import rejected or dataset missing | A fully rejected import now returns 400 and creates nothing; download `errors.csv` for a partial import and fix the required fields |
| Dataset link does not reopen | Use `/datasets/<id>?version=<version-id>`; the list route shows no detail until a dataset is selected |
| Human mark saved but item still pending | Review status is separate; save the review status as well (PX5-04) |
| Summary rows differ from question count | `n_rows` counts responses; comparison rows count questions (PX5-03) |
