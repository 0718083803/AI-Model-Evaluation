# Live migration report

Recorded: 2026-12-11 17:55 local time. This report verifies the database transition that the
application already performed when the renamed `eval_lab` package first started. No second
migration was triggered against the live database.

## 1. Outcome

**The live installation was adopted and migrated successfully.**

- Legacy schema-4 database: `data/nexora_eval.sqlite3` (untouched, still schema 4).
- New live database: `data/eval_lab.sqlite3` (schema 5 with its WAL applied).
- Adoption was a copy through the SQLite backup API; the original filename was not moved,
  renamed or deleted.
- Migration 5 (`neutral workspace, template and mode names`) ran once against the copy.
- No migration error occurred. Startup continued and served the application.

Log evidence (`data/logs/app.log`, local time 2026-12-11 16:31:12):

```
Adopted existing database nexora_eval.sqlite3 into eval_lab.sqlite3 (the original file was left untouched)
Applying migration 5: neutral workspace, template and mode names
Startup: jobs recovered {'requeued': 0, 'interrupted': 0}; model files reconciled {'recovered': 0}
```

## 2. Backups

| Backup | Purpose | Schema | Size | SHA-256 | Verification |
|---|---|---|---:|---|---|
| `data/backups/eval_lab-v4-20261211-143112.sqlite3` | Automatic pre-migration backup | 4 | 11,149,312 | `89a8d80864f1d7929f79a94ed8be5918ae3404b47aec03dae65079b1740fa414` | `integrity_check=ok`, 0 FK violations, counts = legacy baseline |
| `data/backups/phase3/eval_lab-live-schema5-20261211-174951.sqlite3` | Phase 1 verified backup of the post-migration live database, including WAL | 5 | 11,198,464 | `6967ee8696b0b509bca6c65b75fcc7963ca2c28ee443955410502d6862071230` | `integrity_check=ok`, 0 FK violations, table counts identical to live |

The automatic pre-migration backup is byte-identical to the current `eval_lab.sqlite3` main
file. This is expected: SQLite is in WAL mode, the migration’s pages and all activity after
14:31 UTC are still in `eval_lab.sqlite3-wal` (807,552 bytes), and the main file has not yet
been checkpointed. A plain file copy of the main file would therefore be schema 4 and would
miss the migration and post-adoption activity. The Phase 1 backup was taken through the SQLite
backup API and is the authoritative post-migration snapshot.

Evidence file: `data/backups/phase3/phase1_baseline.json`.

## 3. Migration path

| Step | Result |
|---|---|
| 1. Application start with renamed package | `eval_lab.db` opened its target path |
| 2. Target missing, legacy present | Legacy file copied to `data/eval_lab.sqlite3` |
| 3. Legacy file handling | Left in place, unmodified |
| 4. Pending migrations detected | Migration 5 applied |
| 5. Schema version | 4 → 5; history rows 1–5 present |
| 6. Startup jobs | 0 requeued, 0 interrupted |
| 7. Model reconciliation | 0 recovered; both model files already registered |
| 8. Application served | Backend started; post-migration UI/API activity recorded |

Migration history now present: 1 initial schema, 2 free local model generation, 3 per-response
acceptance evidence, 4 workspaces/universal datasets/generic experiments, 5 neutral names.
The earlier Phase 2 rehearsal (schema 3 → 5 and schema 4 → 5 on isolated copies) already
verified idempotence, 37 tables, zero FK violations and exactly one default education
workspace; this live run matches that result.

## 4. Data preservation

WAL-inclusive live counts versus the pre-migration legacy baseline:

| Table | Legacy (schema 4) | Live (schema 5) | Difference |
|---|---:|---:|---|
| `questions` | 1,215 | 1,215 | 0 |
| `documents` | 32 | 32 | 0 |
| `extracted_pages` | 3,285 | 3,285 | 0 |
| `reference_answers` | 837 | 837 | 0 |
| `marking_rubrics` | 736 | 736 | 0 |
| `document_provenance` | 32 | 32 | 0 |
| `document_classifications` | 33 | 33 | 0 |
| `review_decisions` | 11 | 11 | 0 |
| `datasets` / `dataset_versions` / `dataset_records` | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| `experiments` | 1 | 2 | +1 post-adoption |
| `experiment_models` | 1 | 2 | +1 post-adoption |
| `model_responses` | 6 | 16 | +10 post-adoption |
| `evaluation_results` | 10 | 20 | +10 post-adoption |
| `benchmark_suites` | 2 | 3 | +1 post-adoption |
| `benchmark_versions` | 3 | 4 | +1 post-adoption |
| `benchmark_questions` | 26 | 36 | +10 post-adoption |
| `workspaces` | 1 | 1 | 0 |
| `models` | 2 | 2 | 0 |
| `model_files` | 2 | 2 | 0 |
| `prompt_templates` | 2 | 2 | 0 |
| `jobs` | 11 | 12 | +1 post-adoption |
| `audit_records` | 109 | 120 | +11 post-adoption |
| `schema_version` | 4 | 5 | +1 migration |

**ID preservation:** every one of the 23 tables with an `id` column was compared. All legacy
IDs exist in the live database; **0 missing**. The live database has 37 tables, the same set
as the legacy database.

### Post-adoption additions are explained

The additions are not migration artifacts. They were created by normal application use after
the migration, as recorded in the live audit table:

- 14:33:35 UTC — benchmark suite `questions` created.
- 14:34:04–14:34:50 UTC — hidden-test reveal, five split operations, version publish.
- 14:35:23 UTC — experiment `exp_5659fdb64bf746d0beed` created.
- 14:35:24–14:35:32 UTC — 10 responses recorded as `runtime_failure` because the model server
  was not available.
- 14:37:22–14:37:27 UTC — two response inspections.

No legacy experiment, response, evaluation, suite, question, review or document was replaced
or removed. The pre-existing successful experiment `exp_253b963ce2984dcda9cd` and its six
responses remain byte-for-byte present by ID.

## 5. Integrity and relationships

| Check | Live | Verified backup |
|---|---|---|
| `PRAGMA integrity_check` | `ok` | `ok` |
| `PRAGMA foreign_key_check` | 0 rows | 0 rows |
| Table set | 37 tables | 37 tables |
| Table counts equal live | — | yes |
| Legacy file checksum unchanged | `cae11d56dbae10965b3ed7d418f928596d9ae16d29e6547a7a350514fada8b4e` | — |

Relationships verified present: question → document/marking rubric/reference answer,
benchmark suite → version → question, experiment → experiment model → model response →
evaluation result, workspace → experiment/benchmark, and review decision → question. Foreign
keys are clean.

## 6. Discrepancies

None attributable to migration. The only count differences are the documented post-adoption
activity. The failed 14:35 experiment is retained as a truthful `completed_with_failures`
record with ten `runtime_failure` responses; it was not edited or deleted.

## 7. Conclusion

The live migration is accepted. The new database is complete (schema 5 plus WAL), every
legacy row is preserved, relationships and foreign keys are intact, the legacy file is
untouched, and the application started normally afterwards. Phase 3 will now verify the
current startup, serving, API and browser behaviour independently of this historical log.
