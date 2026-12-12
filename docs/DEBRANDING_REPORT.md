# Debranding report

Date: 2026-12-11
Companion document: [DEBRANDING_AUDIT.md](DEBRANDING_AUDIT.md)

## 1. Outcome

The platform, application shell, reports, exports, startup output, configuration and active
documentation are now branded neutrally as **Eval Lab**. The education workspace keeps the
neutral term **Education Workspace**; educational workflows retain their existing behaviour,
files, database tables and API routes.

- Python package: `backend/nexora_eval` → `backend/eval_lab` (59 files, `git mv`).
- Data/config: `EVAL_DATA_DIR`, `EVAL_SECRET_*`, `eval-lab` keyring service, `.eval-lab`
  marker, `data/eval_lab.sqlite3`, `eval-lab-ui` frontend package.
- Collaboration/security: `X-Eval-Client` request header.
- Seed values: workspace `Education Workspace` (`education`/`education`), template
  `Study tutor (retrieval)`, mode `education_integrated`.
- No API path, table, column, model class or public route was renamed.

## 2. What changed

| Area | Change |
|---|---|
| Backend modules | Package renamed and every import, script and test updated. |
| Configuration | Neutral env vars and paths; legacy values read as fallbacks (see §3). |
| Database | Migration 5 neutralizes branding-only values; legacy DB filename adopted on first start. |
| Reports/exports | Markdown, HTML, JSON and CSV headers now say Eval Lab; verified on an isolated copy. |
| UI | Browser title, sidebar brand, nav group (`Education tools`), workspace type/labels, evaluation hints, device testing labels and benchmark examples neutralized. |
| Docs | README, architecture, platform architecture, user guide, feature matrix, testing, implementation status/roadmap/report, model laboratory and device testing updated. FastAPI docs title is `Eval Lab`. |
| Build | `frontend/dist` rebuilt from the neutral sources. |

### Renamed identifiers (complete list)

| Kind | New value |
|---|---|
| Python package / CLI | `eval_lab` / `python -m eval_lab` |
| Data env var | `EVAL_DATA_DIR` |
| Secret env prefix | `EVAL_SECRET_*` |
| Keyring service | `eval-lab` |
| CSRF header | `X-Eval-Client` |
| Browser storage key | `eval-lab.activeWorkspace` |
| Browser event | `eval-lab-workspace-change` |
| Project marker | `.eval-lab` |
| Database | `data/eval_lab.sqlite3` |
| Backup prefix | `eval_lab-v*`, `eval_lab-manual-*` |
| Frontend package | `eval-lab-ui` |
| Workspace kind/slug/name | `education` / `education` / `Education Workspace` |
| Integrated template mode | `education_integrated` |
| Integrated template | `Study tutor (retrieval)` |
| Dataset export base name | `education_dataset` |

## 3. Compatibility layer and removal plan

| Shim | Behaviour | Remove when |
|---|---|---|
| `NEXORA_DATA_DIR` | Read if `EVAL_DATA_DIR` is unset. | All launch environments use the new variable. |
| `NEXORA_SECRET_*` | Read after the new env prefix. | Secrets have been re-exported under the new prefix. |
| Keyring `nexora-eval-lab` | Read and copied to `eval-lab` on first read; old entry deleted on set/delete. | No pre-rename installation remains. |
| `X-Nexora-Client` | Accepted if `X-Eval-Client` is absent. | Cached browser bundles have refreshed (one release). |
| `nexora.activeWorkspace` | Read and migrated to the new key, then removed. | One release after the rename. |
| Workspace kind `nexora` | Normalized to `education` on read/create; migration 5 rewrites stored rows. | No schema-4 databases remain. |
| Mode `nexora_integrated` | Normalized by the API; migration 5 rewrites stored rows. | No schema-4 databases remain. |
| DB `nexora_eval.sqlite3` | Copied into `eval_lab.sqlite3` with SQLite's backup API; original untouched. | All installations have started the renamed build at least once. |
| `NexoraBench` logcat tag | Kept as an external contract with the companion Android app. | The companion app is renamed and field devices are updated. |

Migrations are append-only; migration 5 remains in the registry permanently.

## 4. Database migration

No live data was modified during development. Migrations were rehearsed on isolated copies.

### Legacy filename adoption + schema 3 → 5

- Source: `data/backups/acceptance_20261211-post-transformation/nexora_eval_live_snapshot.sqlite3`
- Isolated dir: `data/debranding_migration_copy/`
- Source SHA-256: `a0e1406f…c0313c99`; source left byte-for-byte in place.
- Migration log: `Adopted existing database nexora_eval.sqlite3 into eval_lab.sqlite3 (the original file was left untouched)`.
- Result: schema **5**; one workspace `Education Workspace` / `education` / `education`;
  templates `Standard exam answer` + `Study tutor (retrieval)` v2; 1215 questions,
  1 experiment, 2 benchmark suites, 0 datasets; `PRAGMA foreign_key_check` empty.
