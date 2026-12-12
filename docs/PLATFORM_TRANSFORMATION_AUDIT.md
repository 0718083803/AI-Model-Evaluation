# Platform transformation — code audit

Date: 2026-12-11. Scope: the repository at HEAD `05870e6` (plus concurrent
`3b17c59`), before the general-purpose platform changes described in
[PLATFORM_TRANSFORMATION_REPORT.md](PLATFORM_TRANSFORMATION_REPORT.md).

This audit records what the code actually did at the start of the transformation, where
the specification and the code disagreed, and which paths were treated as protected
education workspace behaviour.

## What existed

| Layer | Reality in code |
|---|---|
| Runtime | FastAPI app served by `eval_lab.main`; React SPA pre-built in `frontend/dist`; local SQLite with WAL; no cloud dependency. |
| Data model | BenchmarkSuites → versions → questions; Experiment → ExperimentModel → ModelResponse → EvaluationResult/CriterionScore. All scoring assumes a benchmark question with reference marks. |
| Evaluation | MCQ/numeric deterministic graders, rubric criteria, a `judge-v1` external judge, human adjudication. Results and exports read only the benchmark tables. |
| Datasets | "Dataset Studio" meant document/paper extraction and approved questions. There was no generic imported dataset, no schema, no record table, no version split manager independent of benchmarks. |
| Models | Local GGUF import/download, bundled llama.cpp, Ollama, OpenAI-compatible and Anthropic providers. One-resident-model policy and memory/disk gates enforced in the provider/job layer. |
| Jobs | Persistent, resumable job runner with `@handler`, resource keys, cooperative cancellation and startup recovery. |
| UI | Single navigational surface for the education workflow (documents, dataset, benchmarks, models, evaluation, results). No workspaces, no model comparison page, no generic experiment list. |
| Security | Loopback host guard, `X-Eval-Client` CSRF header, credential storage, export redaction, permission/provenance records. |

## Gaps against the specification

1. **No workspace concept.** Every dataset, benchmark, experiment and result was global.
   Isolation, duplication and safe deletion could not be expressed.
2. **No universal dataset layer.** Import existed only as document extraction; there was
   no CSV/JSON/JSONL/XLSX upload, field mapping, validation report, versioned splits or
   record browser.
3. **No pluggable evaluation engine.** Evaluation was hard-wired to benchmark questions
   and their marking scheme. Classification metrics, JSON-schema checks, lexical overlap,
   numeric tolerance and programmatic tests did not exist as selectable methods.
4. **No generic response/evaluation store.** `ModelResponse` is keyed to benchmark
   questions; storing arbitrary task responses there would have corrupted the education data
   model and its exports.
5. **No model comparison workflow.** Results pages compared models inside one benchmark
   experiment only.
6. **No experiment lifecycle controls for the generic path.** No pause/cancel/resume from
   the UI, no immutability rule for completed runs, no duplicate/re-run distinction.
7. **Reporting was education-shaped.** Markdown/CSV/JSON existed; PDF/XLSX were absent, and
   exports could not describe a general task type, evaluator or unscored rate.

## Constraints that shaped the implementation

- **The education workspace must keep working.** Its tables, routes, pages, graders, judge, human review,
  exports and the Qwen smoke history are protected. No existing column was renamed or
  removed.
- **Additive migration only.** The new model is added beside the old one; benchmark
  experiments continue to write `ModelResponse`/`EvaluationResult`, generic experiments
  write new tables.
- **No fabrication.** Unavailable metrics (GPU/VRAM, cost for local models) stay
  unavailable. Code execution is not performed on the host. Dry-run/mock responses are
  marked `real_inference=false`.
- **No resource bypass.** The existing one-model policy, memory check, disk check and
  safe unload remain the only way to load a model.
- **Concurrent sessions.** Work from another session (`05870e6`, `3b17c59`, Claude-authored
  question sets) was inspected, not modified. The live instance on port 8765 was not
  restarted or killed.

## Decisions taken

| Decision | Reason |
|---|---|
| New tables `Workspace`, `Dataset`, `DatasetVersion`, `DatasetRecord`, `DatasetImport`, `GenericResponse`, `GenericEvaluation`; new nullable columns on `Experiment` (`workspace_id`, `dataset_version_id`, `task_type`, `evaluation_config`) and `BenchmarkSuite` (`workspace_id`). | Preserves legacy rows and lets one Experiment table serve both kinds, with generic rows dispatched by `dataset_version_id`. |
| A seeded, undeletable `education` workspace owns all pre-existing records. | Backward compatibility without rewriting relationships; existing rows are back-filled to it. |
| Import parsing in the service layer with stdlib CSV/JSON/JSONL and optional `openpyxl`; limits 10 MB, 50k rows, 100k chars/cell. | Offline-first, no new mandatory dependency, bounded memory. |
| Evaluators implement a common `Verdict`; unscored outcomes are excluded from denominators. | Required honesty rule: never convert failure to zero. |
| Blind reveal is a request-scoped flag plus an audit entry; model identity is resolved at read time from the stored snapshot. | Keeps stored results immutable while allowing audited reveal. |
| Provider differences are recorded as snapshot fields (`runtime`, `quantization`, `parameter_count`, `is_dry_run`) and surfaced as non-comparability notes. | No invented equivalence. |

## Verification performed during the audit

- Full baseline suite before changes: **120 passed, 1 skipped**.
- Migration rehearsal on a copy of the live database: schema version 3 → 4, 37 tables,
  legacy row counts unchanged, no foreign-key violations.
- Frontend baseline: 8 tests, `tsc -b` clean.

## Audit conclusion

The specification could be met additively: a workspace/dataset/generic-experiment layer
around the existing engine, with the education path untouched. That is the architecture that
was implemented and is described in [PLATFORM_ARCHITECTURE.md](PLATFORM_ARCHITECTURE.md).
