# Platform architecture

Date: 2026-12-11. Companion documents: [PLATFORM_TRANSFORMATION_AUDIT.md](PLATFORM_TRANSFORMATION_AUDIT.md),
[PLATFORM_FEATURE_MATRIX.md](PLATFORM_FEATURE_MATRIX.md), existing
[ARCHITECTURE.md](ARCHITECTURE.md) and [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md).

The platform is the existing education evaluation engine with a **workspace / dataset /
generic-experiment** layer added around it. The specialised education path is unchanged; the new path is
additive.

## 1. Process and storage

```
Browser (React SPA)
   │  fetch, header X-Eval-Client: 1
   ▼
FastAPI (eval_lab.main) ── static frontend/dist
   │
   ├── Education API ........ api/{documents,questions,benchmarks,experiments,models,...}
   ├── Platform API .......... api/platform.py  (workspaces, datasets, review, overview)
   ├── Generic experiments ... platform/generic_experiments.py (job handler + CRUD)
   ├── Services .............. platform/{workspaces,dataset_service,importers,evaluators,
   │                            generic_scoring,reporting,exporting}.py
   ├── Evidence stores ....... orm.py (SQLAlchemy 2 models)
   ├── Job runner ............ jobs.py (persistent, resumable, resource keys)
   └── Providers ............. providers/{llamacpp,ollama,openai_compatible,anthropic_api,mock,...}
   ▼
SQLite (WAL) under data/ — one database, two parallel evaluation models
```

All work is local. Internet is contacted only for model discovery/download and only when an
external provider (judge or commercial model) is explicitly configured; external calls pass
through the existing consent check.

## 2. Data model

### Legacy (unchanged)

`BenchmarkSuite → BenchmarkVersion → Question`, `Experiment → ExperimentModel →
ModelResponse → EvaluationResult / CriterionScore`, prompt templates, scoring profiles,
models, documents, questions, jobs, settings, audit.

### New (migration 4, additive)

| Table | Purpose | Notes |
|---|---|---|
| `workspaces` | Isolation boundary | `id`, unique `name`/`slug`, `kind` (`general`/`education`), `settings` JSON, `is_default`, `archived_at`. |
| `datasets` | A task-typed dataset | Unique `(workspace_id, name)`; `task_type`; archive flag. |
| `dataset_versions` | Immutable-on-freeze record set | `version`, `status` (`draft`/`frozen`), `schema_json`, `source`, `split_config`, `record_count`, `stats`. |
| `dataset_records` | One example | `input`, `reference`, `metadata_json`, `split`, `content_hash`; per-record `validation_errors`. |
| `dataset_imports` | Import history | Source name/format, counts, error report, mapping, duplicates, timestamps. |
| `generic_responses` | One model answer | Keyed to `experiment_id`, `dataset_record_id`, repeats; prompt, text, status, error, latency/TTFT/tokens/RSS, provider, context, generation settings, `real_inference`, `review_status`. |
| `generic_evaluations` | One verdict | `role` (`primary`/`human`), `method`, `outcome`, `score`, `max_score`, `explanation`, `confidence`, `raw`, `is_current`. |

`experiments` gains nullable `workspace_id`, `dataset_version_id`, `task_type`,
`evaluation_config`; `benchmark_suites` gains `workspace_id`. A row with
`dataset_version_id` is a **generic experiment**; a row without it is a **benchmark
experiment** and uses the legacy tables exactly as before.

Back-fill: every existing suite/experiment is assigned to the seeded default `education`
workspace (`kind=education`, undeletable). Existing IDs and relationships are preserved.

Migration 5 is branding-only: it renames the seeded workspace (`Education Workspace`), the
shipped tutor template (`Study tutor (retrieval)`) and legacy `nexora_*` mode values. It does
not touch user rows or immutable experiment snapshots. On first start after the rename, an
existing `data/nexora_eval.sqlite3` is copied into `data/eval_lab.sqlite3` with SQLite's
backup API; the original file is left in place. Legacy `NEXORA_DATA_DIR`,
`NEXORA_SECRET_*`, keyring service `nexora-eval-lab`, `X-Nexora-Client` header and
`nexora.activeWorkspace` browser key are read as fallbacks only (see DEBRANDING_REPORT.md
for removal plans).

