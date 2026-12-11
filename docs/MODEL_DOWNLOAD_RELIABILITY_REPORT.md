# Model download reliability report

Date: 2026-12-11
Scope: Hugging Face discovery → download → resume → checksum → installation → registry → runtime loading.
Preceded by: [MODEL_DOWNLOAD_FAILURE_AUDIT.md](MODEL_DOWNLOAD_FAILURE_AUDIT.md) (written before any fix).

## 1. Reported failure (exact)

Job `job_f294cdf929b4489da8a0`, kind `models.download`, model
`Qwen/Qwen2.5-0.5B-Instruct-GGUF` / `qwen2.5-0.5b-instruct-q4_k_m.gguf`, revision
`9217f5db79a29953eb74d5343926648285ec7e67`.

| | |
|---|---|
| Progress shown | **491,400,032 / 491,400,032 bytes (100 %)** |
| Job status | **failed** |
| Job message | `Failed: SHA-256 mismatch: the file does not match the source checksum and was quarantined` |
| File left on disk | `…q4_k_m.gguf.checksum-mismatch`, exactly 491,400,032 bytes, valid GGUF `GGUF` magic |
| SHA-256 of that file | `4e91e8471835b8e1d6fde99824f9d37592259fefdf186e2f4ac635d34a31c28a` |
| Trusted SHA-256 (HF `lfs.sha256`) | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| Earlier event | job `job_f1e22d15afe84819ba9f` ended with `RemoteProtocolError: peer closed connection … (received 134,437,260 of 491,400,032)` |

The file was genuinely corrupt. Every size-based check passed; only a real content hash
detected it. The "100 %" bar tracked **bytes received**, not **integrity** or **installation**.

## 2. Root cause

**Primary:** resumed bytes were appended purely from the local `.part` size. The HTTP
`Content-Range` offset was never validated, so a resumed range that did not start at the local
size (or a second overlapping writer, or a repair that had padded the file to the expected size
with unverified regions) produced a file of exactly the expected length with misplaced bytes.

**Secondary:** no pre-install GGUF structural check; no Windows-safe finalisation or recovery;
`lfs.oid` could be mistaken for a SHA-256 (latent false verification); and the UI conflated
"downloaded" with "installed", with no diagnostics or repair path.

The full 15-stage lifecycle and per-stage failure analysis are in the audit.

## 3. What changed

| File | Change |
|---|---|
| `backend/nexora_eval/modellab/service.py` | Rewrote the download core: validates every `206 Content-Range` (`start == local size`, valid total); handles `416` (complete vs invalid partial, and detects a changed remote size); restarts safely on `200` + existing partial; guards repeated range restarts; retries transport failures, `429` (honours `Retry-After`) and `5xx`; retries `401/403` to refresh an expired signed URL; strips auth headers unless the host is Hugging Face; flushes + `fsync`s before verification; hashes, checks GGUF structure **before** installation; atomic Windows-safe rename with retries; resolves relative to the installer; writes rich provenance; on registry failure reports `db_error` and leaves the file for recovery. Adds `reconcile_managed_models()` (registers valid `.gguf` files missing metadata, never hashes/deletes at startup) and `format_download_diagnostics()` (copyable, query-string-free report). |
| `backend/nexora_eval/jobs.py` | Job diagnostics are persisted with the job result even when the job fails; pause now reports "partial progress kept" with `resumable`. |
| `backend/nexora_eval/modellab/hf.py` | Uses only a strict 64-hex `lfs.sha256`. `lfs.oid` / ETag are **never** accepted as SHA-256. |
| `backend/nexora_eval/main.py` | Startup runs `reconcile_managed_models()` after interrupted-job recovery. |
| `backend/nexora_eval/api/models.py` | Exposes `installation_state` (`not_downloaded`, `interrupted`, `integrity_warning`, `installed`, `runtime_loaded`, `corrupted`, `remote`) and per-file `integrity` (`sha256_verified`, `size_only`, `not_verified`, `mismatch`). Adds `GET /api/models/download/{id}/diagnostics`, `POST …/repair`, duplicate/space checks, and makes `recheck` recompute SHA-256 against the expected digest. |
| `frontend/src/components/ui.tsx` | Badge tones for the new states (`installed`, `runtime_loaded`, `sha256_verified`, `size_only`, `integrity_warning`, `corrupted`, …). |
| `frontend/src/pages/ModelDownloads.tsx` | Separate Job / **Integrity & installation** columns; pause wording; Resume for interrupted jobs; **Repair** for checksum failures; **Details** modal with copyable diagnostics. |
| `frontend/src/pages/ModelLab.tsx` | Installation and integrity badges; detail rows for installation, file integrity and runtime check; per-file integrity badge; "Re-check integrity & fit". |
| `backend/tests/test_downloads.py` | **31 new deterministic tests** (below). |
| docs | This report, updates to `KNOWN_LIMITATIONS.md`, `TESTING_REPORT.md`; new `IMPLEMENTATION_STATUS.md` and `MODEL_LABORATORY.md`. |