- Pre-migration backup: `data/debranding_migration_copy/backups/eval_lab-v3-20261211-131406.sqlite3`.

### Schema 4 → 5 (real transformed database copy)

- Source: `data/acceptance_20261211-post-transformation/nexora_eval.sqlite3` (schema 4)
- Isolated dir: `data/debranding_migration_copy_v4/`
- Result: schema **5**, neutral workspace/template/mode, 1215 questions and 1 experiment
  preserved, FK check empty.
- Auto backup: `data/debranding_migration_copy_v4/backups/eval_lab-v4-20261211-133824.sqlite3`.
- Legacy source remaining in the isolated dir still has **no** branding rewrite applied.

### Remaining database references

After migration, a scan of all text columns found branding only in:

- `model_files.path`, `experiment_models.runtime_info`, `jobs.result/error`,
  `audit_records.details` — absolute filesystem paths that are execution provenance;
- `extracted_pages.text` — the word "inexorable" (false positive).

These are historical values, not display names, and were intentionally not rewritten.

## 5. Verification

| Check | Command | Result |
|---|---|---|
| Backend suite | `./.venv/Scripts/python.exe -m pytest tests -q` | **132 passed, 1 skipped** (87.89 s) |
| New compatibility tests | `pytest tests/test_platform.py -k 'legacy_database or migration_5'` | **2 passed** |
| Frontend suite | `npm test` | **8 passed** (1 file) |
| TypeScript + production build | `npm run build` | **passed**; 57 modules; `dist/index.html` title `Eval Lab` |
| Startup on migrated copy | `python -m eval_lab --port 8897 --no-browser` | `/api/system/status` → `schema_version: 5`; `/api/workspaces` → `Education Workspace`; `/` title `Eval Lab` |
| CSRF compatibility | POST without header / `X-Nexora-Client` / `X-Eval-Client` | `403` / `422` (accepted, invalid body) / `422` (accepted) |
| Legacy env fallbacks | `NEXORA_DATA_DIR`, `NEXORA_SECRET_LEGACY_TEST` | resolved to the supplied directory and secret |
| Benchmark CSV export | `GET /api/experiments/{id}/export.csv` | valid header/rows, no branding |
| Benchmark JSON export | `GET /api/experiments/{id}/export.json` | `{summary, responses}` |
| HTML report export | `GET /api/experiments/{id}/export.html` | title `… — Eval Lab report` |
| Repository search | `rg -i nexora` (excluding vendor/dist/data/venv) | only documented compatibility/historical references remain |

The isolated server started for verification was stopped immediately after the checks. The
user's live instance on port 8765 was not restarted, stopped or modified.

## 6. Remaining occurrences and rationale

| Location | Reason retained |
|---|---|
| `backend/eval_lab/config.py`, `secrets.py`, `main.py`, `db.py`, `platform/workspaces.py`, `api/experiments.py` | Legacy env/keyring/header/DB/kind/mode compatibility. |
| `backend/eval_lab/devices/adb.py` | `NexoraBench` external logcat tag. |
| `backend/tests/test_platform.py` | Fixtures that prove migration 5 removes legacy values. |
| `frontend/src/workspace.ts` and built bundle | Legacy browser-key read/migration. |
| `docs/DEVICE_TESTING.md`, `docs/PLATFORM_ARCHITECTURE.md`, `docs/PLATFORM_USER_GUIDE.md` | Explain the external tag and upgrade compatibility. |
| `docs/real_inference_results.json` | Absolute path in historical evidence. |
| `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md` | Historical generated artifact from the pre-rename build. |
| Database path columns | Execution provenance (see §4). |
| `docs/DEBRANDING_AUDIT.md`, this report | Document the old name intentionally. |

No active UI label, page title, navigation item, export header, startup banner, API title,
config key, package name or new database row uses the old brand.

## 7. Rollback

1. Stop the renamed app.
2. Restore the pre-migration backup (`data/backups/eval_lab-v4-*.sqlite3` or the automatic
   backup named in §4) over `data/eval_lab.sqlite3`. The original
   `data/nexora_eval.sqlite3` was never modified or deleted.
3. Revert code from the working tree/repository revision. Git history was not rewritten and
   no commit or push was made.

Migration 5 does not alter user content, so restoring the schema-4 backup is sufficient to
return to the previous branding if required.

## 8. Limitations

- Browser-level visual verification was **not** repeated. The in-app browser in this
  environment previously failed to load even local pages; API/startup/export checks and the
  frontend unit suite were used instead. This report does not claim browser acceptance.
- The live process started before the rename may still hold old modules in memory. Restart
  it at a convenient time to run the renamed code and apply adoption/migration 5 to the live
  data; this was intentionally not done without approval.
- No models were downloaded and no external provider was called.
- No commit or push was performed.
