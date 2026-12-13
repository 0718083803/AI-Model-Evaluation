# Phase 7 Pilot Environment Check

Date: 2026-12-13
Status: **Stage A complete.** No migration, commit, push, reset or data deletion was performed.

## 1. Repository state

| Item | Observed |
|---|---|
| Branch | `claude-generation` |
| HEAD | `ff61ec2` — "Transform the benchmark tool into Eval Lab and complete Phase 4 hardening" |
| Phase 5/6 work | Still present as uncommitted modifications and untracked files |
| Commit/push | None performed in Phase 7 |
| Application version | `0.1.0` |
| Schema | 5 |

The working tree contains the Phase 7 baseline exactly as left by Phase 6: modified backend
evaluator/import/review/scoring files, modified frontend pages and build output, the new evaluator
reliability suite, and the Phase 5/6 documentation. Nothing was reset, discarded or cleaned.

## 2. Running application

| Check | Result |
|---|---|
| Address | `http://127.0.0.1:8765` (loopback) |
| `GET /api/health` | `{"ok":true,"version":"0.1.0","schema_version":5}` |
| Data directory | `.../Nexora-Eval-Lab/data` |
| Loaded model | none (`loaded_model: null`) |
| External AI | disabled |
| Judge configured | no |
| Active jobs | 0 |
| Running experiments | 0 |
| OCR | unavailable (Tesseract not found) |
| RAM | 7,400 MB total, 962 MB available |
| Models disk free | 1,841 MB |

The live service is healthy and idle. No external service is configured or enabled.

## 3. Frontend build

- Served `index.html` references `/assets/index-BOQw4zUv.js`.
- Bundle exists at 405,450 bytes; stylesheet `/assets/index-BQ1PwjF6.css`.
- The previous hashed bundle `index-_on_TXao.js` is removed by the Phase 6 production build.
- The served document title is `Eval Lab`.

## 4. Database

| Check | Result |
|---|---|
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | 0 rows |
| Schema version | 5 |
| Documents | 32 (30 pending, 2 approved) |
| Benchmark suites / published versions | 4 / 4 |
| Questions | 1,215 total, 10 approved |
| Completed experiments | 9 |
| Running experiments / active jobs | 0 / 0 |

No migration was run. The live database file was not modified during this check.

## 5. Verified backups

| Backup | Size | SHA-256 | Integrity / FK / schema |
|---|---:|---|---|
| `data/backups/phase6/eval_lab-pre-phase6-20261212-214637.sqlite3` | 11,362,304 B | `3e5685234c7a10264a3f721cc336506b121400e4b8c99e1a5c4b2a821f9c5d98` | ok / 0 / 5 |
| `data/backups/phase6/eval_lab-post-preparation-20261212-215649.sqlite3` | 11,374,592 B | `4404b91a763fb368619cf12fb371ede870e1233e9b3d7728d913ee7f39a223f6` | ok / 0 / 5 |

The post-preparation backup is the latest Phase 6 baseline. A fresh pre-session backup must still be
taken immediately before each Phase 7 participant session.

## 6. Prepared pilot assets

| Study | Workspace | Dataset | Frozen version | Records / splits |
|---|---|---|---:|---|
| General | `Phase 6 General Pilot` — `ws_63ef844f4cc847dea424` | `Phase 6 General Pilot QA` — `ds_d18047f4e30241d982d1` | `dsv_1c1373d5f54b458f8c57` | 10 total: train 6, dev 2, test 2 |
| Education | `Phase 6 Education Pilot` — `ws_a8e0edc5e7a1454f8d76` | `Phase 6 Education Pilot Science` — `ds_c9f6697201b94ca0b806` | `dsv_e2876c7cc727472fa230` | 8 total: train 5, dev 1, test 2 |

Both versions are `frozen`. Source files and hashes match the Phase 6 protocols:

- `data/phase6-evidence/general_pilot.csv` —
  `a9c125a315d29749b223929ebd225af7bfd2ab4a5fd6769bdeb22384461490a5`
- `data/phase6-evidence/education_pilot.csv` —
  `fa97fd80dd73b5935f30539358f704370949488fa3294c5bf5f4e2649fa0d8e4`

## 7. Models available for the protocol

- `Phase 3 Dry Run` (`mock`) — the labelled dry-run model specified by both protocols; no real
  inference and not model performance.
- SmolLM2 135M and Qwen2.5 0.5B are installed and verified but not loaded.
- No model was downloaded, loaded or unloaded in Phase 7.
- The pilot protocols do not require real inference. The RAM gate is not bypassed.

## 8. Environment verdict

**The environment is ready for supervised participant sessions.** The application, build, database,
backups, frozen datasets and source hashes are all verified. The only outstanding requirement is an
approved participant and a scheduled session; no participant has been recruited or contacted.
