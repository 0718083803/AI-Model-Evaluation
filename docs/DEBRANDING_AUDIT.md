# Debranding audit

Date: 2026-12-11
Scope: every tracked and working-tree source, test, script, configuration, documentation, UI
and database artifact in this repository. Case-insensitive search for `nexora` and related
identifiers.

## 1. Method

```text
rg -i "nexora" .                          # working tree
git grep -i -c "nexora" HEAD -- .         # committed baseline, excluding .venv/node_modules/dist/data
```

Generated/vendor directories were searched separately rather than treated as source:
`frontend/dist` (built output), `data/` (SQLite, logs, models, backups) and the Python
virtual environment. The live database was inspected read-only; migration tests ran on an
isolated copy (see DEBRANDING_REPORT.md).

Baseline result: **321 matching lines in 59 tracked files**, plus occurrences in the
then-uncommitted platform files (`backend/eval_lab/platform/*`, `backend/eval_lab/api/platform.py`,
`tests/test_platform.py`, `docs/PLATFORM_*.md`, `frontend/src/pages/{Workspaces,Experiments,
Datasets,Analytics,Comparisons,ExperimentDetail,HumanReview,Reports}.tsx`, `frontend/src/workspace.ts`).

### False positives excluded from replacement

| Location | Text | Why not branding |
|---|---|---|
| `data/*` → `extracted_pages.text` | `inexorable` | Ordinary English word; substring match only. |
| `docs/real_inference_results.json` | absolute project path containing the old folder name | Immutable evidence of a historical run; changing it would falsify provenance. |
| `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md` | generated-by lines from the pre-rename build | Historical generated artifact; retained and documented. |
| `backend/eval_lab/devices/adb.py`, `docs/DEVICE_TESTING.md` | `NexoraBench` logcat tag | External contract with the currently shipped companion Android app. |

## 2. Occurrence inventory (committed baseline)

Counts are matching lines per file at the pre-change commit. "Package" means the occurrence
was the `nexora_eval` Python package path/import; "UI/docs" means user-visible wording;
"fixture" means test environment/header constants; "historical" means retained evidence.

