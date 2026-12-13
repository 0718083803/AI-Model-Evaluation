# Phase 5 Deployment Verification

Date: 2026-12-12
Application: Eval Lab 0.1.0, schema 5
Host: Windows 11 (10.0.26300), AMD64, 6 cores / 12 threads, 7.4 GB RAM
Pilot address: `http://127.0.0.1:8765`

## 1. Purpose and method

Phase 5 began by proving that the running installation, not only the source tree, was the
hardened Phase 4 build. The check covered the process identity, start time, API health, security
headers, served frontend bundle, browser rendering, database integrity and data counts. It did not
change application code.

Evidence files are under `data/phase5-evidence/`; the database backups are under `data/backups/`.

## 2. Pre-change state and safety backup

The instance that was running at the start of Phase 5 had started at 07:18 local time:

| Item | Observed |
|---|---|
| Parent process | PID 12532, `python` |
| Listener 8765 | PID 19752, `python` |
| API health | `GET /api/health` returned **404** (pre-Phase 4 backend) |
| Served frontend | latest Phase 4 bundle (`assets/index-_on_TXao.js`, `index-BQ1PwjF6.css`) |
| Backend file mtimes | `registry.py` 07:52, `main.py` 08:03, `system.py` 08:04 — newer than the process |

The frontend was current but the backend process predated the Phase 4 hardening. A consistent
backup was taken before stopping anything:

- Path: `data/backups/phase5/eval_lab-pre-phase5-20261212-201358.sqlite3`
- Size: 11,255,808 bytes
- SHA-256: `0cb4b55223cb2ef84d895574439cb6cd9f369c40d925a47e06a26c57ad506176`
- `PRAGMA integrity_check`: `ok`
- `PRAGMA foreign_key_check`: 0 rows
- Schema: 5
- Counts: documents 32, questions 1,215, suites 4, experiments 5, jobs 16

No active job was running. No file outside the application data directory was touched.

## 3. Controlled restart of the known application only

Only the two known application PIDs (12532 and 19752) were stopped with a process-tree stop
(`taskkill /T /F`). After the stop, both PIDs were gone and port 8765 was closed. No unrelated
process was stopped.

The current build was then started detached with the application virtual environment:

```
backend\.venv\Scripts\python.exe -m eval_lab --no-browser
```

| Item | Observed |
|---|---|
| Parent process | PID 7160, started 20:14:32 |
| Listener 8765 | PID 29528, started 20:14:32 |
| Address | `127.0.0.1:8765` only |
| Health | `{"ok":true,"version":"0.1.0","schema_version":5}` |

## 4. Post-deployment verification

### 4.1 HTTP and security headers

- CSP present: `default-src 'self'; script-src 'self'; ... object-src 'none'; frame-ancestors 'self'`.
- `Permissions-Policy`: `camera=(), microphone=(), geolocation=(), payment=()`.
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`.
- State-changing request without `X-Eval-Client: 1` returned 403 and created nothing.
- A non-loopback `Host` header returned 403.

### 4.2 Frontend rendering and network posture

The production bundle was loaded in the in-app browser at `http://127.0.0.1:8765`. The following
routes were rendered and captured as accessibility snapshots in
`data/phase5-evidence/ui-ax/`:

- `dashboard.txt` — dashboard, workspace selector, counts and capabilities;
- `datasets.txt` — pilot dataset, latest frozen version, record count and split counts;
- `experiment-dryrun.txt` — Phase 5 General QA dry run, 20 responses;
- `experiment.txt` — Phase 5 real inference spot check, SmolLM2;
- `human-review.txt` — pending review queue, blind identity hidden;
- `reports.txt` — experiment export picker and report preview;
- `settings.txt` — external AI switch off, runtime paths, privacy controls.

Additional checks:

- Console errors/warnings: **none** on the verified routes.
- Resource hosts requested by the page: **only** `127.0.0.1:8765`.
- Workspace selector changed from the default education workspace to `Phase 5 General QA Pilot`
  and dependent pages reloaded with that workspace's data.
- The in-app browser surface did not provide an attached viewport for pointer clicks
  (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`). Route navigation, workspace selection by accessibility
  value, snapshots and API verification worked. Click-driven dialogs were therefore not
  independently re-exercised in Phase 5; the equivalent workflow was executed through the API and
  rendered data was inspected. This is a test-surface limitation, not an application error.

### 4.3 Data preservation

After deployment and before the pilot writes, the database counts were unchanged. After the pilot
writes, the live database contained:

| Table | Count |
|---|---|
| Documents | 32 |
| Questions | 1,215 |
| Benchmark suites | 4 |
| Experiments | 9 (5 pre-existing + 4 Phase 5) |
| Jobs | 20 |
| Dataset versions | 7 |

`integrity_check = ok`, `foreign_key_check = 0`, schema 5. Existing documents, questions,
benchmarks and historical experiments were not edited.

## 5. Backup restore rehearsal

The pre-change backup was copied into an isolated data directory and served on port 8799 with
`EVAL_DATA_DIR`, so the real pilot database was never used for the restore test.

| Check | Result |
|---|---|
| Health | ok, schema 5 |
| Models | 3 registered / 2 installed / 2 verified |
| Documents | 32 |
| Benchmark suites | 4 published versions |
| Experiments completed | 5 |
| Jobs active | 0 |
| Stop | successful; only the test process was stopped |

Evidence: `data/phase5-evidence/restore_check.json`. The isolated copy was removed after the
rehearsal; the live database was never used for the restore test and was not affected.

## 6. Post-pilot backup

After the pilot writes, a new backup was created through the application:

- Path: `data/backups/eval_lab-manual-20261212-183756.sqlite3`
- Size: 11,362,304 bytes
- SHA-256: `f6055dba1e0f810cbf3b09f5df6c51f214b363aa8e038cdc7f0d4a0cf62c8b29`
- `integrity_check`: `ok`
- Foreign-key violations: 0
- Schema: 5
- Counts: documents 32, questions 1,215, suites 4, experiments 9, jobs 20, dataset versions 7

This backup is both the rollback point after the pilot and evidence that the pilot writes left a
consistent database.

## 7. Remaining verification limits

- No physical reboot was performed. Controlled restarts and job recovery were verified in Phase 3
  and the isolated restore in Phase 5.
- No external AI call was made, by design.
- No multi-model real comparison was attempted because free RAM is below the estimate for two
  resident local models.
- OCR remains unavailable (no Tesseract binary), so scanned-document paths are not part of the
  pilot.

## 8. Conclusion

The pilot ran on the current hardened backend and the current production bundle. The restart used
only known application processes, a verified backup existed before the change, all existing data
survived, security headers and guards responded as expected, and the browser loaded only the local
application. Deployment verification: **PASS, with the test-surface and environmental limits
stated above.**
