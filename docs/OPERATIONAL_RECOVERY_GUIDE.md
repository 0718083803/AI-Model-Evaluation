# Operational Recovery Guide (Phase 4)

Date: 2026-12-12
Applies to: Windows launcher `start.bat`, backend `python -m eval_lab`, SQLite data in `data/`.

## 1. Normal startup

```
start.bat
```

- Creates `backend\.venv` on first run, then runs `python -m eval_lab`.
- Serves only on this computer: `http://127.0.0.1:8765` (loopback unless `allow_lan` is enabled
  explicitly). `--port N` overrides the port, `--no-browser` suppresses the browser tab.
- On startup the app: touches the project marker, applies pending migrations (taking a file copy
  first), seeds default templates, recovers interrupted jobs, reconciles managed model files, then
  starts the job runner.

### Detached start (survives closing the launcher window)

```powershell
Start-Process -FilePath "C:\…\Nexora-Eval-Lab\backend\.venv\Scripts\python.exe" `
  -ArgumentList "-m","eval_lab","--no-browser" `
  -WorkingDirectory "C:\…\Nexora-Eval-Lab\backend" -WindowStyle Hidden
```

The child process keeps running after the launching shell exits. Stopping the launcher window is
not a supported way to stop the detached server; use the PID (see §3).

## 2. Health check

```
GET http://127.0.0.1:8765/api/health
→ {"ok":true,"version":"0.1.0","schema_version":5}
```

The endpoint runs `SELECT 1` and reports the schema version, so it detects a live server and a
working database connection in one request. Use it in scripts before assuming the UI is ready.

## 3. Graceful stop

- Foreground: `Ctrl+C` in the launcher window. Uvicorn shuts down, the job runner stops, and loaded
  llama.cpp models are unloaded via the app shutdown hook.
- Detached: find the server PID and stop only that process.

```powershell
$p = Get-NetTCPConnection -LocalPort 8765 -State Listen | Select-Object -ExpandProperty OwningProcess -Unique
Stop-Process -Id $p
```

Verify with `GET /api/health` failing to connect. Never kill unrelated Python processes; match the
listening port first.

## 4. Restart behaviour and job recovery

- Jobs are persisted in the database. On startup `recover_interrupted_jobs()`:
  - **resumable** jobs still `running` (document scan/reprocess, model downloads, batch runs,
    experiments) are re-queued, unless cancellation was requested or they already failed 5 times;
  - **non-resumable** jobs are marked `interrupted` so they are visible rather than stuck.
- Startup logs one line: `Startup: jobs recovered {...}; model files reconciled ...`.
- Experiment runs are resumable; responses already persisted are kept, so a restart does not
  redo completed work.
- If the app is killed hard (power loss), SQLite WAL recovers on next open. The schema version check
  and `SELECT 1` health check confirm this.

## 5. Database backup

Two supported paths:

1. **In-app:** `POST /api/system/backup` → consistent online backup via the SQLite backup API,
   written to `data/backups/eval_lab-manual-<timestamp>.sqlite3`. Safe while the app is running.
2. **Before restoring or migrating manually:** stop the app and copy `data/eval_lab.sqlite3`
   together with any `-wal`/`-shm` sidecars.

Migrations also copy the current DB to `data/backups/eval_lab-v<version>-<timestamp>.sqlite3` before
applying changes.

**Phase 4 pre-change backup:** `data/backups/phase4/eval_lab-live-before-phase4-completion-20261212-081633.sqlite3`
(11,255,808 bytes, SHA-256 `0cb4b55223cb2ef84d895574439cb6cd9f369c40d925a47e06a26c57ad506176`).
Verified: `PRAGMA integrity_check` ok, 0 foreign-key violations, schema 5, documents 32,
questions 1215, suites 4, models 3, experiments 5.

## 6. Restore procedure

1. Stop the app (§3) and confirm the port is closed.
2. Copy the current `data/eval_lab.sqlite3` (plus `-wal`/`-shm`) aside as a safety copy.
3. Replace `data/eval_lab.sqlite3` with the chosen backup and **delete** stale
   `eval_lab.sqlite3-wal` / `-shm` files.
4. Start the app. Pending migrations run automatically (and take a pre-migration copy).
5. Verify `GET /api/health` and spot-check counts in the UI (Documents, Questions, Experiments).
6. Keep the replaced file until the restored state is confirmed.

## 7. Windows reboot checklist

- Reboot is safe while the app is idle or mid-job: the DB is transactional and jobs are persisted.
- After login, start the app (foreground or detached) and poll `/api/health` until `ok` is true.
- Check `data/logs/app.log` (rotating, 5 MB × 3 files) for the startup recovery line and errors.
- If a job shows `interrupted`, start it again from the UI; resumable work re-queues automatically.

A physical reboot was **not** performed in this phase (it would interrupt the operator's work). The
recovery path was exercised with a controlled stop/start in an isolated data directory: a detached
backend on port 8799 survived the launcher shell exit and answered `/api/health`; only its own PID
was stopped afterwards.

## 8. Logs and diagnostics

- Log file: `data/logs/app.log`, JSON lines, rotating.
- Job history: `GET /api/jobs` (status, attempts, message); individual job: `GET /api/jobs/{id}`.
- Health: `GET /api/health`.
- Isolated debugging: set `EVAL_DATA_DIR` to a scratch folder and run on another port
  (`--port 8799`), so production data is never touched.

## 9. Known limitations

- The app is a single-user local service; there is no service registration or auto-start at login.
- A hard kill mid-download may require the model-lab "resume/repair download" action.
- Restoring an older DB also restores its settings and provider list; re-enter any API keys stored
  in the Windows credential store if the machine changed.