| File | Lines | Purpose | Disposition |
|---|---:|---|---|
| `.gitignore` | 1 | old marker filename | replaced with `.eval-lab` |
| `README.md` | 3 | title, product/workspace wording, nav group | neutralized |
| `backend/nexora_eval/__init__.py` | 1 | package docstring | renamed package, neutral |
| `backend/nexora_eval/__main__.py` | 3 | CLI description/startup banner | neutralized |
| `backend/nexora_eval/api/devices.py` | 2 | comments about companion app | neutralized wording |
| `backend/nexora_eval/api/experiments.py` | 2 | mode validation/comment | neutral mode + legacy acceptance |
| `backend/nexora_eval/api/questions.py` | 1 | export filename | `education_dataset` |
| `backend/nexora_eval/config.py` | 3 | marker, data env var, package docstring | `EVAL_DATA_DIR`, `.eval-lab`, legacy fallback |
| `backend/nexora_eval/db.py` | 3 | DB filename, seed comment/values | new filename + migration 5 + legacy adoption |
| `backend/nexora_eval/devices/adb.py` | 4 | app wording, log tag | wording neutral; external tag retained |
| `backend/nexora_eval/evaluation/retrieval.py` | 1 | mode docstring | neutralized |
| `backend/nexora_eval/evaluation/runner.py` | 1 | mode check | `education_integrated` |
| `backend/nexora_eval/evaluation/templates.py` | 3 | built-in template name/persona/mode | neutral template + persona + mode |
| `backend/nexora_eval/main.py` | 5 | title, logger marker, legacy header | title/marker neutral; legacy header accepted |
| `backend/nexora_eval/modellab/service.py` | 1 | diagnostics heading | `Eval Lab` |
| `backend/nexora_eval/orm.py` | 1 | workspace comment | neutralized |
| `backend/nexora_eval/reports/export.py` | 2 | HTML report title/footer | `Eval Lab` |
| `backend/nexora_eval/reports/markdown.py` | 2 | generated-by lines | `Eval Lab` |
| `backend/nexora_eval/secrets.py` | 4 | service/env env names | `eval-lab`, `EVAL_SECRET_*`, legacy read fallback |
| `backend/requirements.txt` | 1 | header comment | neutralized |
| `backend/tests/conftest.py` | 13 | package path, env, CSRF header | updated to new names |
| `backend/tests/test_acceptance.py` | 31 | imports/env/headers | updated to new names |
| `backend/tests/test_claude_provider.py` | 13 | imports/env/headers | updated to new names |
| `backend/tests/test_downloads.py` | 18 | imports/env/headers | updated to new names |
| `backend/tests/test_free_models.py` | 64 | imports/env/headers/fixtures | updated; new migration fixtures intentional |
| `backend/tests/test_infra.py` | 18 | imports/env/headers/package fixture | updated to neutral package fixture |
| `backend/tests/test_pipeline.py` | 10 | imports/env/headers | updated to new names |
| `backend/tests/test_units.py` | 9 | imports/env/headers | updated to new names |
| `docs/ARCHITECTURE.md` | 4 | architecture wording, DB path | neutralized |
| `docs/CLAUDE_GENERATION.md` | 1 | restart instruction | `Eval Lab` |
| `docs/DEVICE_TESTING.md` | 4 | companion-app wording, log tag | wording neutral; tag documented |
| `docs/FREE_MODEL_INTEGRATION_AUDIT.md` | 2 | product/process wording | `Eval Lab` |
| `docs/IMPLEMENTATION_REPORT.md` | 13 | historical implementation narrative | neutralized except historical paths |
| `docs/IMPLEMENTATION_ROADMAP.md` | 2 | companion-app roadmap item | neutralized |
| `docs/IMPLEMENTATION_STATUS.md` | 1 | status wording | neutralized |
| `docs/KNOWN_LIMITATIONS.md` | 2 | mode/app limitation wording | neutralized |
| `docs/MODEL_DOWNLOAD_FAILURE_AUDIT.md` | 2 | product/DB paths | `Eval Lab`, `eval_lab.sqlite3` |
| `docs/MODEL_DOWNLOAD_RELIABILITY_REPORT.md` | 5 | historical diagnostics narrative | neutralized |
| `docs/MODEL_LABORATORY.md` | 2 | product title/wording | `Eval Lab` |
| `docs/PHASE_2_ACCEPTANCE_AUDIT.md` | 1 | product wording | neutralized |
| `docs/PHASE_2_ACCEPTANCE_REPORT.md` | 3 | product wording | neutralized |
| `docs/real_inference_results.json` | 1 | absolute historical path | retained (evidence) |
| `frontend/index.html` | 1 | browser title | `Eval Lab` |
| `frontend/package-lock.json` | 2 | package identity | `eval-lab-ui` |
| `frontend/package.json` | 1 | package name | `eval-lab-ui` |
| `frontend/src/App.tsx` | 1 | nav group/brand | `Education tools`, `Eval Lab` |
| `frontend/src/api.ts` | 2 | CSRF header constant | `X-Eval-Client` |
| `frontend/src/pages/BenchmarkStudio.tsx` | 1 | example suite name | `Study Tutor Behaviour` |
| `frontend/src/pages/DeviceTesting.tsx` | 4 | labels/status/package placeholder | neutralized |
| `frontend/src/pages/EvaluationCentre.tsx` | 2 | mode hints/labels | neutralized |
| `frontend/src/pages/Results.tsx` | 1 | mode label | neutralized |
| `frontend/src/pages/Settings.tsx` | 2 | models-folder hint | neutralized |
| `frontend/src/ui.test.tsx` | 1 | nav-group assertion | `Education tools` |
| `reports/QWEN_0.5B_SMOKE_TEST_V1_REPORT.md` | 2 | generated-by lines | historical, retained |
| `scripts/create_smoke_dataset.py` | 6 | import/env | updated |
| `scripts/generate_smoke_report.py` | 4 | import/env | updated |
| `scripts/real_inference_check.py` | 14 | import/env/header | updated |
| `scripts/repair_qwen_download.py` | 3 | import/env | updated |
| `start.bat` | 2 | launcher comment/module | `Eval Lab`, `-m eval_lab` |

### Working-tree platform files also audited

