# Platform transformation report

Date: 2026-12-11. Repository HEAD at delivery: `3b17c59` plus uncommitted transformation
work. Scope: turn Eval Lab from an education-specific benchmark application into a
general-purpose, local-first LLM evaluation and research platform **without breaking the
educational workflows, data or history**.

Deliverables: [audit](PLATFORM_TRANSFORMATION_AUDIT.md),
[architecture](PLATFORM_ARCHITECTURE.md), [feature matrix](PLATFORM_FEATURE_MATRIX.md),
[user guide](PLATFORM_USER_GUIDE.md), this report. Baseline docs
([ARCHITECTURE.md](ARCHITECTURE.md), [TESTING.md](TESTING.md), etc.) are unchanged except
for the updates noted below.

## 1. What was built

### Workspaces

- New `Workspace` entity with create/edit/duplicate/archive/delete, a unique slug and
  settings JSON.
- A seeded default **education** workspace (`kind=education`) that cannot be archived or deleted
  and owns every pre-existing suite/experiment.
- Workspace scoping on datasets, versions, records, imports, experiments, reviews and
  analytics. Cross-workspace access is denied.
- Lifecycle safeguards: non-empty workspaces cannot be deleted; duplicate copies datasets
  and versions with `duplicated_from` provenance; archive is non-destructive.

### Universal Dataset Studio

- CSV, JSON, JSONL, XLSX and manual-JSON import with preview, column detection, role
  mapping, validation and an error report.
- Eight task types, schema/evaluation defaults per task, per-record input/reference/
  metadata, content-hash duplicate detection, import history.
- Dataset CRUD, duplicate, archive, safe delete; draft versions; record edit; bulk update
  API; seeded random/stratified/manual splits; freeze/immutability; 4 export formats.
- Import bounds: 10 MB, 50 000 rows, 100 000 chars/cell; spreadsheet formula-injection
  guard.

### Universal evaluation engine

- Common `Verdict` evaluator interface: exact, normalised, contains, numeric tolerance,
  JSON schema, classification, lexical token F1, judge, human, none.
- Judge records identity/version/prompt/criteria/confidence in the stored payload; judge
  cannot evaluate its own model; code tests are explicitly unsupported and skipped.
- Human review with status/comment/history and human marks that take precedence at read
  time without deleting the primary verdict.
- Aggregation that excludes every unscored outcome from the denominator, reports coverage
  beside each score, and adds classification accuracy/per-label metrics/confusion matrix.
- Re-evaluation of stored responses without overwriting history (`is_current`).

### Generic experiments and comparison

- Experiments run against frozen dataset versions and any number of configured models,
  with persisted generation settings, prompts, provider snapshot, timestamps, errors and
  hardware fields.
- Persistent job with pause/cancel/resume, gap-filling resume, duplicate, rejudge and
  immutability of completed results.
- Comparison dashboard: overall/category/difficulty, latency, tokens/s, peak RAM, failures,
  unscored, review status, per-record cells, wins/ties, response inspection.
- Blind mode with audited reveal; dry-run/mock marked and excluded from real-inference
  evidence.

### Reporting and UI

- Dataset exports CSV/JSON/JSONL/XLSX; experiment exports CSV/JSON/JSONL/XLSX/MD/HTML/PDF.
- Markdown/PDF reports contain scope, reproducibility record, model summary, failures,
  classification metrics, per-record evidence, interpretation and limitations; credentials
  and URLs are redacted.
- Grouped navigation (**Platform** + **Education tools**), workspace selector, and new pages:
  Workspaces, Datasets, Experiments, Experiment Detail, Comparisons, Human Review,
  Analytics, Reports. Legacy pages and routes remain.
- Dashboard, history and experiment pages are kind-aware (dataset vs benchmark).

## 2. Education workspace backward compatibility

| Check | Result |
|---|---|
| Legacy tables/columns renamed or removed | No |
| Legacy API routes changed | No |
| Benchmark experiment path changed | No; generic experiments are dispatched only when `dataset_version_id` is set |
| Document/Dataset Studio/Benchmark Studio/Results/Downloads/Devices pages | Retained under **Education tools** |
| Migration rehearsal on a copy of the live DB | Schema 3 → 4; 37 tables total; existing 30 tables unchanged except `schema_version`; 1 workspace created; all experiments and suites back-filled; 0 foreign-key violations |
| Re-running migrations | Idempotent (test) |
| Qwen smoke experiment | Preserved by rehearsal; IDs and relationships unchanged |
| Failed generation displayed as success | No change; generic dry runs are explicitly marked |
| Completed historical results immutable | Yes; duplicate/rejudge instead of overwrite |
| Live production instance on port 8765 | Not restarted or modified; it still serves the previous build until you restart it |

The live database itself was **not** migrated by the test run; the rehearsal used a copy.
On the next app start the real migration will run and a backup will be written first.

## 3. Test report

Commands: `pytest tests -q` in `backend/`, `npm test -- --run`, `npx tsc -b`,
`npm run build` in `frontend/`.

| Suite | Baseline before transformation | New | Total at delivery |
|---|---|---|---|
| Backend pytest | 120 passed, 1 skipped | 10 passed (`tests/test_platform.py`) | **130 passed, 1 skipped** |
| Frontend Vitest | 8 passed | 0 | **8 passed** |
| TypeScript `tsc -b` | clean | — | clean |
| Production build | 317.35 kB JS / 7.86 kB CSS | — | **395.4 kB JS / 8.4 kB CSS** |