## 4. Installation invariant now enforced

A file becomes **installed** only after, in order:

1. the expected byte count is present and every resume offset was validated;
2. the stream ended normally; the descriptor is flushed and `fsync`ed;
3. actual size equals the authoritative size;
4. SHA-256 equals the trusted source digest, **or** checksum unavailability is explicitly recorded
   as `size_only` (never called "verified");
5. the GGUF header parses (magic/version/metadata);
6. an atomic, retrying rename moved it to the managed models folder;
7. model + file metadata committed in SQLite.

If step 7 fails, the job **fails** with `db_error`, the file stays in place, and startup recovery
registers it as `integrity_warning` (not "verified"). A failed new download never deletes an
existing valid model; duplicates and concurrent writers are refused.

## 5. Test results

Local deterministic HTTP server only; no internet.

```
backend:  102 passed, 1 skipped  (49 s)   includes 31 new download tests
frontend: 8 passed (vitest)  ·  tsc -b clean  ·  production build 295 kB (87 kB gzip)
```

New tests cover: normal download; dropped connection then resume; Range ignored by server;
`416` with a complete partial; `416` with an invalid partial (file kept); incorrect expected size;
checksum mismatch (quarantined, no model row); no checksum (`size_only`, explicit note); persistent
network interruption (partial kept, then resume); expired signed URL refreshed after `403`;
persistent `403`; `404`; `429` with `Retry-After`; `5xx` retry then success; persistent `5xx`;
insufficient disk space; Windows file-lock retry and persistent lock (verified partial kept); DB
write failure then startup reconcile; restart job requeue/interrupt; restart after move before
metadata; complete valid `.part` with no network; API duplicate refusal + in-process writer lock;
runtime discovery of the installed model; `206` without `Content-Range` rejected; wrong resume
offset discarded; invalid GGUF kept as `.invalid`; HF `lfs.sha256` rules (oid/ETag rejected);
cross-host redirect strips `Authorization`; diagnostics redact signed URLs.

## 6. Real-world acceptance (existing Qwen download only)

The pre-existing quarantined Qwen file was completed by the repository's own repair path (which
re-fetches only differing blocks and accepts the file only on a matching SHA-256). It was then
verified independently:

| Check | Result |
|---|---|
| Final file exists (no `.part`, no quarantine) | ✅ `data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| Size | ✅ **491,400,032 bytes** (expected 491,400,032) |
| SHA-256 (independent re-hash) | ✅ **`74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`** = trusted HF digest |
| GGUF structure | ✅ magic `GGUF`, architecture `qwen2`, 291 tensors, 32,768 context |
| Restart / discovery | ✅ startup reconcile finds 0 unregistered files; API re-reads the registered file |
| Model Laboratory state | ✅ `installation_state=installed`, `integrity=sha256_verified`, file `status=present`, runtime `llamacpp_server` |
| llama.cpp load | ✅ bundled `llama-server` 1.1.1-dev (build 13146) loaded it in ~2.3 s (port 8124, ctx 512, 2 threads) |
| Real inference | ✅ chat completion returned `Hello! How can I assist you today?` — 10 completion tokens, **15.18 tok/s** |
| Resident model unaffected | ✅ the private server was stopped after the test; the existing app session's server was untouched |

The app's own `verification_status` for Qwen remains `metadata_ok`: the direct runtime check was run
outside the app so that the model already resident in the other running app instance was not
unloaded. Clicking **Load / Run test prompt** in Model Laboratory performs the same check and will
set `load_ok` / `test_prompt_ok` (which the UI then shows as `runtime_loaded`).

## 7. Remaining limitations

- A fresh internet download through the new code path was **not** repeated, per instruction to use
  only the existing Qwen file. HTTP/resume/failure behaviour is covered by deterministic local tests;
  the real file proves checksum/installation/runtime.
- `_ACTIVE_DOWNLOADS` is per-process. The API also refuses duplicate queued/running jobs in SQLite,
  but two separate app instances pointed at the same folder are not mutually locked. Startup
  reconciliation makes metadata recoverable; it cannot prevent two processes writing the same file.
  Run a single app instance (the launcher does).
- Split GGUFs (`-00001-of-0000N`) are still downloaded individually; they are not merged or loaded
  as a set.
- Signed-URL refresh handles `401/403` by retrying the original repository URL; `Retry-After` is
  honoured as integer seconds (HTTP-date form falls back to exponential back-off).
- Pre-flight disk space is checked when the job is submitted (remaining bytes + 64 MB margin), not
  continuously during a long download.
- The Downloads-tab **visual interaction** (clicking tabs/Details) could not be exercised because the
  in-app Browser panel had no attached viewport in this session. The page type-checks, builds, and
  its APIs are covered by tests; Model Laboratory was verified structurally in the browser with real
  data (`installed` + `metadata ok`, `runtime loaded` + `test prompt ok`).
