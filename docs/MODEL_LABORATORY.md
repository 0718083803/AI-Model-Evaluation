# Model Laboratory and downloads

This page explains how Nexora Eval Lab handles a model from discovery to a successful runtime
load, and what each state in the UI means.

## Stages

1. **Discover** — `Model Downloads → Hugging Face` searches the HF API. Only weight files
   (`.gguf`, …) are offered; scripts and repository files are never downloaded.
2. **Download** — the API validates the URL (http/https, `.gguf`), refuses an existing target and
   duplicate active jobs, checks free disk space (remaining bytes + 64 MB margin), and queues a
   resumable background job.
3. **Transfer** — streams to `<file>.part` with a 0.5 s progress update. Auth is added only for
   `huggingface.co` hosts; `httpx` strips it on the cross-host redirect to the signed CDN. The
   signed URL (with its query secret) is never stored or logged.
4. **Resume** — the local `.part` size is sent as `Range`. A `206` is accepted only when
   `Content-Range` starts at that exact offset and its total matches the expected size. A `200`
   restart, a wrong offset, or repeated range failures discard/restart safely instead of appending
   unverified bytes. `416` distinguishes "already complete" from "invalid partial".
5. **Verify** — the file is flushed and `fsync`ed, hashed with SHA-256 and compared to the trusted
   HF `lfs.sha256`. ETag and `lfs.oid` are **not** SHA-256 and are never used. Without a trusted
   digest the result is recorded as `size_only`, not "verified".
6. **Structural check** — the GGUF header must parse before installation.
7. **Install** — atomic rename with retries for Windows locks; then one SQLite transaction writes
   the model and file records. If it fails, the job fails and the file is recovered at next start.
8. **Runtime** — a model is `runtime_loaded` only after a successful llama-server load / test
   prompt. A verified download alone does **not** prove the model runs on this PC.

## States shown in the UI

| State | Meaning |
|---|---|
| `not_downloaded` | No usable file registered. |
| `interrupted` | A `.part` exists; Resume continues from it. |
| `installed` | File present and installed. File integrity may be SHA-256 verified or size-only. |
| `integrity_warning` | File present but its SHA-256 has not been checked (e.g. recovered after a database failure). Run **Re-check integrity & fit**. |
| `corrupted` | Expected and actual SHA-256 differ, or a quarantined/`.invalid` file exists. Never treated as installed. |
| `runtime_loaded` | A llama-server load or test prompt succeeded. |
| `remote` | Ollama / OpenAI-compatible model, not stored locally. |

Per-file **integrity**: `sha256_verified`, `size_only`, `not_verified`, `mismatch`.

The Downloads table reports the **job** separately from **Integrity & installation** so a 100 %
progress bar is never mistaken for a finished installation.

## Pause, resume, repair, recovery

- **Pause** stops the job cooperatively and keeps the partial file. **Resume** continues with a
  validated Range request.
- **Repair** (appears for a SHA-256 failure that has an expected digest and size) re-fetches only
  the differing blocks, verifies the full SHA-256, and installs only on a match. The original file
  is never silently accepted.
- **Details** opens a copyable diagnostics report: job/status/timestamps, model, repository,
  filename, URL with the query removed, expected/actual/downloaded bytes, HTTP status, redirect
  count, resume offset, checksum type/expected/calculated, verification result, installation state,
  final path, error category and message. Tokens and signed query strings are never included.
- On startup the app re-queues resumable downloads, marks others interrupted, and registers valid
  `.gguf` files that are missing registry metadata as `integrity_warning`. It never hashes or
  deletes files during this recovery.

## API

| Endpoint | Purpose |
|---|---|
| `POST /api/models/download` | Queue a download (`url` or `repo_id`+`filename`, optional `sha256`, `size_bytes`). |
| `GET /api/jobs` | Job list (progress, message, result diagnostics). |
| `POST /api/jobs/{id}/cancel` | Pause cooperatively; partial kept. |
| `POST /api/models/download/{id}/resume` | Resume an interrupted download. |
| `POST /api/models/download/{id}/repair` | Repair a quarantined/partial file with a trusted digest. |
| `GET /api/models/download/{id}/diagnostics` | Copyable, redacted report. |
| `POST /api/models/{id}/recheck` | Recompute SHA-256 when a digest exists, update fit/status. |
| `POST /api/models/{id}/load` | Load through llama-server (sets `load_ok`). |
| `POST /api/models/{id}/test` | Run a test prompt (sets `test_prompt_ok`). |

## Security notes

- Only `.gguf` files may be downloaded; no scripts, archives or repository code.
- API keys live in the OS keyring or `NEXORA_SECRET_*` environment variables — never in SQLite,
  `settings.json` or logs. Logs redact bearer/`sk-`/`hf_` tokens.
- No file is executed during download, verification or registration; only the GGUF header is read.
