# Compatibility Lifecycle Review (Phase 8)

Date: 2026-12-11
Scope: remaining `nexora` / `Nexora` references in application source. Documentation and
historical audit reports are excluded from the code inventory. Build artefacts
(`__pycache__`, `frontend/dist`, `node_modules`) are excluded.

The debranding work intentionally kept a small compatibility layer so that an installation
created before the rename keeps working, and so that existing databases continue to migrate.
A zero-match search was **not** treated as a goal. Each remaining reference is classified
below with the condition under which it can eventually be removed.

## Inventory and classification

| # | Reference | Location | Category | Why it is retained | Safe removal condition |
|---|-----------|----------|----------|--------------------|------------------------|
| 1 | `NEXORA_DATA_DIR` | `backend/eval_lab/config.py:23` | Required for existing installations | Old launchers and service definitions set only this variable. Without the fallback those installations would silently start with a new, empty data directory. | Only after every supported installation has been launched once with `EVAL_DATA_DIR` and the old variable is confirmed unused. |
| 2 | `LEGACY_DB_FILENAME = "nexora_eval.sqlite3"` | `backend/eval_lab/db.py:44` | Required for existing installations | First launch adopts the pre-rename database by copying it with the SQLite backup API. The original is never modified. | Only when no supported installation can still be running with the legacy filename. |
| 3 | Keyring service `nexora-eval-lab` | `backend/eval_lab/secrets.py:22` | Required for existing installations | Previously stored API keys are read from the old keyring service before falling back to the new one. Removing it would make existing provider configuration unusable. | After all stored secrets have been re-saved or re-imported under the new service name. |
| 4 | `NEXORA_SECRET_*` environment variables | `backend/eval_lab/secrets.py:31` | Required for existing installations | Old headless/service deployments supply secrets through these variables. | After those deployments are updated to `EVAL_SECRET_*`. |
| 5 | `X-Nexora-Client` request header | `backend/eval_lab/main.py:100` | Required for existing installations | CSRF guard acceptance for browser bundles cached before the rename. Without it, an old cached frontend would receive 403 on every write. | After confirming all clients have loaded a post-rename bundle (can be time-boxed in the next release). |
| 6 | `nexora.activeWorkspace` localStorage key | `frontend/src/workspace.ts:5` | Required for existing installations | Preserves the user's selected workspace across the rename; value is re-written under `eval-lab.activeWorkspace`. | After a release has migrated local browser state and the fallback has been unused for one release cycle. |
| 7 | Workspace slug `nexora` lookup | `backend/eval_lab/platform/workspaces.py:38` | Historical migration / compatibility | Locates the pre-rename education workspace by slug so it can be treated as the default education workspace. | Once database migration 5 has run everywhere and no API call can arrive with the old workspace shape. |
| 8 | Workspace kind `nexora` acceptance | `backend/eval_lab/platform/workspaces.py:44,67,134,142` | Historical migration / compatibility | Accepts the old workspace kind on read and normalises it; also protects the education workspace from deletion. Prevents an old client or an untranslated row from breaking workspace operations. | After confirming no `kind='nexora'` rows or clients remain. |
| 9 | Data migration `kind='nexora' -> 'education'` | `backend/eval_lab/db.py:259` | Historical migration | Migration 5 preserves workspace identity while changing only the neutral label/kind. Required for databases created before the rename. | Never remove while pre-rename databases remain migratable. |
| 10 | Migration default-workspace selection `slug IN ('nexora','education')` | `backend/eval_lab/db.py:262` | Historical migration | Finds the existing education workspace before renaming, so migration does not create a duplicate workspace. | Same as #9. |
| 11 | Migration name rewrite `Nexora -> Education Workspace` | `backend/eval_lab/db.py:266` | Historical migration | Applies the neutral display name while preserving the row and its contents. | Same as #9. |
| 12 | Migration mode rewrite `nexora_integrated` | `backend/eval_lab/db.py:276,285` | Historical migration | Keeps historical experiment mode consistent with the new value. | Same as #9. |
| 13 | Migration prompt-template rename `Nexora tutor (retrieval)` | `backend/eval_lab/db.py:280` | Historical migration | Renames the seeded template in place; no historical output text is altered. | Same as #9. |
| 14 | API legacy mode acceptance `nexora_integrated` | `backend/eval_lab/api/experiments.py:43` | External integration / compatibility | Old API clients may still send the pre-rename mode literal; it is normalised to the neutral value. | After the documented API compatibility window closes. |
| 15 | Android logcat tag `NexoraBench` | `backend/eval_lab/devices/adb.py:118` | External integration | The tag is defined by the on-device companion application. Renaming it in the desktop app would break log collection from installed companion builds. | Only when a companion build using a new tag is released and supported. |

## Not present

No `nexora` reference remains in:

- user-visible page titles, navigation, report headings, export filenames or PDF metadata;
- CSS class names or route paths;
- default seed content created for new installations;
- HTTP response bodies, errors or OpenAPI metadata.

The only non-code occurrences are in historical documents (`docs/DEBRANDING_*`,
`docs/PHASE_*`, transformation notes) and preserved evidence, which are records of the
rename and must not be rewritten.

## Decision

Retain all 15 references. Every one is either required for an existing installation,
part of an append-only migration that may still run against an old database, or tied to an
external companion package. None is a user-visible brand leak. No compatibility mechanism
was removed merely to achieve a zero-occurrence search.
