# Technical decisions

| # | Decision | Why | Trade-off |
|---|---|---|---|
| 1 | **FastAPI + SQLAlchemy 2 + SQLite (WAL)**, single process | Single-user desktop app; no services to install; WAL lets the UI read while jobs write | One writer at a time. Code that queues a job inside an open transaction must pass that session (`submit(..., session=s)`). Found by the test suite. |
| 2 | **Own migration runner** (`db.MIGRATIONS`) instead of Alembic | Allowed by the brief ("or equivalent"). Append-only ordered migrations, file backup before upgrades, no extra tool for the user | No autogenerate. Each new migration is hand-written. |
| 3 | **In-process persistent job queue** (DB rows + scheduler thread, max 2 concurrent, `resource_key` exclusivity) | No Redis/Celery on a Windows laptop; survives restarts | Long jobs stop when the app closes; resumable ones continue on next start. |
| 4 | **llama.cpp via managed `llama-server` process** (not llama-cpp-python) | Prebuilt Windows binaries, no C++ build on the user's machine, crash isolation, measurable process memory, OpenAI-compatible API | User must download llama.cpp once and set its path. |
| 5 | **Pure-Python GGUF header reader** | Metadata (arch, quant, ctx, params, KV-cache dims) without loading or executing anything | Only GGUF v1-3 headers. |
| 6 | **Deterministic, explainable document classifier** (weighted cues and confidence/evidence) rather than an LLM | Works offline, instant, reproducible, auditable; LLM can be added behind the same schema | Lower recall for unusual layouts. The user reviews every result. |
| 7 | **pdfplumber primary, pypdfium2 fallback, Tesseract OCR for pages without text** | pdfplumber keeps the `[4]` marks on the right line in real ZIMSEC papers (pypdfium2 put them in a separate column) | pdfplumber is slower (≈1–4 s per document here). |
| 8 | **Exam extraction is rule-based, never AI** | Must preserve numbering, marks and structure exactly and must not invent anything. Anything unclear is flagged. | Unusual paper layouts need manual fixes in the review UI. |
| 9 | **Pooled rubrics** (`mode: pool`, capped at marks) besides "all criteria" | "List any four…" questions have more valid points than marks | The judge must respect the cap. The validator enforces it. |
| 10 | **Unscored ≠ zero**: pending/failed evaluations are excluded from score % and reported as coverage; runtime failures/timeouts/empty answers *do* count as zero | Never invent correctness; never hide failures | Coverage must be read alongside score. |
| 11 | **Weighted composite renormalised over measured dimensions** | Deterministic items measure only correctness. Pretending otherwise would invent scores. | Composites from runs with different judge coverage are not comparable (leaderboards use score %). |
| 12 | **Leaderboards rank only within comparability groups** (same benchmark versions, split, mode, prompt, judge, scoring profile, temperature, max tokens) | "Do not rank models when tests are not comparable" | More, smaller tables. |
| 13 | **Hidden test split masked in views/exports** unless explicitly revealed (audited) | Protects against prompt over-fitting | Dataset Studio itself still shows all questions (authoring view). |
| 14 | **Provider "external" status derived from the URL**, not a user flag | Prevents accidental mislabelling of a cloud endpoint as local | A LAN-hosted local server is treated as external (safe default). |
| 15 | **Frontend: React + TS + Vite, no UI library, no web fonts** | Fully offline, small bundle (86 kB gzip), Segoe UI on Windows | Hand-rolled components. |
| 16 | **Bar charts as HTML/CSS** instead of a chart library | Offline, accessible, enough for score breakdowns | No interactive zoom. |
| 17 | **Dry-run "mock" runtime** | Lets you test the whole pipeline without a model. Clearly labelled and excluded from leaderboards. | Must never be mistaken for a model. The UI and reports warn. |