Why separate response tables: benchmark responses are constrained to questions and marking
criteria. Reusing them for arbitrary tasks would have changed legacy queries, exports and
leaderboards. The generic tables keep both engines independent while sharing jobs,
providers, resource gates and the UI shell.

## 3. Workspace isolation

- `api/platform.resolve()` resolves the requested workspace and rejects archived ones.
- Every dataset, version, record, experiment, review and analytics query filters by
  `workspace_id`; cross-workspace IDs return "not found" rather than leaking rows.
- The frontend keeps the active workspace in `localStorage` and sends `workspace_id` or
  uses workspace-scoped routes. A `eval-lab-workspace-change` event reloads dependent pages.
- Lifecycle safeguards (`platform/workspaces.py`):
  - the default education workspace cannot be archived or deleted;
  - non-empty workspaces cannot be deleted (counts reported in the error);
  - duplicate copies datasets/versions/records into new IDs with `duplicated_from` provenance;
  - archive is a timestamp, not a destructive delete.

## 4. Dataset pipeline

```
upload (base64) ──► importers.parse ──► preview (rows, detected columns, rejected)
      │                                   │
      │                                   └─ mapping: field roles, splits, evaluation config
      ▼
dataset_service.import_version
  limits: 10 MB, 50 000 rows, 100 000 chars/cell
  per row: required input, duplicate content hash, invalid split,
           schema validation, optional reference requirement
  ⇩
draft version + DatasetImport history + up to 200 stored errors (+ errors.csv)
  ⇩
edit / bulk update / split assignment / freeze
```

- Formats: CSV (stdlib `csv`), JSON (array/object), JSONL, XLSX (`openpyxl`, optional),
  and manual JSON paste through the same preview endpoint.
- Field mapping accepts roles (input/reference/metadata) and common aliases
  (`question`, `prompt`, `answer`, `label`, …); unspecified columns become metadata.
- Validation is explicit: rejected rows and duplicates are counted, stored and exported,
  never silently dropped.
- Splits are reproducible: seeded random shuffle, stratified by a chosen field, or manual
  assignment. Defaults are train 70 / validation 15 / test 15; ratios must sum positive and
  only known split names are accepted. Frozen versions cannot be edited or deleted.
- Dataset deletion is refused while an experiment references the dataset; archive is the
  intended safe path. Frozen versions cannot be edited or deleted; create a new version
  (and archive the dataset if it is no longer needed).

## 5. Evaluation engine

`platform/evaluators.evaluate(record, schema, text, status=...) → Verdict`.

Deterministic methods (`EVALUATION_METHODS`): `exact_match`, `normalized_match`,
`contains`, `numeric` (tolerance), `json_schema` (subset validator), `classification`,
`reference_tokens` (lexical token F1, labelled as lexical), `human`, `none`.

Model-based: `judge`. The judge records its configured identity/version, model name,
prompt and criteria in `raw`; it cannot judge responses generated by the same model
(tested). `code_tests` is recognised by the evaluator but deliberately returns `skipped`:
no untrusted code is executed on the host.

Honesty rules enforced in code and tests:

| Situation | Outcome |
|---|---|
| Missing reference / expected value | `skipped`, no score |
| Invalid model output (e.g. non-JSON) | `evaluation_failure`, no score |
| Provider timeout/error | `timeout` / `runtime_failure` on the response, evaluation failure recorded |
| Judge uncertainty | `needs_human_review=true`, confidence stored |
| Score exists | Included in numerator and denominator |

Aggregation (`generic_scoring`):

- `UNSCORED_OUTCOMES` are excluded from `n_scored`, `marks_awarded`, `marks_available`
  and `score_pct`; `coverage_pct = n_scored / n_responses`.
- Failures, timeouts, skipped, pending review and unscored counts are reported beside the
  score, never folded into zero.
- Category and difficulty breakdowns come from record metadata (`category`, `difficulty`,
  with sensible fallbacks), not invented values.
- Classification adds accuracy, per-label precision/recall/F1/support and a confusion
  matrix, labelled descriptive for the sample.

Human review closes the loop: a human evaluation (`role=human`, `is_current`) takes
precedence over the primary evaluation at read time. Reviews record status, comment and
timestamp; the original model output and primary verdict remain stored.

## 6. Generic experiment lifecycle

- Created from a frozen dataset version plus one or more models and an evaluation config.
- `@handler` job processes records × repeats × models; prompts come from the dataset
  schema/instruction and task-type system instruction.
