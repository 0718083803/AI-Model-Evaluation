# Model download failure audit

Date: 2026-12-11
Scope: model discovery, download, verification, installation and runtime loading in Nexora Eval Lab.
Method: read the existing code, replay the recorded failure from the SQLite job log and the
quarantined file on disk, and compare against the Hugging Face API metadata. No code was changed
before this audit was written.

## 1. Exact reported failure

From `data/nexora_eval.sqlite3`, job `job_f294cdf929b4489da8a0` (`models.download`):

| Field | Value |
|---|---|
| Model | `Qwen/Qwen2.5-0.5B-Instruct-GGUF` / `qwen2.5-0.5b-instruct-q4_k_m.gguf` |
| Revision | `9217f5db79a29953eb74d5343926648285ec7e67` |
| Expected size | 491,400,032 bytes |
| Progress shown | 491,400,032 / 491,400,032 (100%) |
| Status | **failed** |
| Message | `Failed: SHA-256 mismatch: the file does not match the source checksum and was quarantined` |
| Finished | 2026-12-11 00:28:47 |

The download bar reached 100% because the **byte counter** reached the expected size. The
installation did not succeed. The progress bar and the installation were never the same event.

The file left on disk is
`data/models/Qwen__Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf.checksum-mismatch`:

- size: **491,400,032 bytes** — exactly the expected size;
- header: `GGUF\x03\x00\x00\x00` — a plausible GGUF v3 header;
- SHA-256: `4e91e8471835b8e1d6fde99824f9d37592259fefdf186e2f4ac635d34a31c28a`;
- expected SHA-256 from the Hugging Face LFS metadata: `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.

The file is **genuinely corrupt**, not a false positive. This proves the reported bug in the
strongest possible form: size checks pass, the header passes, and only a real content checksum
detects the problem. A size-only acceptance rule would have installed a broken model.

### Earlier event in the same download

Job `job_f1e22d15afe84819ba9f` failed at 23:32:24 with:

```
httpx.RemoteProtocolError: peer closed connection without sending complete message body
(received 134437260 bytes, expected 491400032)
```

That is a real network interruption, but the audit must not stop at "network". The corrupt file
was produced **after** this interruption, during the resumed portion, because the resumed bytes
were accepted without validating where the server placed them.

## 2. Download lifecycle as implemented (before fixes)

1. **Discovery** — `modellab/hf.py::search_models` calls `GET /api/models` (metadata only).
2. **File selection** — `hf.py::model_details` lists `siblings`, keeps `.gguf`/other weight
   extensions, reads `lfs.sha256` and `lfs.size`, and builds a `/resolve/<revision>/<file>` URL.
3. **URL** — the URL is a Hugging Face repository URL, not the final CDN URL. HF answers with a
   302 to a signed `us.aws.cdn.hf.co` URL (visible in `data/logs/app.log`).
4. **HTTP request** — `modellab/service.py::_download_to` uses `httpx.Client(follow_redirects=True)`
   and streams to `<target>.part`.
5. **Redirects** — followed by httpx. `Authorization: Bearer <HF token>` is only added for hosts
   ending in `huggingface.co`. httpx 0.29 strips `Authorization` on cross-origin redirects
   (https→https), so the HF token is not forwarded to the CDN. The signed CDN URL is never stored.
6. **Resume** — before each attempt the code reads `.part` size and sends `Range: bytes=<have>-`.
   It accepts HTTP 206 and appends. If the server returns 200 while `have > 0`, it truncates and
   restarts. **It does not parse or validate `Content-Range`.**
7. **Progress** — bytes are updated every 0.5 s; `progress == total` is reached when the byte
   count reaches the expected size.
8. **Completion** — the stream ending normally is treated as "download complete".
9. **Size check** — `size == expected_size`.
10. **Checksum** — `sha256_file(part)` compared to the caller-supplied `p["sha256"]`. On mismatch
    the file is renamed to `*.checksum-mismatch`.
11. **Finalise** — `os.replace(part, target)`.
12. **Registry** — `register_gguf` reads the GGUF header, records size/sha, writes model + file rows.
13. **Installed** — `ModelFile.status = "present"`, model visible in Model Laboratory.
14. **Runtime discovery** — `provider_for_model` reads `model_file(m).path` and starts llama-server.
15. **Runtime load** — `llama-server` health check. This stage was never reached for Qwen because
    installation failed.

## 3. Failure-point analysis

| # | Stage | Observation | Severity |
|---|---|---|---|
| 1 | Resume offset | A 206 response was accepted without checking that `Content-Range` starts exactly at the local `.part` size. A resumed range at a different offset is appended at the wrong position. The final byte count can still equal the expected size (range end is clamped by the server), producing the exact-size corrupt file seen here. | **Critical** |
| 2 | Server ignoring Range | The current code does restart on 200 + non-zero offset, but has no `Content-Range` check for 206 and no guard against a server that keeps returning an invalid offset. | High |
| 3 | 416 handling | Any 416 is treated as "nothing left to fetch". If the partial file is *not* complete, the code falls through to a generic size mismatch instead of a precise "invalid partial, restart" error. | Medium |
| 4 | Multi-writer / restart | The previous run produced two overlapping range requests seconds apart (23:45:28 and 23:45:31). `_ACTIVE_DOWNLOADS` is per-process only; an older app instance, a script (`scripts/repair_qwen_download.py`) or a killed process could write the same `.part`. A second writer is enough to corrupt bytes. | High |
| 5 | Quarantine/repair interplay | `repair_download` truncates/extents the local file to `expected_size` before comparing blocks. If a repair is interrupted, the file can be left at exactly the expected size with unverified regions. A later download job then sees `have == expected_size`, sends no request and jumps straight to hashing — producing a "100% then checksum mismatch" pattern with no network activity. | High |
| 6 | Integrity metadata source | `hf.py` used `lfs.get("sha256") or lfs.get("oid")`. `lfs.sha256` is the Git-LFS content digest and is authoritative. `lfs.oid` is **not** a SHA-256 of the file for Xet-backed storage, so using it would compare a local digest against an unrelated identifier. For this download the correct `sha256` was used, so the mismatch is real, but the fallback is a latent false-verification bug. | High |
| 7 | Structural check | The GGUF header was only read after `os.replace`, inside `register_gguf`, and an invalid header merely set `verification_status = failed` while still creating a `present` file. There was no pre-install plausibility check. | Medium |
| 8 | UI state | The Downloads tab shows `progress / total` and the job status. It has no separate integrity or installation state, no diagnostics, and no repair action. A user sees "100%" then "failed" with no explanation. | Medium |
| 9 | Windows finalisation | `os.replace` is not retried. Windows antivirus/indexer or a loaded model can lock the destination; the raw `PermissionError` is surfaced as a generic failure. | Medium |
| 10 | Database failure after move | The file is moved to its final path **before** the registry transaction. If the SQLite write fails, the job fails but a valid file is left unregistered with no recovery path. | Medium |
| 11 | Disk space | The API subtracts a fixed 512 MB margin. It ignores the bytes already present in `.part` and does not re-check inside the job. | Low |
| 12 | HTTP retry semantics | Only transport errors are retried. 429 and 5xx fail immediately; 403/404 give `HTTP nnn` with no guidance. | Medium |
| 13 | Signed URL expiry | Re-requesting the original HF URL does refresh the signed redirect (good), but there is no explicit retry on a 403 from an expired CDN URL and no diagnostic showing the redirect count. | Low |
| 14 | Diagnostics | Failed jobs keep a traceback in `jobs.error`, but there is no structured record of HTTP status, redirects, resume offsets, checksum source, or final path, and no copyable report. | Medium |
| 15 | ETag handling | No code compares an ETag to a SHA-256, which is correct. This was verified and must stay that way. | OK |

## 4. Root cause statement

The primary root cause is unsafe resume handling: resumed bytes were appended based only on the
local `.part` size, without validating the server's `Content-Range` offset (or rejecting an
unrelated/overlapping writer). The resulting file reached the expected size while containing
misplaced bytes, so every size-based check passed and only the SHA-256 check caught it. Secondary
contributors are the lack of a pre-install structural check, no Windows-safe finalisation/recovery,
and a UI that equates "bytes downloaded" with "installed".

The reported user-visible error is exactly the job message:
`SHA-256 mismatch: the file does not match the source checksum and was quarantined`.

## 5. Intended invariant after fixes

A model becomes `Installed` only when all of the following hold, in order:

1. the complete byte stream was received (validated against `Content-Range` / size);
2. the file was flushed and closed;
3. the actual size matches the authoritative size;
4. SHA-256 matches the authoritative source digest, or the absence of a digest is explicitly
   recorded as `size_only` (never reported as "verified");
5. the GGUF header is structurally plausible;
6. the file was atomically moved into the managed models directory;
7. the model + file metadata were committed to SQLite.

The UI distinguishes: *download complete*, *integrity verified*, *installed*, and *runtime loaded*.
They are separate states with separate badges.
