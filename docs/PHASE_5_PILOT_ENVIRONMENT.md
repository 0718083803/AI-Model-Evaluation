# Phase 5 Pilot Environment

Date: 2026-12-12
Pilot type: internal, single-operator simulation on one workstation

## 1. Host and platform

| Item | Value |
|---|---|
| OS | Windows 11, build 10.0.26300, AMD64 |
| CPU | AMD64 Family 23 Model 96 Stepping 1, AuthenticAMD; 6 cores / 12 threads |
| RAM | 7.2–7.4 GB total; about 0.7–1.1 GB free during the pilot |
| GPU | Not detected; CPU-only inference; no GPU offload |
| Model storage | About 9 GB free at pilot time |
| Python | 3.14.7 in `backend/.venv` |
| Node.js | v24.22.1 (frontend build only) |
| Application | Eval Lab 0.1.0 |
| Database | SQLite WAL, schema 5, `data/eval_lab.sqlite3` |
| Address | `http://127.0.0.1:8765` (loopback only) |
| API security | CSP, Permissions-Policy, nosniff, SAMEORIGIN, no-referrer, CSRF header, Host guard |
| External AI | Disabled |
| Judge | Not configured; subjective answers wait for human marking |
| OCR | Tesseract not installed; OCR paths unavailable |
| ADB | Platform-tools present but device testing was not part of Phase 5 |
| Browser | Qoder in-app browser; accessibility snapshots used for UI evidence |

## 2. Application processes

| Item | Value |
|---|---|
| Started | 2026-12-12 20:14:32 local |
| Parent | PID 7160, `python` |
| Listener 8765 | PID 29528, `python` |
| Start command | `backend\.venv\Scripts\python.exe -m eval_lab --no-browser` |
| Health | `{"ok":true,"version":"0.1.0","schema_version":5}` |

Only these known processes were started/stopped by the pilot. Existing unrelated processes were
left alone.

## 3. Model and provider inventory

| Model | ID | Runtime | Status | Size | Notes |
|---|---|---|---|---|---|
| SmolLM2 135M Instruct Q4_K_M | `mdl_79171797d23f430e89a1` | `llamacpp_server` | test prompt ok | 105,454,432 B | Used for the one-question real inference check; estimated 541 MB RAM |
| Qwen2.5 0.5B Instruct Q4_K_M | `mdl_847660da58ad44ef8cf7` | `llamacpp_server` | test prompt ok | 491,400,032 B | Installed and verified; not loaded in Phase 5 |
| Phase 3 Dry Run | `mdl_bb484aad707b4f8ea143` | `mock` | test prompt ok | 0 | Used for the main pilot workflows; clearly marked dry-run |
| Phase 5 Unreachable Local Model | `mdl_f2c708071ac74192b149` | `openai_compat` | unverified | 0 | Local URL `http://127.0.0.1:9/v1`; used only for the failure path |
| Temporary external probe | deleted | `openai_compat` | deleted | — | Used to verify `is_external` and the consent refusal, then removed |

No model was downloaded. No model was loaded concurrently; the application's one-resident-model
policy and memory gate were left in force.

## 4. Data and filesystem layout

| Path | Role |
|---|---|
| `data/eval_lab.sqlite3` | live database |
| `data/backups/phase5/` | pre-pilot verified backup |
| `data/backups/eval_lab-manual-20261212-183756.sqlite3` | post-pilot verified backup |
| `data/phase5-evidence/` | scripts, JSON results, exports, UI snapshots |
| `data/phase5-evidence/exports/` | seven experiment export formats |
| `data/phase5-evidence/ui-ax/` | accessibility snapshots of verified routes |
| `data/phase5-restore-test/` | isolated copy used for the restore rehearsal; removed after evidence capture |
| `data/models/` | installed GGUF files |

The application was started with the normal `data/` directory. The restore rehearsal used a separate
`EVAL_DATA_DIR` and port 8799; it did not read or write the live database during the rehearsal.

## 5. Workspace and data state

At pilot start, the live database had 32 documents, 1,215 questions, 4 benchmark suites,
5 completed experiments and 16 jobs. After the pilot it had the same documents/questions/suites plus
four Phase 5 experiments, one failure-probe job and twenty jobs total (9 experiments, 20 jobs,
7 dataset versions).

The two pilot workspaces are isolated from the default education workspace:

- `Phase 5 General QA Pilot` — 2 datasets, 2 experiments;
- `Phase 5 Education Pilot` — 2 datasets, 2 experiments.

The default education workspace retains its historical records. No new pilot records were added to
it.

## 6. Network and external services

- The application listened only on loopback.
- The browser page requested resources only from `127.0.0.1:8765`.
- External AI was off; the model-test endpoint refused external models with HTTP 400 and did not
  make a network call.
- Hugging Face discovery was enabled in the saved settings but no discovery or download action was
  taken. This is a configuration state, not evidence of an external call.
- No DNS, SMTP, telemetry or third-party API traffic was observed from the application.

## 7. Test surface and limitations

The in-app browser gave reliable accessibility snapshots and workspace selection, but the pointer
surface was unavailable (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`). Route navigation and API calls were
used for the remaining steps. A full pointer-driven UI walkthrough with an external non-developer is
therefore still outstanding and is a condition of the limited pilot, not evidence of a code defect.

## 8. Environment conclusion

The environment is a clean, local, CPU-only installation with current code, verified backups,
working local inference, external transmission disabled, and no unapproved downloads or
installations. It is suitable for a limited supervised pilot, not for a public or multi-user
deployment.
