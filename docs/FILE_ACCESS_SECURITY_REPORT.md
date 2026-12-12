# File Access Security Report (Phase 4)

Date: 2026-12-12
Scope: document scanning, original-file serving, dataset imports, model paths, application data
directories.

## 1. Document roots are an explicit allow-list

Previously `scan_folder` accepted any existing absolute directory and **appended it** to
`document_roots`. A single scan therefore widened future permission automatically.

Now:

- `documents.service.validate_root(..., require_allowed=True)` is used by `POST /api/documents/scan`.
  The selected folder must already be listed under Settings → Permitted document folders.
- Folders are permitted only through an explicit action: `POST /api/documents/roots` (Settings UI
  "Permit folder"), and can be removed with `DELETE /api/documents/roots?root=`.
- `GET /api/documents/roots` reports configured roots and which are currently accessible, so the UI
  can explain an inaccessible path instead of failing silently.
- Removing a root never deletes catalogued documents; it only blocks new scans from that root.
- Settings validation (`PUT /api/settings`) normalizes roots, requires absolute existing directories,
  and rejects relative paths, missing paths, and the application's own folder.

## 2. Resolution, symlinks, junctions and traversal

- Every root and candidate is resolved with `Path.resolve(strict=True)` before use; `..` segments
  therefore cannot escape.
- Directory symlinks and Windows junctions are not traversed. A resolved directory outside the root
  is skipped.
- Files whose resolved path leaves the root are skipped; symlinked files are not catalogued.
- The application's own folder (containing the project marker) is always refused, even if a user
  tries to permit it.
- Inaccessible files/folders produce a skipped/failed record instead of aborting the scan or
  broadening access.

`backend/tests/test_filesystem_security.py` — 6 tests, passing:

- scanning is denied until the folder is explicitly permitted, then the job completes and the
  document is listed;
- relative, `allowed/../outside`, missing, and application-root paths are rejected;
- a junction/symlink escape is not catalogued and the linked path cannot be used to widen the root;
- the original-file route refuses a DB path outside `library_root`;
- settings rejects relative/missing/app-root paths and normalizes `..`;
- removing a root preserves catalogued documents and blocks rescanning.

## 3. Original-file serving

`GET /api/documents/{id}/original` resolves the stored path strictly and requires the result to be
inside the document's own `library_root`; otherwise 404. This defends against a tampered or stale DB
row pointing at another folder.

## 4. Imports and uploads

- Base64 uploads are capped at 14 MB encoded; text imports are capped at 10 MB before encoding;
  the parser independently enforces 10 MB decoded, 50,000 rows and 100,000 characters per cell.
- Formats are an explicit allow-list (CSV, JSON, JSONL, XLSX). Unknown extensions are rejected.
- XLSX parsing refuses workbooks whose declared expanded size exceeds 200 MB (zip-bomb guard) before
  `openpyxl` opens them; parsing is read-only.
- Uploaded bytes are parsed in memory and are not written to disk by the import path.
- No uploaded content is executed; `code_tests` remains disabled rather than running untrusted code.

## 5. Model file paths

Deletion only removes files that are managed **and** resolve inside the managed models folder.
Model registration requires an absolute existing file. Starting a model still passes the resource
gate; no path or RAM check was bypassed in this phase.

## 6. OCR status and trade-offs

The extraction pipeline expects Tesseract through `pytesseract`; `ocr_available()` reports the real
state, and pages without a text layer are marked `needs_ocr`/`partial` with an explanation. On this
machine Tesseract is **not installed**, so scanned documents remain partial by design.

Options considered (no installation or model download was performed):

| Option | Size / footprint | Offline | Trade-off |
|---|---|---|---|
| Tesseract + `pytesseract` (current code path) | ~50–100 MB installed; CPU only | Yes | Mature, language packs needed for non-English; layout quality below modern engines |
| Windows built-in OCR | No extra runtime; OS language packs | Yes | Requires a WinRT wrapper; language coverage depends on installed packs; quality varies |
| PaddleOCR / EasyOCR | Hundreds of MB plus model downloads | After download | Better layout/accuracy, but large dependencies and a model download, which this phase forbids |
| Cloud OCR | Network + external account | No | Sends document images off the machine; conflicts with local-first consent model |

Recommendation for a later phase: portable Tesseract with an explicit language pack, gated behind
the same document permission model. Until then the UI continues to show partial extraction rather
than claiming full text.
