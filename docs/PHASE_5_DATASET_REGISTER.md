# Phase 5 Dataset Register

Date: 2026-12-12
Scope: datasets and versions created for the internal Phase 5 pilot
Permission position: all pilot data was authored for this phase; no third-party or
uncertain-permission educational material was used.

## 1. Workspaces

| Workspace | ID | Kind | Purpose |
|---|---|---|---|
| Phase 5 General QA Pilot | `ws_cdedefc4d91a43ebaae7` | general | General-fact QA workflow and real local-model spot check |
| Phase 5 Education Pilot | `ws_780da01d7cec4af281b6` | education | Original Biology QA workflow and provider-failure path |

Both workspaces were created by the pilot. The seeded education workspace and its 32 documents were
not used for pilot data.

## 2. Registered datasets and versions

| Dataset | ID | Version | Records | Splits | Status | Use |
|---|---|---|---|---|---|---|
| General Knowledge QA — Synthetic v1 | `ds_40565896b0c24f0e92a6` | v1 `dsv_80a371c7d0544e59a37d` | 10 | train 8 / validation 1 / test 1 | frozen | General QA dry-run experiment |
| General Knowledge QA — Synthetic v1 | same | v2 `dsv_0b6269b9956f4bc9a84f` | 11 | train 8 / validation 2 / test 1 | frozen | Versioning demonstration; not run |
| Biology QA — Original Synthetic v1 | `ds_d7881cb039c540e8991d` | v1 `dsv_cd2d7c30d41345d1a4cd` | 8 | train 6 / validation 1 / test 1 | frozen | Education dry-run experiment |
| Failure path probe — synthetic | `ds_6322517c35e940979c71` | v1 `dsv_7f5de701f3f84b7cae19` | 1 | train 1 | frozen | Provider-failure recording test |
| Real Inference Spot Check - Synthetic v1 | `ds_c4acc65bf35043beb186` | v1 `dsv_700c0bcf791b4e17a535` | 1 | train 1 | frozen | One-question real SmolLM2 check |

All versions use a seeded random split (seed 1234, ratios 0.7 / 0.15 / 0.15). Splits were assigned
before freeze; frozen versions are immutable. The experiments ran with `split = all` because the
pilot datasets are tiny and the purpose was workflow verification, not benchmark representativeness.

## 3. Source files, integrity and provenance

| Source | Bytes | SHA-256 | Imported snapshot |
|---|---|---|---|
| `data/phase5-evidence/general_qa.csv` (canonical local file) | 707 | `bec10f99798cd6007ddca95c410d7b7da8f702497ab9e32ec744e0bfc14e1f82` | — |
| General QA v1 import | 696 | `46e73fb09a65b9f4a800b9ab83955c24cdbf319101c5373ea5bd1f439a402086` | 10 rows |
| General QA v2 import | 787 | `7cdde307562d1c40fad204ef17d07d2c4408d371f85a4ac74b0c96c229268d4e` | 11 rows; v2 adds one water-boiling-point fact |
| `data/phase5-evidence/education_biology.csv` (canonical local file) | 920 | `84a39f1642fee98528c4324faf04d20b5f641cd82a185f7e323755ce77d159e6` | — |
| Biology QA v1 import | 911 | `129abd1b35aa93e56341dab69dbff78e160d175398155e57d5275ea7a6ee30d1` | 8 rows |
| Failure probe import | 78 | `f862a061b27e1c9710a14a59e03638fbd343a6eb36f9dd8e98d4cc3c0f07ef74` | 1 row |
| Real-inference spot check import | 94 | `8e69959f6b4889a48b094f137fde9d7ce1d6ffd5fe34ed034c197df509a31aaf` | 1 row |

The canonical file hashes and the imported snapshot hashes differ for the two CSV sources because
the importer's stored snapshot used normalized line endings / a different serialization. Both are
recorded so a reviewer can reproduce the import from the canonical file and compare the stored
snapshot. The version's `source` metadata in the database carries the imported snapshot hash.

## 4. Content and permission notes

### General Knowledge QA — Synthetic v1

Ten short public-domain facts (capital of France, planets, arithmetic, photosynthesis, chemistry,
geography, physics, literature). Added v2 row: boiling point of water. No personal data. The facts
are common knowledge and not a reproduction of a protected question bank. Authored for this pilot.

### Biology QA — Original Synthetic v1

Eight original lower-secondary Biology/Physics/Mathematics questions written for the pilot. No
ZIMSEC, textbook or past-paper wording was copied. Answers are short reference answers. No diagrams,
tables, scans or student responses. Permission: original pilot material.

### Failure path probe — synthetic

One trivial question used only to exercise a local provider that is deliberately unreachable
(`http://127.0.0.1:9/v1`). No external network call. Retained because it supports the failure-path
experiment evidence.

### Real Inference Spot Check - Synthetic v1

One trivial question ("What is the capital of France?"). Used to prove one real local GGUF
inference, not to measure model quality. Retained as evidence.

## 5. Data that was rejected or removed

- A "Rejected rows probe" import (one row without a reference answer) returned HTTP 200 with
  `imported: 0, rejected: 1` and created an empty dataset `ds_fa5544c89c8b4a818656`. Because it had
  no records and no experiment references, the operator deleted that empty dataset. This behaviour
  is recorded as issue PX5-01.
- The temporary external-provider probe was deleted after the consent test; no content was sent.
- No other pilot dataset, version, response or evaluation was deleted.

## 6. Retention and handling

- The live database is at `data/eval_lab.sqlite3` (SQLite WAL). Pilot data is additive and can be
  identified by the two workspace IDs above.
- Pre-pilot backup: `data/backups/phase5/eval_lab-pre-phase5-20261212-201358.sqlite3`.
- Post-pilot backup: `data/backups/eval_lab-manual-20261212-183756.sqlite3`.
- Source CSVs, export files and evidence JSON are under `data/phase5-evidence/` (git-ignored).
- The pilot data is suitable for internal verification only; it is not a representative benchmark
  and must not be presented as evidence of model capability.
- To remove the pilot later, archive or delete the two workspaces through the application after
  exporting any evidence that must be kept. Do not delete the default education workspace.

## 7. Register conclusion

All pilot data has a recorded origin, hash, record count, split and permission rationale. No
uncertain-permission educational material was used and no existing user dataset was modified.
