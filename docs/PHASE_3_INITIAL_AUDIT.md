# Phase 3 initial audit

Recorded: 2026-12-11 17:50 local time (Windows 11). Method: read-only inspection; no
application start, process termination, migration or database write was performed before this
report.

## 1. Repository state

| Item | Value |
|---|---|
| Branch | `claude-generation` |
| HEAD | `e51d0f7` — Add Physics (43 + 39 + 21) and exam answering-technique (16) question sets |
| Working tree | 127 modified/renamed/untracked entries, including the `backend/eval_lab` rename and all platform/debranding work |
| Commit/push in this phase | none |
| Git history | latest commits add question sets; no platform commit exists yet |

The uncommitted work is the platform transformation and debranding. It was preserved exactly
as found; nothing was reset, stashed or committed.

Repository layout (top level): `backend/eval_lab` (FastAPI application), `frontend`
(React/TypeScript/Vite, prebuilt `dist/`), `data/` (live SQLite, models, logs, backups),
`docs/`, `scripts/`, `tools/llama.cpp`, `start.bat`, `run_tests.bat`, `reports/`.

Documents read for this audit: `PLATFORM_TRANSFORMATION_REPORT.md`,
`PLATFORM_ARCHITECTURE.md`, `PLATFORM_FEATURE_MATRIX.md`, `PLATFORM_USER_GUIDE.md`,
`DEBRANDING_AUDIT.md`, `DEBRANDING_REPORT.md`, `IMPLEMENTATION_STATUS.md`, `TESTING.md`.

## 2. Live installation and database

| Item | Value |
|---|---|
| Live database | `data/eval_lab.sqlite3` |
| Size / modified | 11,149,312 bytes / 2026-12-11 16:31:12 |
| SHA-256 | `89a8d80864f1d7929f79a94ed8be5918ae3404b47aec03dae65079b1740fa414` |
| WAL | `data/eval_lab.sqlite3-wal`, 807,552 bytes, modified 16:37:27, SHA-256 `4f87236fd3acd60342de2358db8836e187339c0942193db71e9f01e546519d20` |
| Schema | **5** (`schema_version` max = 5; `PRAGMA user_version` remains 0) |
| Integrity | `ok`; `PRAGMA foreign_key_check` returned 0 rows |
| Legacy database | `data/nexora_eval.sqlite3`, schema 4, 11,149,312 bytes, SHA-256 `cae11d56dbae10965b3ed7d418f928596d9ae16d29e6547a7a350514fada8b4e` |

The legacy file is still present and was not modified or deleted. The live database has a
non-empty WAL, so a plain file copy would not be a complete backup; Phase 1 therefore used the
SQLite backup API.

### Adoption status

Automatic adoption **has already occurred**. `data/logs/app.log` records, at local time
16:31:12:

```
Adopted existing database nexora_eval.sqlite3 into eval_lab.sqlite3 (the original file was left untouched)
Applying migration 5: neutral workspace, template and mode names
Startup: jobs recovered {'requeued': 0, 'interrupted': 0}; model files reconciled {'recovered': 0}
```

The adopted copy was created from the schema-4 legacy database and migration 5 was applied to
the copy. The legacy file remains at schema 4. Phase 2 therefore verifies the completed
transition rather than triggering a second migration.

## 3. Startup configuration

- Launcher: `start.bat` → `backend\.venv\Scripts\python.exe -m eval_lab`.
- `data/settings.json`: host `127.0.0.1`, port `8765`, `allow_lan: false`,
  `external_ai_enabled: false`, `local_permission_policy: "flag"`, OCR enabled.
- Model runtime: bundled `tools\llama.cpp\llama-server.exe`; one model is resident at a time.
- Document roots: `C:\Users\HomePC\Documents\OFFLINE AI BENCHMARK PLATFORM`.
- Data directory is the project `data/`; it is marked with `.eval-lab` so the scanner does not
  descend into it.

## 4. Processes, ports, background work

- No `python`, `pythonw` or `llama-server` process was running.
- No listener on port 8765 (or the earlier test ports 8877/8897/8899).
- No model server is running; the Qwen and SmolLM2 model files are present on disk with
  recorded SHA-256 values and `sha256_verified = true`.
- Latest job records are terminal: an experiment run completed at 14:35 UTC, a rejudge
  completed at 09:00 UTC, and older reference-generation jobs failed before this phase. No job
  was running.

