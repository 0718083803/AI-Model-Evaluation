# Phase 6 Baseline Audit

Date: 2026-12-12
Phase: external pilot preparation and targeted remediation
Baseline commit: `ff61ec2df192595459328904738d1f088c4359ff` on branch `claude-generation`

## 1. Repository state at audit

The working tree was not reset, cleaned or overwritten. Existing uncommitted work was preserved.

| Item | State |
|---|---|
| Modified before Phase 6 | `README.md`, `docs/PLATFORM_FEATURE_MATRIX.md`, `docs/PLATFORM_USER_GUIDE.md`, `docs/RELEASE_READINESS_REPORT.md` |
| Untracked before Phase 6 | ten `docs/PHASE_5_*.md` files |
| Phase 5 commit | `ff61ec2`, 2026-12-12 20:12:36 +0200 |
| Models loaded at audit start | SmolLM2 was resident; unloaded through `POST /api/models/unload`; no model process remained |
| Application processes at audit start | parent PID 7160 / listener PID 29528, started 20:14:32, running pre-Phase-6 backend code |
| Unrelated processes | observed and left untouched |

No commit or push was made during Phase 6. Nothing was downloaded.

## 2. Pre-Phase-6 backup and data inventory

Backup:
`data/backups/phase6/eval_lab-pre-phase6-20261212-214637.sqlite3`

- 11,362,304 bytes
- SHA-256 `3e5685234c7a10264a3f721cc336506b121400e4b8c99e1a5c4b2a821f9c5d98`
- `integrity_check`: ok
- `foreign_key_check`: 0 rows
- schema version: 5

| Table | Rows |
|---|---:|
| workspaces | 4 |
| datasets | 6 |
| dataset versions | 7 |
| dataset records | 37 |
| experiments | 9 |
| generic responses | 39 |
| documents | 32 |
| questions | 1,215 |
| benchmark suites | 4 |
| jobs | 20 |

The same backup was restored into an isolated `EVAL_DATA_DIR` and served on port 8799 with the
updated code. Health returned schema 5 and the restored counts matched the source before the restore
test directory was removed.

## 3. Test baseline

Before Phase 6 changes:

| Suit | Result |
|---|---|
| Backend `pytest tests -q` | 156 passed, 1 skipped |
| Frontend `npm test -- --run` | 8 passed |
| TypeScript `tsc -b` | clean |
| Production build | success |

## 4. Live application baseline

- Address: `http://127.0.0.1:8765`, loopback only.
- Health: `{"ok":true,"version":"0.1.0","schema_version":5}`.
- External AI: disabled.
- Judge: not configured.
- No model was loaded after the unload. Qwen and SmolLM2 retained a stale
  `installation_state: runtime_loaded` label until the next reconcile; no model process existed.
- No active background jobs were present before the restart.

The pre-Phase-6 application was stopped by terminating only the known parent PID 7160 and its
known children. It was restarted from `backend/` with the updated code; health and schema were
rechecked.

## 5. Scope boundaries

Phase 6 does not add speculative features or redesign the architecture. It does not introduce
multi-user authentication, download models, bypass RAM limits, enable external AI, alter historical
experiment results, delete existing datasets, rename the application, or publish the local service.
External human participation remains unexecuted because no real participants and approvals were
available to the operator.

## 6. Baseline conclusion

The repository, database, backups and test baseline were recorded. The live installation was
healthy and free of active jobs or loaded models. The Phase 5 issue register supplied six usability
and correctness findings for targeted remediation; each was reproduced against this baseline before
being changed.