- Failed: **0**. Skipped: **1** — `test_units` real-document extraction test, because the
  private source documents are not present in the repository (pre-existing skip).
- The new suite covers: workspace isolation and lifecycle safeguards; CSV preview/mapping/
  rejections/dedupe/freeze/immutability/export; JSON/JSONL/XLSX previews; seeded random and
  stratified and manual splits; deterministic evaluators including missing references and
  classification/token-F1; unscored exclusion; a mock end-to-end generic experiment
  (responses, dry-run `real_inference=false`, reveal, immutability, duplicate, human review,
  comparison, all 7 export formats); judge self-verification refusal; workspace analytics;
  idempotent migration and exactly one default education workspace.
- The suite is offline. Mock/dry-run responses are asserted as **not** real inference.
  No test claims real model performance.

### Verification that was not completed

- **Browser pointer testing of the redesigned UI was not completed.** The production build
  and TypeScript compile are clean and all 8 UI tests pass. An isolated server on port 8899
  returned HTTP 200 for the root and `/api/workspaces`, but the in-app browser navigation
  timed out after 15–30 s on two attempts (the browser reported a blank page). This is an
  environment limitation, not evidence that the page works visually. The isolated server
  and scratch tab were closed afterwards.
- The existing live app (port 8765) was deliberately not restarted or killed, so it still
  serves the pre-transformation bundle. Restart it to load the new backend and UI.

## 4. Constraints honoured

- No model was downloaded; no download/resource gate was bypassed.
- No model server was duplicated; the one-resident-model policy is intact.
- No untrusted/generated code was executed on the host (code tests report skipped).
- No credentials are exported; signed URL query strings are stripped.
- No external transmission without the existing consent path.
- No production data was fabricated; unavailable metrics remain unavailable.
- No file modified by a concurrent session was overwritten. Concurrent commits
  `05870e6`/`3b17c59` and untracked `datasets/claude_authored/*` were left alone.
- Database migration was rehearsed on a copy before being added; the live DB was not
  touched by tests.

## 5. Known limitations

1. **UI not manually exercised in a browser** this session (see above). Treat visual/layout
   polish as unverified.
2. **Workspace settings are not runtime settings.** Workspace JSON is stored, but providers,
   resource gates and generation defaults remain application-global.
3. **No dataset tags**; record search is text + split. **Bulk edit** exists in the API but
   not as a UI grid.
4. **Duplicate detection is import-time/content-hash**, with counts in stats; no dedicated
   post-import merge tool.
5. **Cancel is cooperative.** In-flight generation is not forcibly frozen; completed
   responses are retained and resume is gap-filling.
6. **No symbolic math evaluator**; numeric tolerance only. JSON-schema validation is a
   practical subset, not the full specification.
7. **No sandboxed code execution.** Programmatic code tests are explicitly skipped.
8. **GPU/VRAM and CPU utilisation are unavailable** from this runtime and are never
   estimated. Token streaming is not shown incrementally.
9. **Cost is only aggregated where the provider returns it** (Anthropic). Local inference
   has no invented cost; generic comparisons do not sum cost.
10. **Structured output** is validated when returned, but provider-level JSON mode is not
    uniformly enforced across every adapter.
11. **Rubric versioning** is recorded per evaluation (text + judge prompt version), but
    there is no independent rubric library/versioning UI.
12. **Large imports** are bounded, not streamed; oversized files are rejected rather than
    chunk-ingested.
13. **The live app must be restarted** before the new endpoints/UI are available at
    `http://127.0.0.1:8765`.

## 6. recommended next improvements

1. Restart the live app and manually exercise the new navigation, workspace switch, import
   wizard, split/freeze, experiment cancel/resume, human review and export formats in a
   browser; fix any layout issues found.
2. Add tag support and a bulk-edit grid; expose the existing bulk-update endpoint.
3. Add a post-import duplicate review/merge action and a dedicated rubric library with
   versions.
4. Move generation defaults, provider choice and judge consent into workspace settings
   while preserving global fallbacks.
5. Add token-level streaming and cancellation that aborts the in-flight HTTP request.
6. Add CPU/GPU/VRAM sampling where the runtime exposes it; keep the “unavailable” state for
   runtimes that do not.
7. Add a sandboxed code-test runner only if a safe, offline isolation mechanism is
   available; until then keep the explicit skip.
8. Add cost normalisation/aggregation for providers that report usage, with clear “unknown”
   for local models.
9. Expand classification/reporting tests with a real, if small, multi-model run on identical
   settings; record that it is a sample, not a stable ranking.
10. Consider a read-only public demo build; this remains a local-first application by
    design.

## 7. Files added or changed (summary)

- Backend: `eval_lab/api/platform.py`; `eval_lab/platform/{workspaces,dataset_service,
  importers,evaluators,generic_experiments,generic_scoring,reporting,exporting}.py`;
  migration 4 and models in `db.py`/`orm.py`; dispatch changes in
  `api/experiments.py`, `api/system.py`, `main.py`; `requirements.txt` optional
  `openpyxl`/`reportlab`.
- Frontend: `App.tsx`, `workspace.ts`, `styles.css`, `ui.test.tsx`; pages `Workspaces`,
  `Datasets`, `Experiments`, `ExperimentDetail`, `Comparisons`, `HumanReview`, `Analytics`,
  `Reports`; `Dashboard`/`History` kind-aware links; rebuilt `dist`.
- Tests: `backend/tests/test_platform.py` (10 tests).
- Docs: this report, audit, architecture, feature matrix, user guide; README/TESTING/
  IMPLEMENTATION_STATUS updated.

No commit or push was made as part of this work.