## 5. Baseline record counts (live schema 5)

Counts include committed WAL content. Timestamps below are UTC; the audit was recorded at
~15:50 UTC.

| Category | Live | Legacy schema 4 |
|---|---:|---:|
| Questions | 1,215 | 1,215 |
| Documents / extracted pages | 32 / 3,285 | 32 / 3,285 |
| Reference answers / marking rubrics | 837 / 736 | 837 / 736 |
| Datasets / versions / records | 0 / 0 / 0 | 0 / 0 / 0 |
| Experiments / experiment-model links | 2 / 2 | 1 / 1 |
| Model configurations / model files | 2 / 2 | 2 / 2 |
| Model responses | 16 | 6 |
| Evaluation results | 20 | 10 |
| Criterion scores | 0 | 0 |
| Question review decisions | 11 | 11 |
| Benchmark suites / versions / questions | 3 / 4 / 36 | 2 / 3 / 26 |
| Workspaces | 1 | 1 |
| Prompt templates | 2 | 2 |
| Jobs | 12 | 11 |
| Audit records | 120 | 109 |
| Schema version rows | 5 | 4 |

Workspace: `Education Workspace` (`slug=education`, `kind=education`, default, not archived),
created by migration 4 and renamed/neutralised by migration 5.

Models: SmolLM2 135M Instruct Q4_K_M (105,454,432 bytes) and Qwen2.5 0.5B Instruct Q4_K_M
(491,400,032 bytes); both `test_prompt_ok`, both files present and hash-verified.

## 6. Explained count differences

The live database contains 1 experiment, 10 responses, 1 benchmark suite, 10 benchmark
questions, 10 evaluation results and 1 job more than the legacy baseline. These are **not
missing or duplicated legacy data**; they are legitimate post-adoption use recorded after
14:31 UTC:

| UTC time | Action |
|---|---|
| 14:33:35 | benchmark suite `questions` created (`bs_0444bdcaaba445449026`) |
| 14:34:04–14:34:50 | hidden-test reveal, repeated splits, publish of `bv_ecc52201abf2457191a2` |
| 14:35:23 | experiment `exp_5659fdb64bf746d0beed` created |
| 14:35:24–14:35:32 | 10 responses, all `runtime_failure` (model server unavailable) |
| 14:37:22–14:37:27 | two `response.inspect` audit entries |

ID-level comparison of every one of the 23 tables that have an `id` column found **0 legacy
IDs missing** from the live database. Table sets are identical (37 tables), and the only count
differences are the additive tables above plus `schema_version` 4 → 5.

## 7. Risks and constraints for the remaining phases

1. **Browser acceptance is still unverified.** The earlier in-app browser timeout must be
   investigated (host binding, port, routing, assets, console/network) rather than retried
   blindly. API-only evidence is not a substitute.
2. **The first real evaluation after adoption failed at runtime** (10/10
   `runtime_failure`). This is a preserved record of an unavailable model server, not a data
   loss; Phase 3 must confirm the model runtime starts and a new small evaluation succeeds.
3. **Only 10 of 1,215 questions are `APPROVED`**; 1,205 are `PENDING_REVIEW` and all 1,215 are
   `unverified`. Educational regression testing must not approve unreviewed outputs or weaken
   gates to create a benchmark.
4. **No general datasets exist yet** (0 datasets/records), so the general-purpose browser
   workflow must create and validate one.
5. **No independent frontend server** is configured: the backend serves the prebuilt
   `frontend/dist` bundle. Production-bundle freshness must be checked in Phase 3.
6. **Legacy compatibility code remains intentionally** (`NEXORA_DATA_DIR`, keyring service
   fallback, legacy header/localStorage keys, legacy DB filename). Phase 8 classifies it; it is
   not to be removed merely to reach zero matches.
7. The app log contains historical tracebacks from earlier sessions (including a
   reference-provider failure and an old exception rendering artifact). These predate Phase 3
   and are not evidence of current startup failure; current startup log lines are clean.

## 8. Readiness to proceed

The environment is safe to proceed: the live database is backed up and verified, no process
can be disrupted, the legacy file is intact, and all pre-migration rows are present in the live
database. Phase 1 evidence is stored in
`data/backups/phase3/eval_lab-live-schema5-20261211-174951.sqlite3` and
`data/backups/phase3/phase1_baseline.json`.
