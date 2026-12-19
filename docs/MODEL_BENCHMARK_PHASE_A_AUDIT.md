# Model Benchmark Phase A — Audit Before Change

Date: 2026-12-13
Scope: Five-subject benchmark datasets, subject benchmark selection, on-device model installation.

## 1. What already existed

The application already provided the machinery this phase needs, so no parallel benchmark system was
created:

| Capability | Existing implementation |
| --- | --- |
| Workspace-scoped datasets | `Dataset`, `DatasetVersion`, `DatasetRecord`; direct-ID routes enforce workspace ownership. |
| Version lifecycle | `draft` → `ready` → `frozen` → `retired`; frozen versions are immutable. |
| Record import | CSV/JSON/JSONL/XLSX mapping with rejected-row reporting and content hashes. |
| Reproducible splits | Seeded split assignment persisted per record (`train`, `dev`, `validation`, `test`). |
| Generic dataset experiments | Frozen version required, model selection, split, repeats, persistent jobs, immutable completed results. |
| Evaluators | `exact_match`, `normalized_match`, `contains`, `reference_tokens`, `numeric`, `json_schema`, `classification`, `judge`, `human`, `none`. |
| Per-record evaluation overrides | A record's `metadata.evaluation` is merged over the version/experiment evaluator. |
| Model Laboratory | GGUF import/registration, resumable HF/direct downloads, SHA-256 verification, llama.cpp runtime, load and smoke tests. |
| Exports | CSV/JSON result exports including latency, TTFT, tokens/s and peak RSS. |
| Android device testing | adb-based result import only; no Android application project. |

Existing educational content, workspaces, experiments and models were not deleted, overwritten or
migrated. The new work is additive.

## 2. Baseline environment

- App schema version 5; SQLite in WAL mode.
- Python 3.14.7 virtual environment at `backend/.venv`.
- Existing GGUF models: Qwen2.5 0.5B Instruct Q4_K_M and SmolLM2 135M Instruct Q4_K_M, both
  `test_prompt_ok`.
- llama.cpp server present at `tools/llama.cpp/llama-server.exe`.
- No Android project and no attached Android device (`adb devices` returned no devices).

## 3. Gaps found

1. No ZIMSEC-aligned, subject-partitioned dataset set existed with declared approval status.
2. Dataset freeze did not require human approval; any ready version could be frozen.
3. No subject-level selection screen (approved/pending counts, distributions, split counts, hashes,
   model selection and prior experiments in one place).
4. The dataset hash reported by the API was over the canonical stored record shape, while the build
   artifact's card hash was over flattened source rows. Both were valid but were not labelled, which
   made the values look inconsistent.
5. No documented criteria for which on-device models are officially available for download.

## 4. Decisions made

- **Additive subject layer.** Five datasets named `Nexora {Subject} Benchmark` live in a dedicated
  workspace. Subject routes resolve those datasets only; no existing dataset is renamed.
- **Approval gate.** A version may be frozen only when every record's `verification_status` is
  `approved_for_benchmarking`. Legacy datasets with no declared status keep the old behaviour.
- **Original questions only.** The 250 questions were authored for this evaluation. No ZIMSEC paper,
  textbook or third-party question bank was copied.
- **Hash labelling.** Cards and the manifest now report both:
  - `source_rows_sha256` — the flattened source-row artifact;
  - `canonical_dataset_sha256` — the exact payload used by `GET /api/subject-benchmarks`, which
    now matches the API value byte-for-byte.
- **Official repositories only.** Models without an official GGUF in their official repository are
  recorded as blocked rather than substituted with unofficial mirrors.

## 5. Constraints carried into implementation

- Human approval is not fabricated. All 250 records remain `automatically_checked` /
  `pending_human_review` until a human approves them.
- Unsupported capabilities (sandboxed code execution, Android deployment) are reported as skipped or
  pending, never as a score of zero or as verified.
- No existing model file is deleted or duplicated. Downloads use pinned revisions and verified
  SHA-256 values.