- Results are written per response; a completed experiment is immutable — re-running
  creates a new experiment (or `rejudge` adds new current evaluations without deleting
  old ones).
- Modes: **live** (real provider) and **dry-run/mock** (no model load). `real_inference`
  is derived from the provider result, never assumed, and dry runs are excluded from
  "real inference" totals and flagged in comparisons.
- `cancel` is cooperative: the job stops between items and the experiment is marked
  paused/cancelled with completed responses retained. `start` resumes unfilled work
  without duplicating responses. There is no hard freeze of an in-flight request.
- Duplicate copies configuration and dataset reference, not measured results.

## 7. Providers and comparability

`ChatProvider` implementations: bundled llama.cpp server, Ollama, OpenAI-compatible,
Anthropic, and a scripted mock used only by tests. `provider_for_model` resolves the
configured runtime; the llama.cpp registry enforces the single-resident-model policy and
safe unload. Generation defaults (temperature, max tokens, context, seed) are stored per
experiment and per response.

Cross-provider comparison records runtime, quantization, parameter count, context and
generation settings. The UI and reporting surface a non-comparability note when these
differ and mark dry runs. Metrics not sampled by a runtime (GPU/VRAM, CPU utilisation)
are reported as unavailable, never estimated. Cost is only shown where the provider
returns a real cost (Anthropic); local runs have no invented cost.

## 8. Reporting and exports

- Dataset: CSV, JSON, JSONL, XLSX. Experiment: CSV, JSON, JSONL, XLSX, Markdown, HTML, PDF.
- Optional XLSX/PDF require `openpyxl`/`reportlab`; if missing, the API returns a precise
  `ExportUnavailable` message rather than a broken file.
- CSV/XLSX cells are guarded against formula injection (`=`, `+`, `-`, `@`, tab, CR).
- Exported config redacts credentials and strips URL query strings; blind identity export
  requires `reveal_hidden` and is audited.
- Experiment JSON contains a summary plus per-response rows; XLSX adds Summary, Failures,
  Reviews and Experiment sheets. Markdown/PDF state that percentages use scored responses
  only and that unscored items are not zero.

## 9. API surface (new)

`/api/workspaces` (CRUD, duplicate, archive, analytics), `/api/datasets` (CRUD, duplicate,
archive, versions, schema, records, bulk update, splits, freeze, export, import preview,
import, manual, history, errors.csv), `/api/dataset-versions/...`,
`/api/dataset-records/...`, `/api/human-review`, `/api/generic-responses/...`
(review, human mark), `/api/platform/overview`. Generic experiment operations are served
through the existing `/api/experiments` routes, dispatched by `dataset_version_id`
(create, list, start, cancel, detail, responses, comparison, rejudge, duplicate, export).

## 10. Frontend

- Navigation is grouped: **Platform** (Dashboard, Workspaces, Datasets, Models, Experiments,
  Comparisons, Evaluation, Human Review, Analytics, Reports, Settings) and **Education tools**
  (Model Downloads, Document Library, Dataset Studio, Benchmark Studio, Results &
  Leaderboards, Experiment History, Device Testing).
- The workspace selector filters archived workspaces, defaults to the seeded education
  workspace and links to management. Specialised education pages continue to work and are workspace-aware
  where the backend is.
- New pages: `Workspaces`, `Datasets` (import wizard, mapping, version/splits, records,
  exports, duplicate/archive/delete), `Experiments`, `ExperimentDetail` (comparison table,
  category/difficulty, classification metrics, inspection modal, cancel/resume, exports),
  `Comparisons`, `HumanReview`, `Analytics`, `Reports`.
- Shared UX primitives (`Panel`, `Badge`, `Modal`, `Empty`, `Loading`, `useLoad`,
  `useAction`) provide coherent loading/error/empty states. Destructive actions ask for
  confirmation in the page handlers.

## 11. Security and privacy

Existing safeguards remain: loopback binding, CSRF header check, credential storage in the
settings store, audit rows, permission records for source documents, path handling for
imports (no user-supplied filesystem paths), and no host execution of generated code.
New surfaces add workspace scoping, import size/type/row limits, formula-injection
guarding, export redaction, archive-before-delete safeguards and audited blind reveal.
Workspace deletion is blocked entirely when non-empty.
