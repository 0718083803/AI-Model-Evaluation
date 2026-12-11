# Testing report (10 Dec 2026)

Environment: Linux x86_64 build sandbox, Python 3.13, Node 22, Tesseract 5.3.4. **Not yet run on the target Windows PC.**

## Update — 11 Dec 2026 (Windows 11, download reliability)

Environment: Windows 11 x64, Python **3.14.7** (backend venv), Node **26.14.0**, npm 11.21.3,
bundled `llama-server` 1.1.1-dev (build 13146).

| Suite | Result |
|---|---|
| Backend `pytest tests` | **102 passed, 1 skipped** (52 s) — includes **31 new download tests** |
| Frontend `npm test -- --run` | **8 passed** |
| Frontend `tsc -b` strict type check | clean |
| Frontend production build | 295 kB JS (87 kB gzip), 7.9 kB CSS |

The 31 new tests in `tests/test_downloads.py` run against a deterministic local HTTP server (no
internet): normal download; dropped connection then resume; Range ignored; 416 complete/invalid;
wrong expected size; checksum mismatch (quarantined); no checksum (`size_only`); interrupted
network; expired signed URL refreshed after 403; persistent 403; 404; 429 + `Retry-After`; 5xx
retry/success/failure; disk space; Windows lock retry/persistent lock; DB failure then startup
reconcile; restart requeue/interrupt; restart after move before metadata; complete `.part` with no
network; duplicate refusal (API and in-process writer); runtime discovery; 206 without
`Content-Range`; wrong resume offset; invalid GGUF; HF `lfs.sha256` rules (oid/ETag rejected);
cross-host redirect strips `Authorization`; diagnostics URL redaction.

**Real acceptance**: the existing Qwen2.5-0.5B-Instruct Q4_K_M file was completed through the
repository repair path and independently verified — 491,400,032 bytes, SHA-256
`74a4da8c…a9db` (trusted HF digest), valid GGUF, registered and shown as `installed` +
`sha256_verified`; the bundled `llama-server` loaded it and answered a real prompt (15.18 tok/s).
Full details in `MODEL_DOWNLOAD_RELIABILITY_REPORT.md`.

**Not exercised**: a fresh internet download through the new code path (by instruction, only the
existing Qwen file was used); the Downloads-tab pointer interactions in the in-app Browser (panel
viewport unavailable — the page type-checks, builds and its APIs are tested); the app-managed
`Load` button (the direct runtime check avoided unloading the other running app's resident model).

## Automated results

| Suite | Result |
|---|---|
| Backend `pytest backend/tests` | **45 passed** (≈8 s) |
| Frontend `npm test` (vitest + Testing Library) | **8 passed** |
| Frontend `tsc -b` strict type check | clean |
| Frontend production build | 292 kB JS (86 kB gzip), 8 kB CSS |
| Browser smoke test (Playwright/Chromium, all 11 pages, real data) | 0 console errors |

## What the tests cover

- **End-to-end API pipeline** (`test_full_pipeline`): scan folder → classify → manual correction → approve → exam extraction (idempotent; strict policy blocks) → external/local provider detection, key never returned → AI-drafted answers (fenced and unfenced JSON; an "uncertain" draft for a figure question) → approval gate (validation errors block; MCQ without printed marks cannot be approved until a reviewer sets marks; bulk approval refused) → formal benchmark (rejects unapproved, splits reproducible with seed, publish freezes, hidden test masked) → 2 models × 4 questions × 2 repeats → MCQ/numeric marked deterministically, subjective answers **left pending** while external AI is disabled → enable + document permission → re-judge (blinded) → consistency, subject breakdown, load time → human adjudication overrides judge → judge agreement → CSV/JSON/HTML exports (hidden text masked) → dry-run models excluded from leaderboards → editing a question after publishing does not change the frozen version → original files byte-identical → retrieval uses approved notes only (never the exam paper).
- **Job system**: restart recovery (resumable re-queued, others interrupted), cooperative cancellation.
- **Security**: CSRF header required, foreign Host rejected, non-loopback bind refused, secrets absent from API/DB/settings/logs, path and URL validation (no `file://`, no non-GGUF downloads), scanner skips the app directory and unsupported files.
- **Migrations**: idempotent, pre-upgrade backup, online backup API.
- **Model lab**: GGUF header parsing and rejection of non-GGUF files, local import (in place, SHA-256 recorded, never deletes unmanaged files), unsupported formats flagged, test prompt fails clearly without llama-server, download with dropped connection → **resume via HTTP Range** → checksum verified; checksum mismatch quarantined.
- **Adapters (mocked HTTP)**: Hugging Face search/details parsing (only weight files offered; scripts/readmes excluded; invalid repo ids rejected), OpenAI-compatible SSE streaming (TTFT, usage tokens) and error redaction.
- **Graders/judge**: MCQ letter extraction including ambiguity, numeric tolerance (fractions, thousands separators, ×10^n), judge output clamping, unknown criteria ignored, malformed JSON retry, failure reported, candidate text fenced and model identity absent.
- **Real documents**: the real `Heritage Studies P2 2018_2026.pdf` is classified as a ZIMSEC Heritage Studies exam paper, and **378 questions** are extracted across **9 sessions (2018–2026)** with ≤5 missing marks. Mark text garbled by PDF extraction (`courtsh[i3p].`) is repaired and flagged.

## Manual verification with your documents (6 of 32 PDFs)

| File | Classified as | Subject | Confidence |
|---|---|---|---|
| Heritage Studies P2 2018_2026 | Exam paper | Heritage Studies | 86% |
| Revised-Biology-Syllabus-F3-4 | Syllabus | Biology (Form 3-4, ZIMSEC) | 95% |
| O Level Physics Quick Revision | Revision material | Physics (O Level) | 91% |
| FAMILY-AND-RELIGIOUS-STUDIES-2024-SAMPLE | Study guide | FRS (Form 1-2) | 78% |
| Form_1_Agriculture_Notes | Teacher notes* | Agriculture (Form 1) | 78% |
| Answering-Techniques-with-Economist-Raine-4 | Revision material | Economics | 79% |

\*These are learner notes rather than teacher notes. The category list has no "notes" type, so this one needs your correction (expected; it is why review exists).

## Bugs found by testing and fixed

1. Type inference stripped the first letter of command words ("Demonstrate" → "emonstrate").
2. Session headings like "2019 November Session" were not recognised, so all compilation questions were labelled 2018.
3. `ZIMSEC` missed when the filename and first page were concatenated without a separator.
4. Classifier over-confident (97%) from a single cue type. Now capped at 70% unless several cues agree.
5. **SQLite "database is locked"** when an experiment was queued inside the request transaction.
6. A human mark retired itself (ID assigned after the "retire older marks" query).
7. Experiments stayed "running" after a crashed or cancelled job.
8. Log handler pinned to the first data directory.

## Not tested (see KNOWN_LIMITATIONS.md)

Running on Windows (`start.bat`, Windows Credential Manager, `CREATE_NO_WINDOW`), real `llama-server` inference, real Hugging Face API, real Ollama, a real external judge, OCR on a scanned page, the 26 PDFs not copied over, ADB with a phone, performance with thousands of questions.
