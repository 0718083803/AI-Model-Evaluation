# Phase 4 Security Audit

Date: 2026-12-12
Scope: Eval Lab local installation, backend API, React UI, provider layer, document pipeline,
background jobs and database access. This was a hardening pass, not an architectural rewrite.

## Method

1. Reviewed the running tree against the Phase 4 brief: authentication/authorisation, workspace
   ownership, CSRF/CORS/headers, uploads and imports, path handling, export access, secrets,
   logging/error disclosure, provider credentials, external transmission, and database access.
2. Traced every API route that accepts an object ID back to its session query, then checked whether
   workspace ownership was resolved from the active workspace or trusted from the caller.
3. Exercised adversarial requests with isolated test databases (`pytest`, `TestClient`) and a
   detached isolated server on a temporary data directory. Production data was opened read-only;
   the only production write was a consistent SQLite backup.
4. Each confirmed issue was fixed with a regression test. No safeguard was disabled to make a test
   pass, and no vulnerability is claimed fixed without an executing test.

## Findings and disposition

| # | Severity | Finding | Fix | Regression evidence |
|---|---|---|---|---|
| 1 | High | Experiment detail, start, cancel, responses, response detail, review, human marking, rejudge, duplicate, comparison, export, `/api/compare`, leaderboards and judge agreement accepted any exact ID. A caller in workspace B could read or mutate workspace A's experiment by ID. | Every route now takes the active `workspace_id`, resolves the workspace, maps legacy NULL owners to the default education workspace, and returns 404 `Experiment`/`Response` without disclosing existence. | `tests/test_security_isolation.py` (5 tests) |
| 2 | High | Benchmark suites and versions could be read, edited, published, extended or attached to an experiment across workspaces; suite creation was not workspace-owned. | Suites carry `workspace_id`; version/question/split/publish/retire routes verify ownership; experiment creation rejects a benchmark version from another workspace. | `tests/test_security_isolation.py` |
| 3 | High | External **models** and the single-model test prompt could send data to an external provider with only the global switch. Consent was judge-only, was not recorded per experiment for models, and was not required for `/api/models/{id}/test`. | Central external snapshot in `providers/registry.py`; dataset and benchmark creation require per-run consent when external processing is enabled; the snapshot is stored in `Experiment.config`; start and job execution re-check it; the model-test endpoint requires `external_consent`; `GET /api/models` exposes `is_external`, provider name and URL. | `tests/test_external_consent.py` (3 tests) |
| 4 | Medium | Document scanning accepted any existing absolute directory and silently appended it to the permitted list, so a scan widened future permissions without a separate decision. | Scanning requires a folder explicitly listed under Settings → Permitted document folders. Invalid/inaccessible entries are skipped safely; settings rejects relative, missing or application-root paths. | `tests/test_filesystem_security.py` |
| 5 | Medium | A symlink or Windows junction inside a scanned root could lead outside the authorized tree; a symlinked file could also be catalogued. | Roots and candidates are resolved strictly; link directories are not traversed; any resolved path outside the root is skipped; the application's own folder is refused. | `tests/test_filesystem_security.py` (junction test) |
| 6 | Medium | The original-document download route trusted the stored path; a rewritten DB row could serve a file outside the document library root. | The route resolves the path strictly and returns 404 unless it remains inside `library_root`. | `tests/test_filesystem_security.py` |
| 7 | Medium | Responses lacked Content-Security-Policy and Permissions-Policy; CSP is the main mitigation against injected script in a local web UI. | Added CSP (`default-src 'self'`, no objects, no external connect), Permissions-Policy, in addition to existing `nosniff`, `SAMEORIGIN`, `no-referrer`. | `tests/test_http_security.py` |
| 8 | Low | Empty `X-Eval-Client` header prevented the documented legacy `X-Nexora-Client` fallback. | Falsy header values now fall through to the legacy header. | `tests/test_http_security.py` |
| 9 | Low | XLSX import could expand a small compressed workbook far beyond the 10 MB upload limit; plain-text imports had no explicit pre-encode cap. | Reject workbooks whose declared expanded size exceeds 200 MB; cap `content_text` at 10 MB before encoding. Parser row/cell limits remain. | `tests/test_import_limits.py` (3 tests: oversized declared expansion, invalid archive, text cap) |
| 10 | Low | No minimal health endpoint for startup scripts and monitoring. | Added `GET /api/health` returning `ok`, version and schema version after a DB probe. | `tests/test_operational_reliability.py` |

## Verified protections that were already present

- DNS-rebinding guard: non-loopback `Host` headers are rejected unless LAN mode is explicitly on.
- CSRF guard: every state-changing `/api/` request requires `X-Eval-Client: 1`; no CORS middleware is
  enabled, so cross-site pages cannot send the header after a preflight.
- Provider secrets are stored by reference in the OS credential store/environment and are never
  returned; only `api_key_configured` is exposed. Logs use a redacting filter.
- SQL access uses SQLAlchemy constructs; dataset/import parsers never execute uploaded content.
- Path traversal in the SPA/static handler is guarded by resolved containment.
- External judges additionally require the source document's `external_processing_permitted` flag.
- Resource gate, one-resident-model policy, and audit logging were not weakened.

## Residual risks (documented, not blocking a controlled pilot)

1. This is a single-user local application with no interactive login. Isolation is workspace-based
   and enforced on API objects; it is not an authentication boundary between OS users who can read
   the same data directory.
2. `allow_lan` broadens Host acceptance by explicit operator choice only; no TLS is provided.
3. The judge receives document excerpts only when the document permission and the global switch
   both allow it; provenance quality remains a human responsibility.
4. A malicious file that is inside an explicitly permitted root can still be large or malformed;
   parsers are bounded, but full sandboxing of PDF/image decoders is out of scope.
5. A Windows reboot was not physically performed in this session (documented in the operational
   guide); restart and job recovery were verified by controlled application restarts.

## Verification run

- `pytest tests` → **156 passed, 1 skipped** (skip is the private real-document fixture).
- `npm test -- --run` → **8 passed**; `npm run build` (tsc + Vite) → clean.
- Browser: isolated production build loaded over HTTP with no console errors under the new CSP;
  navigation, workspace selector, Datasets and Settings (including permitted folders) rendered.