| File / area | Original branding | Replacement |
|---|---|---|
| `backend/eval_lab/platform/workspaces.py` | seeded `Nexora` workspace, `kind=nexora`, error text | `Education Workspace`, `education`, neutral errors; legacy kind accepted |
| `backend/eval_lab/evaluation/templates.py` | `Nexora tutor (retrieval)`, `You are Nexora…` | `Study tutor (retrieval)`, neutral persona |
| `backend/eval_lab/api/experiments.py` | `nexora_integrated` validation | `education_integrated` + legacy normalization |
| `frontend/src/workspace.ts` | `nexora.activeWorkspace` | `eval-lab.activeWorkspace` + legacy read/migration |
| `frontend/src/pages/Workspaces.tsx` | kind option/badge/default-workspace text | `education`, neutral text |
| `frontend/src/pages/Experiments.tsx` | "specialised Nexora tools" | "specialised education tools" |
| `frontend/src/pages/DeviceTesting.tsx` | labels and `com.example.nexora` placeholder | neutral labels/placeholder |
| `docs/PLATFORM_*.md` | workspace/tools/mode/compatibility wording | neutralized |
| `README.md` | product, workspace, nav wording | neutralized |

## 3. Identifier and configuration inventory

| Kind | Before | After | Compatibility |
|---|---|---|---|
| Python package/module | `backend/nexora_eval`, `python -m nexora_eval` | `backend/eval_lab`, `python -m eval_lab` | old directory removed; no dual import package retained |
| Module imports | `nexora_eval.*` | `eval_lab.*` | all repository imports updated |
| Data directory env | `NEXORA_DATA_DIR` | `EVAL_DATA_DIR` | old variable read as fallback |
| Secret env prefix | `NEXORA_SECRET_*` | `EVAL_SECRET_*` | old prefix read as fallback |
| Keyring service | `nexora-eval-lab` | `eval-lab` | old service read and copied forward |
| CSRF header | `X-Nexora-Client` | `X-Eval-Client` | old header accepted temporarily |
| Browser storage key | `nexora.activeWorkspace` | `eval-lab.activeWorkspace` | old key read and migrated |
| Browser event | `nexora-workspace-change` | `eval-lab-workspace-change` | no shim needed (page reload) |
| Project marker | `.nexora-eval-lab` | `.eval-lab` | old marker not required |
| Database file | `data/nexora_eval.sqlite3` | `data/eval_lab.sqlite3` | adopted by copy; original untouched |
| Backup prefix | `nexora_eval-v*` | `eval_lab-v*` | historical backups unchanged |
| Frontend package | `nexora-eval-lab-ui` | `eval-lab-ui` | no compatibility needed |
| Workspace kind/slug | `nexora` / `Nexora` | `education` / `Education Workspace` | migration 5 + runtime normalization |
| Template mode | `nexora_integrated` | `education_integrated` | migration 5 + API normalization |
| Dataset export name | `nexora_dataset.*` | `education_dataset.*` | download filename only |
| Android log tag | `NexoraBench` | unchanged | external companion-app contract |

No API route, model class or database column contained a product brand. Routes such as
`/api/documents`, `/api/benchmarks`, `/api/experiments` and all table/column names are
unchanged, so external callers and stored references keep working.

## 4. Database audit (read-only, live database)

Inspected `data/nexora_eval.sqlite3` (schema 4, integrity `ok`): 37 tables, 1 workspace
(`Nexora` / `nexora` / `nexora`, default), 1 prompt template with branding
(`Nexora tutor (retrieval)`, `nexora_integrated`), 2 benchmark suites, 3 versions, 1215
questions, 1 completed benchmark experiment, 0 datasets, 2 installed models.

Branding-bearing cells and disposition:

| Table | Value | Disposition |
|---|---|---|
| `workspaces` | `Nexora`, `nexora`, `nexora` | migration 5 → `Education Workspace`, `education`, `education` |
| `prompt_templates` | `Nexora tutor (retrieval)`, `nexora_integrated`, persona | migration 5 → `Study tutor (retrieval)`, `education_integrated`, neutral persona; version bumped |
| `experiments` | only if mode `nexora_integrated` | migration 5 → `education_integrated` (live row is `model_only`) |
| `model_files.path`, `experiment_models.runtime_info`, `jobs.*`, `audit_records.details` | absolute paths containing the old project folder name | retained: execution provenance; not display names |
| `extracted_pages.text` | substring in "inexorable" | false positive, untouched |

No dataset, benchmark, question, response, review or audit record was deleted or rewritten
beyond the branding-only columns above.

## 5. Remaining occurrences after refactor

All remaining matches are intentional and documented in DEBRANDING_REPORT.md §6:
compatibility constants/migrations, migration test fixtures, the external `NexoraBench`
logcat tag, historical evidence paths, the generated legacy smoke report, and the legacy
browser storage key embedded in the built bundle.
